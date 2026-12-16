# AI 可见性标准 —— 测量 AI 引擎实际上如何谈论你的品牌

[![License: MIT](https://img.shields.io/github/license/ieyer/ai-visibility-standard)](LICENSE)
[![离线测试](https://img.shields.io/badge/tests-offline%20unittest-lightgrey.svg)](#快速开始)
[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-blue.svg)](https://www.python.org/)
[![Zero dependencies](https://img.shields.io/badge/dependencies-zero-brightgreen.svg)](#快速开始)

**一套开放、可复现的 AI 回答品牌可见性测量标准——面向 GEO 从业者、出海品牌团队，以及需要能经得起追问的数字的研究者。**

**多数「GEO 工具」检查的是你的网站是否为 AI 做好了*准备*。本标准测量的是*结果*：AI 引擎实际上多常提及、引用和推荐你的品牌——带置信区间，逐引擎、逐语言报告。**

方法论公开、公式公开、代码公开，任何人都可以复核、复现、反驳。不同意见请到 [Issues](../../issues) 提出，并附上你的采样数据。

> **本仓库是什么 / 不是什么：**它提供标准本身、v1 准备度体检器（`audit_engine`，非 A 层门槛检查器），以及在*你自己采样*的 AI 回答上运行的 B 层指标计算。它**不**提供各引擎的采样器，也不含真实面板数据（自带示例为合成数据）。见[诚实边界](#诚实边界)。

> 🌐 [English README](README.md) · 📄 [白皮书](whitepaper/)（中文全文、英文执行摘要） · ▶️ **[免费在线检查](https://www.negency.com/en/audit/)**

白皮书 v1.1 已发布（2026-11-25）：中文全文见 [whitepaper/whitepaper-zh.md](whitepaper/whitepaper-zh.md)，英文执行摘要见 [whitepaper/whitepaper-en.md](whitepaper/whitepaper-en.md)；在线版与 PDF 下载见 https://www.negency.com/zh/reports/ai-visibility-whitepaper/。本仓库的完整标准文档见 [STANDARD.md](STANDARD.md)。

## 为什么需要这个标准

| | 典型的准备度检查器 | 本标准（v2） |
|---|---|---|
| 测什么 | 你网站上的 artifact（robots.txt、schema、llms.txt） | AI 回答本身：提及、引用、位置、准确度 |
| 计分 | 一个混合的 0–100 总分，权重不公开 | **没有混合总分**——八维剖面，每维带 bootstrap 95% CI |
| 引擎 | 混在一起 | 逐引擎 / 模型 / 语言 / 界面分别报告（跨引擎域名重叠仅 Jaccard ≈ 0.10–0.25） |
| 不确定度 | 无 | 每个比率都带 `n` 与 95% CI；噪声 floor 以内的变化不报为升降 |
| 采样 | 一次性快照 | 冻结、版本化的题集；每题每天 ≥7 次采样；每份报告附完整披露块 |
| 适合谁 | 上线前的一次快速卫生检查 | 需要向客户、上级或论文审稿人报告 AI 可见性的人 |

**五条设计原则**：测结果，不测 artifact；所有数字带不确定度；逐引擎、逐语言、逐界面，不混合；每个缺口对应整改动作；保证方法，不保证结果。

## 三层结构

- **A 层——二值门槛**（通过 / 不通过，不计分）：AI 爬虫可达、服务端渲染、基础可达、实体口径一致、联系与信任、内容可答。→ 标准已规定，门槛检查器代码尚无；`audit_engine` 是更早的 v1 体检器（见下方遗留总分说明）
- **B 层——结果八维**（每维带置信区间）：提及率与声量份额 · 引用份额与质量 · 引用影响 · 位置与推荐 · 事实准确度 · 情感与叙事 · 检索资格与证据密度 · 第三方提及足迹。→ 本仓库可运行：`metrics`（输入为你采样的 AI 回答）
- **C 层——条件维度**：转化与流量、Agentic Commerce 就绪度、新鲜度与延迟。仅在适用时测量——**不适用则标注 N/A，永不打 0 分**。→ 标准中有定义，暂无参考代码。

完整规范见 [STANDARD.md](STANDARD.md)。采样纪律（违反则报告无效）：冻结题集版本化；每题每天 ≥7 次采样；所有比率带 bootstrap 95% CI；逐引擎、逐模型版本、逐语言、逐界面报告；每份报告附完整披露块（题集哈希、引擎与模型版本、采集面、采样次数、日期、分母定义）。

## 快速开始

零依赖，Python 3.10+。第 2、3 步完全离线；第 1 步会抓取目标站点。

```bash
git clone https://github.com/ieyer/ai-visibility-standard
cd ai-visibility-standard

# 1) 用 v1 体检器检查一个网站（非 A 层门槛判定）（把 your-domain.com 换成你的域名）
python -m audit_engine your-domain.com

# 2) 从采样的 AI 回答（CSV）计算 B 层结果指标，逐引擎分别报告
#    自带示例为合成数据；换成你自己的 CSV 时沿用相同格式，
#    列格式见 metrics/metrics.py 顶部的文档
python -m metrics examples/synthetic_runs.csv --by-engine
python -m metrics examples/synthetic_runs.csv --engine chatgpt

# 3) 跑离线测试套件
python -m unittest discover -s tests -v
```

输出为 JSON。B 层每项指标含 `value`、`n`（分母）、`ci95`（bootstrap 95% 置信区间）——没有样本量和区间的数字，在本标准下不构成结果。样本为空时指标值为 `null`——本代码不编造数字。

> **关于 `audit_engine` 的 `total_score`（遗留字段）：**现行 `audit_engine` 是 v1「准备度卫生」体检的实现，输出仍含一个 0–100 的加权 `total_score` 及五类分项、`top_issues`（最严重的 5 个问题）、`fetched_at`；站点不可达时返回 `total_score: null` 与错误说明，不抛异常。这个总分是 v1 遗留输出，**不是 v2 的可见性分数**：v2 没有混合总分（见 [STANDARD.md](STANDARD.md)「v1 的『总分 100』在 v2 中不存在」）。引用体检结果时应报告具体问题，不要把 `total_score` 当作 AI 可见性结论对外报告。

### 导出格式（JSON / CSV / Markdown）

两个 CLI 默认输出 JSON（schema 不变），可用 `--format` 切换、`--output` 写文件；
`--lang zh|en` 只影响 Markdown 语言。CSV 为长表（一行一检查项 / 一指标），
列只追加、不改名；单元格以 `= + - @` 等开头时会前置 `'` 防电子表格公式注入。

```bash
python -m audit_engine example.com --format md --lang en --output report.md
python -m audit_engine example.com --format csv > checks.csv
python -m metrics examples/synthetic_runs.csv --by-engine --format csv > metrics.csv
python -m metrics examples/synthetic_runs.csv --format md
```

- audit CSV 列：`domain,fetched_at,total_score,category,category_score,check_id,label_zh,label_en,status,detail,detail_en,is_top_issue,top_issue_rank`（站点不可达时一行 `status=error`）
- metrics CSV 列：`engine,n_runs,n_prompts,metric,metric_label_zh,metric_label_en,value,n,ci95_low,ci95_high,note`（9 指标 + `b3_citation_influence` 说明行）
- 单独拷贝 `audit_engine/audit.py` 使用时需连带 `audit_engine/export.py`。

## 评分解释层 explain-v1

`metrics` 默认输出 9 个指标的剖面（每个指标 `value / n / ci95`），**不合成综合总分**。解释层是可选增量：给每个数字补齐分子、分母与分母口径、公式、方向、不确定度、状态（含 `None` 的原因）、一句人话解读、误读警告和单条 run 敏感度，让任何读者能用原始 CSV 手算复现。默认不改变现有 JSON 输出。

```python
from metrics import load_runs
from metrics.explain import explain_summary, explain_by_engine, render_markdown

rows = load_runs("examples/synthetic_runs.csv")
report = explain_summary(rows, engine="chatgpt")   # 原 summarize 字段不变，另加 explanation 键
print(render_markdown(report["explanation"]))

reports = explain_by_engine(rows)                  # 逐引擎解释，禁止跨引擎混合
```

### 每个指标解释什么

| 字段 | 含义 |
|---|---|
| `numerator / denominator` | 分子/分母，可手算复现 `value`（PAWC 为均值型，`numerator` 为 `null`，另给 `components` 拆解） |
| `formula_zh / denominator_scope` | 公式与分母口径；条件分母（仅被引/仅被提及 run）必须显式标注，指标间不可直接比大小、不可平均 |
| `direction` | `higher_is_better` / `lower_is_better`（幽灵引用率、平均位置越低越好） |
| `n / ci95 / ci_width` | 样本量与 95% bootstrap CI；点估计与不确定度同级展示 |
| `status / flags` | `ok` / `low_sample` / `wide_ci` / `no_runs` / `zero_denominator` |
| `interpretation_zh / caveats` | 人话解读与误读警告，渲染时不得省略 |
| `sensitivity` | 1 条 run 翻转时该指标的精确变化量，假设写在 `note_zh` 里 |

9 个指标的分母口径：提及率/推荐率/短名单率 = 全部 run；SoV = 全部品牌提及总数；引用份额 = 全部引用总数（这两者的 `n` 是 run 数、不是分母）；幽灵引用率 = 仅被引 run；平均位置/Top-3 率 = 仅被提及 run；PAWC = 仅被引且被提及 run。平均位置/Top-3 条件于被提及，存在选择效应（提及率上升时平均位置可能暂时「变差」），须与提及率同看。

### None 不是 0 分

`value=null` 时 `status` 必给出原因：`no_runs`（该引擎无采样）、`zero_denominator`（有采样但分母为 0，如从未被引用、引用总数为 0、从未被提及），解读句会指明先解决什么。真实为零（如提及率 0/210）保持 `value=0.0`，与无定义严格分开。

### 读 CI 与阈值

- 两期比较先看 95% CI 是否重叠；重叠时不宣称上升/下降。
- `low_sample`（默认 `n < 30`）与 `wide_ci`（默认比率类 CI 宽度 `> 0.20`）是**启发式警告线**（输出中标 `heuristic: true`，可通过 `min_n` / `max_ci_width` 配置），不是标准条文，不产生合格/不合格裁决；命中时解读自动降级为「仅供参考」。
- CI 为百分位 bootstrap（默认 10,000 次、固定种子 `20261124`），`explanation.reproducibility` 记录 `boot/seed` 以便第三方复现。

### 边界

- 解释层只覆盖 `metrics/` 已实现的 B1/B2/B4 九指标；B3 吸收度等维度不在本 CSV 口径内，落地时按同一注册表模式增补。
- `by_prompt` 只给逐题提及率/推荐率的轻量拆解；需要逐题全量解释时对该题 rows 单独调用 `explain_summary`。
- 结构化输出含中英双语标签（`label_zh/label_en`），Markdown 渲染目前为中文。

## 仓库结构

```
├── STANDARD.md            标准全文（A/B/C 三层、采样纪律、缺口→整改映射）
├── whitepaper/            白皮书 v1.1（中文全文 + 英文执行摘要，Markdown 版）
│   ├── whitepaper-zh.md   中文全文（54 条参考文献）
│   └── whitepaper-en.md   英文执行摘要、目录与关键数字
├── audit_engine/          v1 准备度体检器（独立版，纯标准库；含遗留 total_score，见上）
├── metrics/               B 层结果指标计算 + bootstrap CI（纯标准库）
├── examples/              合成示例数据（60 行，完全虚构，固定种子）
│   ├── synthetic_runs.csv 合成示例采样数据
│   └── generate_synthetic.py  合成数据生成器（固定种子，可复现）
└── tests/                 离线测试（审计引擎 7 项 + 指标 13 项）
```

## 诚实边界

- **示例数据是合成的。** `examples/synthetic_runs.csv` 由固定种子随机生成，仅演示用法；本仓库不含任何真实面板测量数据。
- **不提供引擎采样器。** 从 ChatGPT / Gemini / Perplexity 等引擎采集回答是你自己的管线（或一项贡献，见下）；本仓库标准化的是采集到的回答如何被测量。
- **`audit_engine` 只是 v1 准备度卫生检查，不是 A 层门槛判定，也不是可见度的代理指标**——这正是 v2 要终结的混淆。其遗留 `total_score` 同理，不得作为可见性分数引用。
- **本标准保证方法，不保证排名或结果。** 任何向你承诺保证 AI 排名的人，卖的是别的东西。
- **没有混合总分，也没有跨引擎混合数字。** B 层八维分开报告；跨引擎域名重叠极低（Jaccard 约 0.10–0.25），混合数字没有测量意义。权重不公开的总分只会把「哪弱」藏起来。
- **没有不确定度的比率不进报告。** 所有比率带 bootstrap 95% CI；变化不跨过噪声 floor，不报「上升 / 下降」。
- **v1 引擎的定位。** `audit_engine` 取自 Negency 官网仓库（NegencyPro，提交 f9721f2，`core/audit.py`），唯一改动是去掉 Django 依赖（改用标准库 `datetime`），评分逻辑与行为完全一致；v2 中它定位为 v1 体检工具，不承担 A 层门槛判定。

## 参与贡献

欢迎 Issues 与 PR——尤其欢迎：新的引擎采样器、标准的翻译，以及与我们的数字*不一致*的复现（请附题集、样本量与原始回答，使分歧可核查）。见 [CONTRIBUTING.md](CONTRIBUTING.md)。

如果这套方法论对你有用，一颗 ⭐ star 能帮其他 GEO 从业者找到它。

## 许可证

MIT，见 [LICENSE](LICENSE)。

由 [Negency](https://www.negency.com)（上海熵宜信息技术有限公司）构建——为出海品牌做 AI 可见性测量。
