#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""litextract -- 文献条目批量抽取与可信度评级算子包 v0.1.0

源自官网《研究工业化流水线技术白皮书》Research Pipeline V1.0 第一圈算子化：
文献抽取（批量提取 + 可信度评分）。署名：元极恒一 / 火斗云智AIOS。Apache-2.0。

第一圈（本版实现）：
  - 文献条目批量提取：从资料文本提取标题 / 摘要 / URL / 年份信号词
  - 规则可信度评分 0-5：来源类型 + 年份新鲜度 + 锚完整度等规则信号
    （规则版，非模型级语义理解；低可信如实标注，不冒充高可信）
  - 结构化 JSON 输出：id / title / url / year / credibility / summary
  - JSONL append-only 台账
第二圈（占位，NotImplementedError）：信息整合、分析框架、白皮书产出
第三圈（占位，NotImplementedError）：治理秩序归档（确权 + 锁档）

分域声明：与 claim-sieve（断言级分级与来源锚校验）不同域——本包管文献条目级
结构化抽取与可信度评级；与 knowledge_retriever（知识检索）不同域——检索管
"找"，本包管"抽与评"。

纯标准库，零第三方依赖。CLI：extract / demo / selftest。
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

__version__ = "0.1.0"
SCHEMA_VERSION = "litextract/v1"
LEDGER_DEFAULT = "litextract_ledger.jsonl"

# ---------------------------------------------------------------- 常量与信号表

# 高可信来源域名信号（规则版白名单，非穷举）
TRUSTED_DOMAIN_SIGNALS = (
    "arxiv.org", "doi.org", "nature.com", "science.org", "ieee.org",
    "acm.org", "springer.com", "sciencedirect.com", "wiley.com",
    "plos.org", "pnas.org", "cell.com", "gov", ".edu",
)

URL_RE = re.compile(r"https?://[^\s)>\]\"']+")
YEAR_RE = re.compile(r"\b(19[89]\d|20[0-3]\d)\b")
ENTRY_SPLIT_RE = re.compile(r"\n\s*\n+(?=[-\*\u2022\[\]\d]|\S)")
LIST_MARKER_RE = re.compile(r"^\s*(?:[-*\u2022]|\[\d+\]|\(\d+\)|\d+[.、)])\s*")

MIN_TITLE_LEN = 4
MIN_ENTRY_SCORE_LEN = 12  # 少于该字符的碎行不成条目


# ---------------------------------------------------------------- 数据结构

def make_entry(
    entry_id: str,
    title: str,
    url: str,
    year: Optional[int],
    credibility: int,
    summary: str,
) -> Dict[str, Any]:
    """构造一条符合白皮书 schema 的文献条目。"""
    return {
        "id": entry_id,
        "title": title,
        "url": url,
        "year": year,
        "credibility": credibility,
        "summary": summary,
    }


# ---------------------------------------------------------------- 抽取

def _split_blocks(text: str) -> List[str]:
    """按空行 / 列表项把资料文本切成候选块。"""
    blocks: List[str] = []
    for para in ENTRY_SPLIT_RE.split(text):
        para = para.strip()
        if not para:
            continue
        lines = [ln.strip() for ln in para.splitlines() if ln.strip()]
        if not lines:
            continue
        # 单块内含多个列表项时按行再拆
        if len(lines) > 1 and sum(1 for ln in lines if LIST_MARKER_RE.match(ln)) >= 2:
            current: List[str] = []
            for ln in lines:
                if LIST_MARKER_RE.match(ln) and current:
                    blocks.append(" ".join(current))
                    current = []
                current.append(LIST_MARKER_RE.sub("", ln, count=1))
            if current:
                blocks.append(" ".join(current))
        else:
            blocks.append(" ".join(LIST_MARKER_RE.sub("", ln, count=1) for ln in lines))
    return [b for b in blocks if len(b) >= MIN_ENTRY_SCORE_LEN]


def _parse_block(block: str) -> Optional[Dict[str, Any]]:
    """从单个候选块解析出 title / url / year / summary 原料。"""
    urls = URL_RE.findall(block)
    url = urls[0].rstrip(".,;:") if urls else ""
    # 先剔除 URL 再找年份信号，避免把 URL 内嵌数字（如日期路径）误当年份
    body = block.replace(url, " ") if url else block
    years = [int(y) for y in YEAR_RE.findall(body)]
    year = max(years) if years else None  # 取最新年份信号
    if year is not None:
        body = YEAR_RE.sub(" ", body)

    sentences = [s.strip() for s in re.split(r"(?<=[。.!?！？])\s*", body) if s.strip()]
    if not sentences:
        return None
    title = sentences[0].strip(" 　-–—:：,，;；")
    summary = " ".join(sentences[1:]).strip() if len(sentences) > 1 else ""
    if len(title) < MIN_TITLE_LEN:
        return None
    return {"title": title, "url": url, "year": year, "summary": summary}


def score_credibility(
    title: str,
    url: str,
    year: Optional[int],
    summary: str,
    now: Optional[datetime] = None,
) -> int:
    """规则可信度评分 0-5（如实标注：规则版，非模型级语义理解）。

    信号：来源类型（URL 有无 + 可信域名）+ 年份新鲜度 + 锚完整度
    （标题长度、摘要充实度）。低可信如实输出低分。
    """
    now = now or datetime.now(timezone.utc)
    score = 1.0
    if url:
        score += 1.5
        low = url.lower()
        if any(sig in low for sig in TRUSTED_DOMAIN_SIGNALS):
            score += 0.5
    if year is not None:
        age = now.year - year
        if age <= 3:
            score += 1.0
        elif age <= 10:
            score += 0.5
    if len(title) >= 8:
        score += 0.5
    if len(summary) >= 20:
        score += 0.5
    # 锚完整度封顶：无可信域、无年份、摘要单薄的条目不给高分（低可信如实）
    trusted = bool(url) and any(sig in url.lower() for sig in TRUSTED_DOMAIN_SIGNALS)
    if not trusted and year is None and len(summary) < 20:
        score = min(score, 2.0)
    return int(max(0, min(5, round(score))))


def extract_entries(text: str, prefix: str = "L") -> List[Dict[str, Any]]:
    """批量提取文献条目并逐条评分，输出白皮书 schema JSON 列表。"""
    entries: List[Dict[str, Any]] = []
    for idx, block in enumerate(_split_blocks(text), start=1):
        parsed = _parse_block(block)
        if parsed is None:
            continue
        cred = score_credibility(
            parsed["title"], parsed["url"], parsed["year"], parsed["summary"]
        )
        entries.append(
            make_entry(
                entry_id=f"{prefix}{idx:03d}",
                title=parsed["title"],
                url=parsed["url"],
                year=parsed["year"],
                credibility=cred,
                summary=parsed["summary"],
            )
        )
    return entries


def average_credibility(entries: List[Dict[str, Any]]) -> Optional[float]:
    """平均可信度；空清单返回 None（不虚构均值）。"""
    if not entries:
        return None
    return round(sum(e["credibility"] for e in entries) / len(entries), 2)


# ---------------------------------------------------------------- 台账（append-only）

def append_ledger(entries: List[Dict[str, Any]], ledger_path: str = LEDGER_DEFAULT,
                  source_note: str = "") -> int:
    """JSONL append-only 台账；返回本次追加条数。目录不存在时自动创建。"""
    if not entries:
        return 0
    d = os.path.dirname(os.path.abspath(ledger_path))
    os.makedirs(d, exist_ok=True)
    ts = datetime.now(timezone.utc).isoformat()
    with open(ledger_path, "a", encoding="utf-8") as f:
        for e in entries:
            rec = {"ts": ts, "schema": SCHEMA_VERSION, "source_note": source_note, "entry": e}
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    return len(entries)


def load_ledger(ledger_path: str = LEDGER_DEFAULT) -> List[Dict[str, Any]]:
    """读回台账全部记录。"""
    if not os.path.exists(ledger_path):
        return []
    out: List[Dict[str, Any]] = []
    with open(ledger_path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                out.append(json.loads(line))
    return out


# ---------------------------------------------------------------- 第二/三圈占位（如实 NotImplemented）

def integrate_information(entries: List[Dict[str, Any]]) -> None:
    """第二圈：信息整合（语义层）。本版占位。"""
    raise NotImplementedError(
        "信息整合属第二圈（语义层），litextract 0.1.0 仅实现第一圈文献抽取与评级"
    )


def build_analysis_framework(entries: List[Dict[str, Any]]) -> None:
    """第二圈：分析框架。本版占位。"""
    raise NotImplementedError("分析框架属第二圈（语义层），见 integrate_information 同因占位")


def produce_whitepaper(entries: List[Dict[str, Any]]) -> None:
    """第二圈：白皮书产出。本版占位。"""
    raise NotImplementedError("白皮书产出属第二圈（语义层），见 integrate_information 同因占位")


def governance_archive(entries: List[Dict[str, Any]]) -> None:
    """第三圈：治理秩序归档（确权 + 锁档）。本版占位。"""
    raise NotImplementedError("治理秩序归档属第三圈，litextract 0.1.0 未实现")


# ---------------------------------------------------------------- 演示样例（白皮书实测同型）

DEMO_TEXT = """联邦记忆池架构：跨智能体共享长期记忆的池化设计方案。相关综述见
https://arxiv.org/abs/2410.99999 ，发表于 2025 年，提出记忆池分片与一致性协议。

某博客随笔：今天天气不错，出去走了一圈。
https://example.com/blog/20210301

Privacy policy page. https://example.com/privacy

跨平台记忆同步实证研究：对三类同步策略在异构设备上的收敛时延做了对照实验，
数据集与复现脚本均已开源，结论支持分片池化方案。来源 https://doi.org/10.1000/xyz123
（2026 年收录）。
"""


def run_demo() -> Dict[str, Any]:
    """演示：对内置样例执行抽取 + 评分 + 台账写入。"""
    entries = extract_entries(DEMO_TEXT)
    avg = average_credibility(entries)
    n = append_ledger(entries, source_note="demo")
    return {"entries": entries, "average_credibility": avg, "ledger_appended": n}


# ---------------------------------------------------------------- selftest

def selftest() -> bool:
    """内置自检：覆盖抽取、评分、台账、占位与边界。"""
    ok = True

    def check(name: str, cond: bool) -> None:
        nonlocal ok
        if not cond:
            ok = False
            print(f"[FAIL] {name}")
        else:
            print(f"[ ok ] {name}")

    entries = extract_entries(DEMO_TEXT)
    check("demo 抽取条目数 >= 2", len(entries) >= 2)
    first = entries[0]
    check("schema 六字段齐全",
          set(first.keys()) == {"id", "title", "url", "year", "credibility", "summary"})
    check("首条捕获 arxiv URL", "arxiv.org" in first["url"])
    check("首条捕获年份 2025", first["year"] == 2025)
    check("可信域加分：首条评分 >= 4", first["credibility"] >= 4)
    blog = next((e for e in entries if "example.com/blog" in e["url"]), None)
    check("随笔条目被抽出", blog is not None)
    if blog:
        check("随笔条目评分 <= 3（低可信如实）", blog["credibility"] <= 3)
    privacy = next((e for e in entries if "privacy" in e["url"]), None)
    check("隐私页碎片不成条目或低分", privacy is None or privacy["credibility"] <= 2)
    check("空文本抽取返回空", extract_entries("") == [])
    check("平均可信度计算正确", average_credibility(
        [{"credibility": 3}, {"credibility": 4}]) == 3.5)
    check("空清单平均可信度为 None", average_credibility([]) is None)

    import tempfile
    with tempfile.TemporaryDirectory() as td:
        lp = os.path.join(td, "ledger.jsonl")
        n1 = append_ledger(entries[:1], ledger_path=lp, source_note="t1")
        n2 = append_ledger(entries[1:2], ledger_path=lp, source_note="t2")
        recs = load_ledger(lp)
        check("台账 append-only 计数", n1 == 1 and n2 == 1 and len(recs) == 2)
        check("台账记录含 schema 与 entry",
              recs[0]["schema"] == SCHEMA_VERSION and recs[0]["entry"]["id"] == entries[0]["id"])

    for fn in (integrate_information, build_analysis_framework,
               produce_whitepaper, governance_archive):
        try:
            fn([])
            check(f"{fn.__name__} 占位应抛 NotImplementedError", False)
        except NotImplementedError:
            check(f"{fn.__name__} 占位如实抛错", True)

    print("selftest:", "PASS" if ok else "FAIL")
    return ok


# ---------------------------------------------------------------- CLI

def _cmd_extract(args: argparse.Namespace) -> int:
    with open(args.input, "r", encoding="utf-8") as f:
        text = f.read()
    entries = extract_entries(text, prefix=args.prefix)
    avg = average_credibility(entries)
    if args.ledger:
        append_ledger(entries, ledger_path=args.ledger, source_note=args.input)
    payload = {
        "schema": SCHEMA_VERSION,
        "source": args.input,
        "count": len(entries),
        "average_credibility": avg,
        "entries": entries,
    }
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0


def _cmd_demo(_args: argparse.Namespace) -> int:
    print(json.dumps(run_demo(), ensure_ascii=False, indent=2))
    return 0


def _cmd_selftest(_args: argparse.Namespace) -> int:
    return 0 if selftest() else 1


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="litextract", description=__doc__.splitlines()[0])
    p.add_argument("--version", action="version", version=f"litextract {__version__}")
    sub = p.add_subparsers(dest="command", required=True)

    pe = sub.add_parser("extract", help="从资料文本文件抽取文献条目")
    pe.add_argument("--input", required=True, help="资料文本路径")
    pe.add_argument("--prefix", default="L", help="条目 ID 前缀（默认 L）")
    pe.add_argument("--ledger", default=None, help="可选 JSONL 台账路径（append-only）")
    pe.set_defaults(func=_cmd_extract)

    pd = sub.add_parser("demo", help="内置样例演示")
    pd.set_defaults(func=_cmd_demo)

    ps = sub.add_parser("selftest", help="内置自检")
    ps.set_defaults(func=_cmd_selftest)
    return p


def main(argv: Optional[List[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    sys.exit(main())
