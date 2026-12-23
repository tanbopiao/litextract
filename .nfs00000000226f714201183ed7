# litextract

文献条目批量抽取与可信度评级算子包 v0.1.0 —— 官网《研究工业化流水线技术白皮书》
（Research Pipeline V1.0）第一圈算子化：**文献抽取（批量提取 + 可信度评分）**。

署名：元极恒一 / 火斗云智AIOS ｜ License：Apache-2.0 ｜ 纯标准库，零第三方依赖。

白皮书页：<https://huodouai.com/whitepaper/research-pipeline-whitepaper.html>

## 能力（第一圈）

- 文献条目批量提取：从资料文本提取标题 / 摘要 / URL / 年份信号词
- 规则可信度评分 0–5：来源类型（可信域名白名单）+ 年份新鲜度 + 锚完整度
- 结构化 JSON 输出：`id / title / url / year / credibility / summary`
- JSONL append-only 台账

## 诚实边界（随版声明）

- 评分为**规则版**，非模型级语义理解；低可信如实输出低分，不冒充高可信
- 第二圈（信息整合 / 分析框架 / 白皮书产出）与第三圈（治理秩序归档）为占位，
  调用如实抛 `NotImplementedError`

## 分域声明

- 与 claim-sieve（断言级分级与来源锚校验）不同域：本包管**文献条目级**抽取与评级
- 与 knowledge_retriever（知识检索）不同域：检索管"找"，本包管"抽与评"

## 用法

```bash
pip install litextract

# 从资料文本抽取（可选 --ledger 写 JSONL 台账）
litextract extract --input material.txt --ledger ledger.jsonl

# 内置演示 / 自检
litextract demo
litextract selftest
```

```python
from litextract import extract_entries, average_credibility

entries = extract_entries(open("material.txt", encoding="utf-8").read())
print(average_credibility(entries))
```

## 铁律（承白皮书）

1. 研究结论必须有真实文献支撑，禁止编造引用
2. 可信度评分如实标注，低可信不冒充高可信

## 验证

`litextract selftest` 17 项全绿；`tests/` 单测 11 项全绿。
