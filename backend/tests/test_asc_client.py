import asyncio
import time

import httpx
import pytest

from app.services.asc import client as client_module
from app.services.asc.client import _MAX_RETRIES, ASCClient
from app.services.asc.errors import (
    ASC_ANSWER_UNREADABLE_DETAIL,
    ASC_UNREACHABLE_DETAIL,
    ASC_WRITE_UNCONFIRMED_DETAIL,
    ASCAnswerUnreadableError,
    ASCAPIError,
    ASCNetworkError,
    ASCRateLimitError,
    asc_error_detail,
)


def _replay(
    entries: list[httpx.Response | Exception],
    calls: list[httpx.Request],
    body: dict | None = None,
):
    """A transport answering or raising each entry in order, then 200 with ``body`` forever."""
    remaining = list(entries)

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        if not remaining:
            return httpx.Response(200, json=body if body is not None else {"data": []})
        entry = remaining.pop(0)
        if isinstance(entry, Exception):
            raise entry
        return entry

    return httpx.MockTransport(handler)


def _scripted(statuses: list[int], calls: list[httpx.Request], body: dict | None = None):
    """``statuses`` answered with a JSON error body, then 200 forever."""
    errors = [
        httpx.Response(status, json={"errors": [{"detail": f"http {status}"}]})
        for status in statuses
    ]
    return _replay(errors, calls, body)


def _failing(entries: list[Exception | int], calls: list[httpx.Request]):
    """Each exception raised and each status answered with an HTML body, then 200 forever."""
    return _replay(
        [
            entry if isinstance(entry, Exception)
            else httpx.Response(entry, text="<html>Bad Gateway</html>")
            for entry in entries
        ],
        calls,
    )


def _route_uploads(monkeypatch, transport: httpx.MockTransport) -> None:
    """Every unauthenticated client the upload path opens goes through ``transport``."""
    real_async_client = httpx.AsyncClient
    monkeypatch.setattr(
        client_module.httpx,
        "AsyncClient",
        lambda **kwargs: real_async_client(transport=transport, **kwargs),
    )


@pytest.fixture
def asc(monkeypatch):
    async def no_wait(*_args, **_kwargs):
        return None

    monkeypatch.setattr(client_module.asyncio, "sleep", no_wait)
    monkeypatch.setattr(ASCClient, "_throttle", no_wait)

    def build(transport: httpx.MockTransport) -> ASCClient:
        client = ASCClient("issuer", "key", "unused")
        http = httpx.AsyncClient(transport=transport, base_url=ASCClient.BASE_URL)

        async def get_client():
            return http

        monkeypatch.setattr(client, "_get_client", get_client)
        return client

    return build


async def test_get_answered_500_then_200_returns_the_second_body(asc):
    calls: list[httpx.Request] = []
    client = asc(_scripted([500], calls, body={"data": [{"id": "a"}]}))

    assert await client._get("/apps") == {"data": [{"id": "a"}]}
    assert len(calls) == 2


async def test_patch_answered_502_is_retried(asc):
    calls: list[httpx.Request] = []
    client = asc(_scripted([502], calls))

    await client._patch("/appScreenshots/x", json={"data": {}})
    assert len(calls) == 2


async def test_delete_answered_504_is_retried(asc):
    calls: list[httpx.Request] = []
    client = asc(_scripted([504], calls))

    await client._delete("/appScreenshots/x")
    assert len(calls) == 2


async def test_persistent_503_raises_the_last_api_error_after_every_retry(asc):
    calls: list[httpx.Request] = []
    client = asc(_scripted([503] * _MAX_RETRIES, calls))

    with pytest.raises(ASCAPIError) as raised:
        await client._get("/apps")
    assert raised.value.status_code == 503
    assert len(calls) == _MAX_RETRIES


async def test_post_answered_500_raises_at_once(asc):
    calls: list[httpx.Request] = []
    client = asc(_scripted([500], calls))

    with pytest.raises(ASCAPIError):
        await client._post("/appScreenshots", json={"data": {}})
    assert len(calls) == 1


async def test_429_is_still_retried(asc):
    calls: list[httpx.Request] = []
    client = asc(_scripted([429], calls))

    await client._get("/apps")
    assert len(calls) == 2


async def test_paginated_get_whose_second_page_answers_502_once_returns_every_item(asc):
    calls: list[httpx.Request] = []
    client = asc(_replay([
        httpx.Response(200, json={"data": [{"id": 1}], "links": {"next": "https://api.appstoreconnect.apple.com/v1/apps?cursor=2"}}),
        httpx.Response(502, json={"errors": []}),
        httpx.Response(200, json={"data": [{"id": 2}], "links": {}}),
    ], calls))

    assert await client._get_all_pages("/apps") == [{"id": 1}, {"id": 2}]
    assert len(calls) == 3


async def test_upload_put_answered_503_is_retried(asc, monkeypatch):
    calls: list[httpx.Request] = []
    _route_uploads(monkeypatch, _scripted([503], calls))
    client = ASCClient("issuer", "key", "unused")

    await client._put_binary("https://upload.example/slot", b"png")
    assert len(calls) == 2


async def test_persistent_html_5xx_raises_api_error_not_a_json_decode_error(asc):
    calls: list[httpx.Request] = []
    client = asc(_failing([502] * _MAX_RETRIES, calls))

    with pytest.raises(ASCAPIError) as raised:
        await client._get("/apps")
    assert raised.value.status_code == 502
    assert raised.value.message == "ASC API error 502"


async def test_get_read_timeout_is_retried(asc):
    calls: list[httpx.Request] = []
    client = asc(_failing([httpx.ReadTimeout("slow")], calls))

    await client._get("/apps")
    assert len(calls) == 2


async def test_post_connect_error_is_retried_because_nothing_was_sent(asc):
    calls: list[httpx.Request] = []
    client = asc(_failing([httpx.ConnectError("refused")], calls))

    await client._post("/appScreenshots", json={"data": {}})
    assert len(calls) == 2


async def test_post_read_timeout_is_not_retried_and_raises_a_network_error(asc):
    calls: list[httpx.Request] = []
    client = asc(_failing([httpx.ReadTimeout("slow")], calls))

    with pytest.raises(ASCNetworkError) as raised:
        await client._post("/appScreenshots", json={"data": {}})
    assert isinstance(raised.value.cause, httpx.ReadTimeout)
    assert len(calls) == 1


async def test_persistent_network_error_raises_a_network_error_after_every_retry(asc):
    calls: list[httpx.Request] = []
    client = asc(_failing([httpx.ConnectError("down")] * _MAX_RETRIES, calls))

    with pytest.raises(ASCNetworkError):
        await client._get("/apps")
    assert len(calls) == _MAX_RETRIES


async def test_paginated_get_retries_a_read_timeout_on_a_later_page(asc):
    calls: list[httpx.Request] = []
    client = asc(_replay([
        httpx.Response(200, json={"data": [{"id": 1}], "links": {"next": "https://api.appstoreconnect.apple.com/v1/apps?cursor=2"}}),
        httpx.ReadTimeout("slow"),
        httpx.Response(200, json={"data": [{"id": 2}], "links": {}}),
    ], calls))

    assert await client._get_all_pages("/apps") == [{"id": 1}, {"id": 2}]


@pytest.mark.parametrize("failure", [429, httpx.ReadTimeout("slow"), httpx.ConnectError("down")])
async def test_upload_put_retries_rate_limits_and_network_errors(asc, monkeypatch, failure):
    calls: list[httpx.Request] = []
    _route_uploads(monkeypatch, _failing([failure], calls))
    client = ASCClient("issuer", "key", "unused")

    await client._put_binary("https://upload.example/slot", b"png")
    assert len(calls) == 2


async def test_a_network_error_carries_a_valid_http_status(asc):
    client = asc(_failing([httpx.ReadTimeout("slow")], []))

    with pytest.raises(ASCNetworkError) as raised:
        await client._post("/appScreenshots", json={"data": {}})
    assert raised.value.status_code == 504
    assert raised.value.message == ASC_UNREACHABLE_DETAIL


@pytest.mark.parametrize("call", ["put", "get"])
async def test_binary_calls_exhausting_429_raise_a_rate_limit_error(asc, monkeypatch, call):
    _route_uploads(monkeypatch, _failing([429] * _MAX_RETRIES, []))
    client = ASCClient("issuer", "key", "unused")

    with pytest.raises(ASCRateLimitError):
        if call == "put":
            await client._put_binary("https://upload.example/slot", b"png")
        else:
            await client._get_binary("https://download.example/segment")


async def test_a_401_late_in_a_retry_chain_still_refreshes_the_token(asc):
    calls: list[httpx.Request] = []
    client = asc(_scripted([503, 503, 401], calls))
    client._token_issued_at = time.time()

    await client._get("/apps")
    assert len(calls) == 4
    assert client._is_token_expired()


async def test_a_401_does_not_drop_the_requests_already_in_flight(monkeypatch):
    client = ASCClient("issuer", "key", "unused")
    tokens: list[str] = []

    def mint() -> str:
        tokens.append(f"token-{len(tokens) + 1}")
        client._token_issued_at = time.time()
        return tokens[-1]

    monkeypatch.setattr(client, "_generate_token", mint)
    monkeypatch.setattr(client_module, "_MIN_REQUEST_INTERVAL", 0)
    both_sent, refreshed = asyncio.Event(), asyncio.Event()
    sent: list[tuple[str, str]] = []

    async def handler(request: httpx.Request) -> httpx.Response:
        path, token = request.url.path.rsplit("/", 1)[1], request.headers["Authorization"]
        sent.append((path, token))
        if token == "Bearer token-2":
            refreshed.set()
            return httpx.Response(200, json={"data": path})
        if len(sent) == 2:
            both_sent.set()
        await both_sent.wait()
        if path == "slow":
            await refreshed.wait()
            assert not http.is_closed
        return httpx.Response(401, json={"errors": []})

    http = httpx.AsyncClient(transport=httpx.MockTransport(handler), base_url=ASCClient.BASE_URL)
    monkeypatch.setattr(client_module.httpx, "AsyncClient", lambda **_kwargs: http)

    answers = await asyncio.gather(client._post("/fast"), client._post("/slow"))

    assert answers == [{"data": "fast"}, {"data": "slow"}]
    assert tokens == ["token-1", "token-2"]
    assert len(sent) == 4


@pytest.mark.parametrize("lost", [502, httpx.ReadTimeout("slow")])
async def test_a_404_on_a_retried_delete_means_the_first_attempt_deleted_it(asc, lost):
    calls: list[httpx.Request] = []
    client = asc(_failing([lost, 404], calls))

    await client._delete("/inAppPurchases/x")
    assert len(calls) == 2


@pytest.mark.parametrize("before", [[], [httpx.ConnectError("refused")], [429]])
async def test_a_404_on_a_delete_that_never_landed_is_an_error(asc, before):
    client = asc(_failing([*before, 404], []))

    with pytest.raises(ASCAPIError) as raised:
        await client._delete("/inAppPurchases/x")
    assert raised.value.status_code == 404


async def test_a_second_401_raises_after_one_refresh(asc):
    calls: list[httpx.Request] = []
    client = asc(_scripted([401, 401], calls))

    with pytest.raises(ASCAPIError) as raised:
        await client._get("/apps")
    assert raised.value.status_code == 401
    assert len(calls) == 2


async def test_a_401_on_the_last_attempt_raises_it(asc):
    client = asc(_scripted([503] * (_MAX_RETRIES - 1) + [401], []))

    with pytest.raises(ASCAPIError) as raised:
        await client._get("/apps")
    assert raised.value.status_code == 401


async def test_paginated_get_refreshes_the_token_on_a_later_page(asc):
    calls: list[httpx.Request] = []
    client = asc(_replay([
        httpx.Response(200, json={"data": [{"id": 1}], "links": {"next": "https://api.appstoreconnect.apple.com/v1/apps?cursor=2"}}),
        httpx.Response(401, json={"errors": []}),
        httpx.Response(200, json={"data": [{"id": 2}], "links": {}}),
    ], calls))

    assert await client._get_all_pages("/apps") == [{"id": 1}, {"id": 2}]


def _rate_limited(retry_after: str) -> httpx.Response:
    return httpx.Response(429, headers={"Retry-After": retry_after}, json={"errors": []})


@pytest.fixture
def waits(monkeypatch) -> list[float]:
    recorded: list[float] = []

    async def record(delay: float) -> None:
        recorded.append(delay)

    monkeypatch.setattr(client_module.asyncio, "sleep", record)
    monkeypatch.setattr(client_module, "_MIN_REQUEST_INTERVAL", 0)
    return recorded


@pytest.fixture
def throttled(monkeypatch, waits):
    """Like ``asc``, with the real ``_throttle``."""
    def build(transport: httpx.MockTransport) -> ASCClient:
        client = ASCClient("issuer", "key", "unused")
        http = httpx.AsyncClient(transport=transport, base_url=ASCClient.BASE_URL)

        async def get_client():
            return http

        monkeypatch.setattr(client, "_get_client", get_client)
        return client

    return build


async def test_a_long_rate_limit_fails_at_once_and_stops_the_next_request_too(throttled, waits):
    calls: list[httpx.Request] = []
    client = throttled(_replay([_rate_limited("3600")], calls))

    for _ in range(2):
        with pytest.raises(ASCRateLimitError) as raised:
            await client._get("/apps")
        assert "60 minutes" in asc_error_detail(raised.value)
    assert waits == []
    assert len(calls) == 1


async def test_a_late_short_rate_limit_does_not_end_a_longer_one(throttled):
    calls: list[httpx.Request] = []
    first_sent, answer_first = asyncio.Event(), asyncio.Event()

    async def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        if len(calls) > 1:
            return _rate_limited("3600")
        first_sent.set()
        await answer_first.wait()
        return _rate_limited("1")

    client = throttled(httpx.MockTransport(handler))
    first = asyncio.create_task(client._get("/apps"))
    await first_sent.wait()
    with pytest.raises(ASCRateLimitError):
        await client._get("/apps")
    answer_first.set()

    with pytest.raises(ASCRateLimitError, match="60 minutes"):
        await first
    assert len(calls) == 2


@pytest.mark.parametrize(("retry_after", "waited"), [("7", 7.0), ("inf", 1.0), ("-5", 1.0)])
async def test_a_short_rate_limit_is_waited_out(asc, waits, retry_after, waited):
    calls: list[httpx.Request] = []

    await asc(_replay([_rate_limited(retry_after)], calls))._get("/apps")

    assert waits == [waited]
    assert len(calls) == 2


async def test_a_retry_after_http_date_falls_back_to_the_exponential_delay(asc):
    calls: list[httpx.Request] = []
    client = asc(_replay(
        [httpx.Response(429, headers={"Retry-After": "Wed, 30 Sep 2026 07:28:00 GMT"})],
        calls,
    ))

    await client._get("/apps")
    assert len(calls) == 2


@pytest.mark.parametrize("answer", [
    httpx.Response(200, text="<html>edge</html>"), httpx.Response(200, json=["bad"]), httpx.Response(200),
], ids=["html", "not-an-object", "empty"])
async def test_a_success_that_cannot_be_read_is_a_fixed_502_sent_once(asc, answer):
    calls: list[httpx.Request] = []

    with pytest.raises(ASCAnswerUnreadableError) as read:
        await asc(_replay([answer], calls))._get("/apps")
    with pytest.raises(ASCAnswerUnreadableError) as write:
        await asc(_replay([answer], calls))._post("/subscriptionPrices", json={})

    assert len(calls) == 2
    assert (read.value.status_code, asc_error_detail(read.value)) == (502, ASC_ANSWER_UNREADABLE_DETAIL)
    assert (write.value.status_code, asc_error_detail(write.value)) == (502, ASC_WRITE_UNCONFIRMED_DETAIL)


async def test_an_unreadable_later_page_raises_instead_of_ending_the_list(asc):
    client = asc(_replay([
        httpx.Response(200, json={"data": [{"id": 1}], "links": {"next": "https://api.appstoreconnect.apple.com/v1/apps?cursor=2"}}),
        httpx.Response(200, text="<html>edge</html>"),
    ], []))

    with pytest.raises(ASCAnswerUnreadableError):
        await client._get_all_pages("/apps")


async def test_a_json_error_body_that_is_not_an_object_raises_an_api_error(asc):
    client = asc(_replay([httpx.Response(400, json=["bad"])], []))

    with pytest.raises(ASCAPIError) as raised:
        await client._get("/apps")
    assert raised.value.status_code == 400
