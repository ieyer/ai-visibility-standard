# 示例数据说明

`synthetic_runs.csv` 是**合成数据**：由 `generate_synthetic.py`（固定种子 42）
生成的 60 行虚构采样 run，仅用于演示指标模块的用法与输出格式。

- 引擎名（chatgpt / perplexity）是真实的，但所有提及、引用、位置数字均为随机生成。
- `prompt_id`（Q01–Q10）为占位编号，不对应任何真实题集。
- 本仓库不含任何真实面板测量数据。

重新生成：`python examples/generate_synthetic.py`

## 示例报告索引（全部虚构）

- [`example-b2b-saas.md`](example-b2b-saas.md) — 示例一：B2B SaaS 双引擎
  剖面报告（虚构品牌 HarborDesk，逐引擎报告、无总分、A6 不通过、
  C1/C2 标注 N/A）。**全部虚构，禁止作为测量结果引用。**
- [`example-china-panel.md`](example-china-panel.md) — 示例二：中国面板
  消费硬件报告（虚构品牌青禾出行，App/Web 逐界面报告、试点标注、
  信源平台拆分、C2/C3 适用）。**全部虚构，禁止作为测量结果引用。**

与 `synthetic_runs.csv` 的区别：CSV 演示指标计算，上述两份示例演示
**报告形态**（披露块、剖面、诊断）。两份示例的品牌、竞品、引擎、模型
版本、题集、日期与所有数字均为编造，域名用保留后缀 `.example`；
置信区间为示意值，真实报告须由 bootstrap 计算产生。
- [`demo_runs.md`](demo_runs.md) — 虚构示例数据 `demo_runs.csv`（24 行）与手算期望值 `demo_expected.json`；**全部虚构，禁止作为测量结果引用。**
