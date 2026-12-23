"""Bug 050: a price file is read completely, or the rows that cannot be used are named."""

from __future__ import annotations

import base64
import io
import zipfile
from datetime import date

import httpx
import pytest
from fastmcp.exceptions import ToolError
from openpyxl import Workbook

from app.core.security import get_current_user
from app.main import app
from app.mcp.server import mcp
from app.services.export.csv import CSVExportService
from app.services.export.excel import ExcelExportService
from app.services.export.price_file import MAX_PRICE_FILE_BYTES, PriceFileError, read_price_file
from tests._async_harness import run_async

HEADER = ["Territory Code", "Territory Name", "Currency", "Customer Price", "Proceeds"]
PRICES = [
    {"territory_code": "DE", "territory_name": "Germany", "currency_code": "EUR", "customer_price": 4.99},
    {"territory_code": "JP", "territory_name": "Japan", "currency_code": "JPY", "customer_price": 600},
]
READ = [
    {"territory_code": "DE", "currency_code": "EUR", "customer_price": 4.99},
    {"territory_code": "JP", "currency_code": "JPY", "customer_price": 600.0},
]


def _csv(*rows: str) -> bytes:
    return "\n".join([",".join(HEADER), *rows]).encode()


@pytest.mark.parametrize(("name", "service"), [("p.csv", CSVExportService), ("P.XLSX", ExcelExportService)])
def test_an_exported_file_reads_back(name, service):
    assert read_price_file(name, service.export_prices("Pro", PRICES)) == (READ, [])


def test_rows_without_a_usable_price_are_named_and_left_out():
    rows = _csv("us,,USD,9.99,", "FR,,EUR,n/a,", "IT,,EUR,,", "ES,,EUR,0,", "GB,,GBP,nan,", 'KR,,KRW,"1,200",', "PL", "",
                "NL,,EUR,4,99,3.5", "SE,,SEK,49,", "SE,,SEK,59,")

    assert read_price_file("p.csv", rows) == (
        [{"territory_code": "US", "currency_code": "USD", "customer_price": 9.99}],
        ["FR", "IT", "ES", "GB", "KR", "PL", "NL", "SE"],
    )


def test_a_csv_saved_by_a_european_excel():
    data = "\ufeff" + "\r\n".join([";".join(HEADER), "DE;Germany;EUR;4,99;3,5", "KR;;KRW;1.200;", "JP;;JPY;1.200,50;"])

    assert read_price_file("p.csv", data.encode()) == (READ[:1], ["KR", "JP"])


def _workbook(*rows: list, percent_cell: str | None = None) -> bytes:
    book, out = Workbook(), io.BytesIO()
    for row in rows:
        book.active.append(row)
    if percent_cell:
        book.active[percent_cell].number_format = "0%"
    book.save(out)
    return out.getvalue()


def test_only_plain_numbers_in_a_workbook_are_prices():
    values = {"DE": 4.99, "US": "4.99", "FR": True, "IT": date(2026, 5, 4), "ES": "=D2*2", "KR": "1.200", "GB": 0.05}
    data = _workbook(HEADER, *([code, "", "", value] for code, value in values.items()), percent_cell="D8")

    prices, skipped = read_price_file("p.xlsx", data)

    assert [(p["territory_code"], p["customer_price"]) for p in prices] == [("DE", 4.99), ("US", 4.99)]
    assert skipped == ["FR", "IT", "ES", "KR", "GB"]


def _damaged_workbook() -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(_workbook(HEADER))) as good, zipfile.ZipFile(out, "w") as bad:
        for name in good.namelist():
            bad.writestr(name, b"<broken" if name == "xl/workbook.xml" else good.read(name))
    return out.getvalue()


@pytest.mark.parametrize(("name", "data"), [
    ("p.txt", b"x"), ("p.xls", b"\xd0\xcf\x11\xe0"), ("p.xlsx", b"not a zip"), ("p.csv", b"\xff\xfeD\x00"), ("p.csv", b""),
    ("p.xlsx", _damaged_workbook()), ("p.csv", b"x" * (MAX_PRICE_FILE_BYTES + 1)),
    ("p.csv", b"DE,Germany,EUR,4.99,3.5"),
    ("p.csv", b"Territory Code,Territory Name,Currency,Proceeds,Customer Price\nDE,Germany,EUR,3.5,4.99"),
], ids=[
    "type", "old-excel", "no-excel", "encoding", "empty", "damaged-excel", "too-large", "no-header", "swapped-columns",
])
def test_a_file_that_cannot_be_read_is_refused_everywhere(name, data):
    with pytest.raises(PriceFileError) as refused:
        read_price_file(name, data)

    async def go():
        with pytest.raises(ToolError) as tool_error:
            await (await mcp.get_tool("pricing_import_prices")).fn(
                filename=name, file_base64=base64.b64encode(data).decode(),
            )
        app.dependency_overrides[get_current_user] = lambda: {"user_id": "1"}
        try:
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url="http://test",
            ) as client:
                answer = await client.post("/api/v1/prices/import", files={"file": (name, data)})
        finally:
            app.dependency_overrides.pop(get_current_user)
        return str(tool_error.value), answer.status_code, answer.json()["detail"]

    assert run_async(go()) == (str(refused.value), 400, str(refused.value))
