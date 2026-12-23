"""Tokenizer shared by title mining, listing extraction, difficulty and the field packer."""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Collection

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
