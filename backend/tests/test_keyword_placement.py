"""Bug 097: a tracked phrase is placed when its words are, because Apple combines them."""
from __future__ import annotations

import pytest

from app.services.metadata.coloring import classify_keyword


@pytest.mark.parametrize(("keyword", "name", "subtitle", "field", "placement"), [
    ("sleep timer", "Calm", "Relax", "sleep,timer", "keywords"),
    ("breathing", "Calm", "Relax", "breathing timer,calm", "keywords"),
    ("sleep timer", "Sleep & Relax", "Calm", "timer", "keywords"),
    ("timer sleep", "Sleep Timer", None, None, "title"),
    ("sleep timer", "Calm", "Timer for Sleep", None, "subtitle"),
    ("art", "Smart Timer", "Party", "start", "none"),
    ("sleep timer", "Sleep", "Relax", "sounds", "none"),
])
def test_a_phrase_is_placed_by_its_words(keyword, name, subtitle, field, placement):
    assert classify_keyword(keyword, name, subtitle, field) == placement


@pytest.mark.parametrize(("keyword", "name", "field", "placement"), [
    ("瞑想", "やさしい瞑想アプリ", None, "title"),
    ("冥想", "每日冥想", None, "title"),
    ("สมาธิ", "แอปสมาธิ", None, "title"),
    ("명상", "명상과 수면", None, "title"),
    ("تأمل", "التأمل والنوم", None, "title"),
    ("מדיטציה", "המדיטציה שלי", None, "title"),
    ("睡眠", "ヨガ", "睡眠音,呼吸", "keywords"),
    ("yoga", "Yogaヨガ", None, "title"),
    ("yoga ヨガ", "Yogaヨガ", None, "title"),
    ("art", "Smartヨガ", None, "none"),
    ("5分", "15分瞑想", None, "none"),
    ("瞑想", "ヨガ", "呼吸", "none"),
])
def test_scripts_without_spaces_match_inside_longer_text(keyword, name, field, placement):
    assert classify_keyword(keyword, name, None, field) == placement
