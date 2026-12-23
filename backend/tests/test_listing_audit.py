"""The listing audit's length and keyword rules, and the tokenizer they share with the packer."""

from __future__ import annotations

import pytest

from app.models.metadata import AppMetadataLocalization
from app.schemas.listing import ListingProposal
from app.services.aso_check.audit import audit
from app.services.keyword_intel.packer import PackCandidate, pack_storefront
from app.services.keyword_intel.tokenize import words
from app.services.listing.proposals import covered_popularity, is_valid_proposal


def _codes(*, name: str = "N" * 20, subtitle: str = "S" * 20, keywords: str) -> list[tuple[str, str]]:
    info = AppMetadataLocalization(kind="app_info", locale="en-US", name=name, subtitle=subtitle)
    version = AppMetadataLocalization(
        kind="version", locale="en-US", description="d" * 4000, keywords=keywords,
    )
    return [(issue.code, issue.message) for issue in audit(app_info=[info], versions=[version])]


def _flagged(code: str, **fields: str) -> set[str]:
    return {message.split("'")[1] for found, message in _codes(**fields) if found == code}


def test_a_full_field_is_not_a_problem():
    assert _codes(name="N" * 30, subtitle="S" * 30, keywords="k" * 100) == []


def test_a_field_over_the_limit_still_is():
    assert [code for code, _ in _codes(keywords="k" * 101)] == ["over-limit"]


def test_words_already_in_the_name_are_redundant():
    name = "Refresher: Breathing & HRV"

    assert _flagged("kw-redundant", name=name, keywords="refresher,breathing timer,calm") == {
        "refresher", "breathing",
    }


def test_a_word_repeated_across_phrases_is_a_duplicate():
    assert _flagged("kw-duplicate", keywords="sleep timer,Sleep sounds,l'eau,l'air,7 day,7 min") == {"sleep", "7"}


@pytest.mark.parametrize("word", ["ध्यान", "टाइमर", "ทำสมาธิ", "தியானம்", "سَلام", "نیم\u200cفاصله", "café", "冥想", "сон"])
def test_a_word_keeps_its_vowel_signs(word):
    assert words(f"{word}, {word}! ❤\ufe0f") == [word, word]


@pytest.mark.parametrize(("one", "other"), [
    ("cafe\u0301", "caf\u00e9"), ("İstanbul", "istanbul"), ("نیم\u200c", "نیم"), ("4\ufe0f\u20e3", "4"),
])
def test_two_spellings_of_a_word_are_equal(one, other):
    assert words(one) == words(other) == [other]


def test_hindi_words_are_compared_and_packed_whole():
    assert _flagged("kw-redundant", name="ध्यान ऐप", keywords="नींद,ध्यान") == {"ध्यान"}

    fields = pack_storefront(
        {"hi": [PackCandidate("ध्यान टाइमर", 80, 10)]}, names_by_locale={}, subtitles_by_locale={},
    )
    assert set(fields["hi"].split(",")) == {"ध्यान", "टाइमर"}


JAPANESE_NAME = "やさしい瞑想アプリ"


@pytest.mark.parametrize(("name", "term"), [
    (JAPANESE_NAME, "瞑想"), ("Yogaヨガ", "yoga"), ("명상앱", "명상"),
])
def test_a_term_inside_a_name_without_spaces_is_already_there(name, term):
    """Bug 116: the audit, the proposal score and the packer agree with the coverage view."""
    assert _flagged("kw-redundant", name=name, keywords=f"{term},x9") == {term}
    listing = ListingProposal(name=name, subtitle="", keywords="")
    assert covered_popularity(listing, {term: 60, "x9": 5}) == 60
    fields = pack_storefront(
        {"ja": [PackCandidate(term, 80, 10), PackCandidate("x9", 20, 10)]},
        names_by_locale={"ja": name}, subtitles_by_locale={},
    )
    assert fields == {"ja": "x9"}


def test_a_word_inside_another_keyword_is_not_a_repeat():
    assert _flagged("kw-duplicate", keywords="睡眠音,睡眠") == set()


def _packed(*terms: str, name: str = "") -> set[str]:
    fields = pack_storefront(
        {"xx": [PackCandidate(term, 80, 10) for term in terms]},
        names_by_locale={"xx": name}, subtitles_by_locale={},
    )
    return set(fields["xx"].split(",")) - {""}


@pytest.mark.parametrize(("terms", "packed"), [
    (["l'eau calme"], {"eau", "calme"}),
    (["Fußball Ergebnisse"], {"fußball", "ergebnisse"}),
    (["ΎΠΝΟΣ:ΧΑΛΑΡΩΣΗ"], {"ύπνος", "χαλαρωση"}),
    (["İstanbul"], {"istanbul"}),
    (["7 minute workout"], {"7", "minute", "workout"}),
    (["Fußball", "Fussball"], {"fußball"}),
])
def test_packed_words_keep_their_spelling_without_elision_leftovers(terms, packed):
    assert _packed(*terms) == packed


def test_a_word_of_the_name_in_another_spelling_is_not_packed():
    assert _packed("Fußball Tore", name="FUSSBALL") == {"tore"}


@pytest.mark.parametrize(("keywords", "valid"), [("l'eau,l'air", True), ("l'eau,eau", False), ("fußball,fussball", False)])
def test_elision_leftovers_do_not_make_a_proposal_repeat_itself(keywords, valid):
    assert is_valid_proposal(ListingProposal(name="D'une voix", subtitle="Respire d'abord", keywords=keywords)) is valid
