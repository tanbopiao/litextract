# -*- coding: utf-8 -*-
"""litextract 单元测试（pytest 风格，纯标准库被测对象）。"""

import os
import sys
import tempfile
from datetime import datetime, timezone

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from litextract import (  # noqa: E402
    DEMO_TEXT,
    SCHEMA_VERSION,
    append_ledger,
    average_credibility,
    build_analysis_framework,
    extract_entries,
    governance_archive,
    integrate_information,
    load_ledger,
    make_entry,
    produce_whitepaper,
    score_credibility,
)

NOW = datetime(2026, 12, 23, tzinfo=timezone.utc)


def test_schema_fields():
    e = extract_entries(DEMO_TEXT)[0]
    assert set(e.keys()) == {"id", "title", "url", "year", "credibility", "summary"}


def test_extract_arxiv_entry():
    entries = extract_entries(DEMO_TEXT)
    e = next(x for x in entries if "arxiv.org" in x["url"])
    assert e["year"] == 2025
    assert e["credibility"] >= 4
    assert e["id"].startswith("L")


def test_low_credibility_honest():
    entries = extract_entries(DEMO_TEXT)
    blog = next(x for x in entries if "example.com/blog" in x["url"])
    assert blog["credibility"] <= 3


def test_year_not_from_url_digits():
    # URL 内嵌日期路径不应被当作年份信号
    text = "某条目说明文字足够长一些。https://example.com/blog/20210301"
    e = extract_entries(text)[0]
    assert e["year"] is None


def test_empty_text():
    assert extract_entries("") == []


def test_score_bounds():
    assert score_credibility("t", "", None, "", now=NOW) == 1
    assert 0 <= score_credibility("标题够长", "https://arxiv.org/abs/x", 2026,
                                  "摘要足够长" * 5, now=NOW) <= 5


def test_average_credibility():
    assert average_credibility([{"credibility": 3}, {"credibility": 4}]) == 3.5
    assert average_credibility([]) is None


def test_make_entry():
    e = make_entry("L001", "t", "u", 2025, 3, "s")
    assert e == {"id": "L001", "title": "t", "url": "u", "year": 2025,
                 "credibility": 3, "summary": "s"}


def test_ledger_roundtrip():
    entries = extract_entries(DEMO_TEXT)[:2]
    with tempfile.TemporaryDirectory() as td:
        lp = os.path.join(td, "l.jsonl")
        assert append_ledger(entries[:1], ledger_path=lp, source_note="a") == 1
        assert append_ledger(entries[1:2], ledger_path=lp, source_note="b") == 1
        recs = load_ledger(lp)
        assert len(recs) == 2
        assert recs[0]["schema"] == SCHEMA_VERSION
        assert recs[0]["entry"]["id"] == entries[0]["id"]
        assert recs[1]["source_note"] == "b"


def test_ledger_empty_noop():
    with tempfile.TemporaryDirectory() as td:
        lp = os.path.join(td, "none.jsonl")
        assert append_ledger([], ledger_path=lp) == 0
        assert not os.path.exists(lp)


def test_placeholders_raise():
    for fn in (integrate_information, build_analysis_framework,
               produce_whitepaper, governance_archive):
        try:
            fn([])
        except NotImplementedError:
            pass
        else:
            raise AssertionError(f"{fn.__name__} 应抛 NotImplementedError")
