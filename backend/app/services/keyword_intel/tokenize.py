"""Tokenizer shared by title mining, listing extraction, difficulty and the field packer."""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Collection, Iterable
from functools import lru_cache

# N-grams never span these: "Calm: Sleep & Meditation" must not yield "calm sleep".
_SEGMENT_BREAK = re.compile(r"[:|,&.()/+!?;·•–—]+|\s-\s")
# \w leaves out combining marks, which would cut Hindi, Thai and Tamil words at their vowel signs.
# Stops before U+FE00: the variation selectors there belong to emoji.
_MARKS = "".join(c for c in map(chr, range(0x0300, 0xFE00)) if unicodedata.category(c).startswith("M"))
_JOINERS = "\u200c\u200d"
_WORD = re.compile(rf"\w[\w{_MARKS}]*(?:[{_JOINERS}]+[\w{_MARKS}]+)*")
# Words a searcher adds that a competing title rarely carries: "sleep sounds free" is
# served by "Sleep Sounds" apps. English only.
SEARCH_MODIFIERS = frozenset({"free", "app", "apps", "best", "top", "the", "a", "an", "for", "with", "and", "by", "of"})


def _fold(text: str) -> str:
    """One spelling per word: composed letters, and "İ" as plain "i" (casefold leaves a dot mark behind)."""
    return unicodedata.normalize("NFC", text.casefold()).replace("i\u0307", "i")


def words(text: str | None) -> list[str]:
    return _WORD.findall(_fold(text or ""))


def _is_leftover(word: str) -> bool:
    return len(word) == 1 and word.isascii() and word.isalpha()


def keyword_words(text: str | None) -> list[str]:
    """``words`` without elision leftovers: the "l" of "l'eau" is no keyword."""
    return [word for word in words(text) if not _is_leftover(word)]


def spelled_keyword_words(text: str | None) -> list[tuple[str, str]]:
    """``keyword_words``, each with its lower-case spelling to show: ``words`` turns "Fußball" into
    "fussball" and "ύπνος" into "ύπνοσ"."""
    # Split first: lower() writes the "Σ" of "ΎΠΝΟΣ:ΧΑΛΑΡΩΣΗ" as "σ", because it looks past the colon.
    return [
        (word, unicodedata.normalize("NFC", written.lower()).replace("i\u0307", "i"))
        for written in _WORD.findall(unicodedata.normalize("NFC", text or ""))
        for word in keyword_words(written)
    ]


def segments(text: str | None) -> list[list[str]]:
    return [toks for seg in _SEGMENT_BREAK.split(text or "") if (toks := words(seg))]


def ngrams(
    text: str | None,
    max_n: int,
    stopwords: Collection[str],
    brand: str | None = None,
) -> list[str]:
    """1..max_n-grams; a gram is dropped if it contains the brand or starts/ends with a stopword."""
    folded_brand = _fold(brand) if brand else None
    out: list[str] = []
    for tokens in segments(text):
        for n in range(1, max_n + 1):
            for i in range(len(tokens) - n + 1):
                gram = tokens[i:i + n]
                if folded_brand in gram:
                    continue
                if gram[0] in stopwords or gram[-1] in stopwords:
                    continue
                out.append(" ".join(gram))
    return out


def core_words(text: str | None) -> list[str]:
    tokens = words(text)
    return [w for w in tokens if w not in SEARCH_MODIFIERS] or tokens


# Scripts written without spaces: "瞑想アプリ" is one word to \w, and so is a title that contains it.
_UNSPACED = re.compile("[\u0e00-\u0e7f\u3040-\u30ff\u3400-\u9fff]")


def mentions_core(title: str | None, core: Collection[str]) -> bool:
    """``covers_core`` that also finds words of a script without spaces inside a longer run."""
    folded, title_words = _fold(title or ""), set(words(title))
    return bool(core) and all(
        w in title_words or (_UNSPACED.search(w) is not None and w in folded) for w in core
    )


def covers_core(title: str | None, core: Collection[str]) -> bool:
    return bool(core) and set(core) <= set(words(title))


# Hebrew, Arabic, Thai, Lao, Burmese, Khmer, kana, Han and Hangul: written without spaces, or with
# articles and particles attached to the word, so a term sits inside a longer run of letters.
_RUN_TOGETHER = re.compile(
    "[\u0590-\u06ff\u0750-\u077f\u0e00-\u0eff\u1000-\u109f\u1100-\u11ff\u1780-\u17ff\u3005-\u3007\u3040-\u30ff"
    "\u3400-\u4dbf\u4e00-\u9fff\uac00-\ud7af\uf900-\ufaff\uff66-\uff9f\U00020000-\U0003ffff]+"
)


@lru_cache(maxsize=4096)
def terms(text: str | None) -> tuple[str, ...]:
    """Words, with "Yogaヨガ" cut into "yoga" and "ヨガ"."""
    return tuple(words(_RUN_TOGETHER.sub(r" \g<0> ", text or "")))


def holds(present: Collection[str], needed: Iterable[str]) -> bool:
    """Whether a text with the terms ``present`` contains all of ``needed``."""
    return all(
        any(term in candidate for candidate in present) if _RUN_TOGETHER.match(term) else term in present
        for term in needed
    )
