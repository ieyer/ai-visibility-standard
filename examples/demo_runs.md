# demo_runs.csv — 虚构示例数据（fictional demo data）

> **全部虚构。** 品牌、竞品、引擎、问题、答案片段、所有数字均为编造，
> 不对应任何真实品牌、真实引擎测量或真实客户数据。域名使用保留后缀
> `.example`（不可注册、不可解析）。仅供 demo 与测试，**禁止**作为测量
> 结果引用，不得写进任何报告、案例或营销材料冒充实测。

与同目录 `synthetic_runs.csv`（60 行、固定种子生成的合成数据）的关系是
互补而非替代：本数据集 24 行、手工编排、每项指标可手算核对，引擎名也是
虚构的（`engine_alpha` / `engine_beta`），用途是 demo 讲解 + 单元测试的
期望值断言。字段与 `metrics/metrics.py` 输入 schema 逐列一致（11 列）。

## 1. 虚构设定

- 焦点品牌：Aurora Loom（极光织机），虚构的模块化智能台灯品牌，
  域名 `aurora-loom.example`。
- 虚构竞品（仅出现在叙事与计数里，CSV 不存竞品名）：
  LumenTrail、CobaltNest、PaperHarbor。均为编造名称，如与真实品牌重名
  纯属巧合。
- 虚构引擎：`engine_alpha`、`engine_beta`。真实使用时替换为实际引擎名，
  且按标准逐引擎报告、禁止跨引擎混合（下表「全部」列仅为手算核对用）。
- 虚构题集（冻结题集占位，版本 `demo-v1`）：

  | prompt_id | 问题（虚构） |
  |---|---|
  | Q01 | 适合小户型书桌的模块化台灯有哪些？ |
  | Q02 | 护眼台灯哪个品牌性价比高？ |
  | Q03 | 可调色温的台灯推荐，预算 1000 元以内。 |
  | Q04 | 租房党适合买什么样的台灯？ |

- 采样结构：2 引擎 × 4 题 × 每题 3 轮 = 24 runs。
  ⚠️ 标准要求每题每天 ≥7 次采样；本数据集每题每引擎只有 3 轮，
  **低于报告门槛**，只能演示格式与算法，不能产出可发布的可见性结论。

## 2. 字段与语义约束

| 列 | 含义 | 约束（语义层） |
|---|---|---|
| `run_id` | 采样编号 | 全表唯一 |
| `engine` | 引擎名 | 逐引擎报告，不混合 |
| `prompt_id` | 冻结题集编号 | 须在题集版本内 |
| `brand_mentioned` | 品牌名是否进答案正文 | 0/1 |
| `brand_cited` | 品牌域名是否进引用列表 | 0/1 |
| `position` | 品牌首次提及位置（1 起） | `brand_mentioned=1` 时必填且 `1 ≤ position ≤ all_brand_mentions`；未提及时必须留空 |
| `recommended` | 答案是否主动推荐 | 0/1；推荐不必然进对比短名单（见 D11） |
| `shortlisted` | 是否进入对比短名单 | 0/1；与 `recommended` 独立编码（见 D20：短名单但未推荐） |
| `cited_words` | 归因于品牌被引句子的答案词数 | `brand_cited=0` 时为 0；幽灵引用可 >0 但不计入 PAWC |
| `total_citations` | 本答案引用总数 | `≥ brand_cited` |
| `all_brand_mentions` | 本答案提到的不同品牌总数 | `≥ brand_mentioned`，且 `≥ position`（若有） |

本数据集满足全部约束，可作语义校验器的正样本。注意：现行 `load_runs`
只做列齐全与数值解析校验，**不校验**上表语义约束（如 0/1 取值、未提及
时 position 必须为空）；要拦脏数据需在导入层另加语义校验（负样本见 §7）。

四种提及×引用组合在本数据集中都有覆盖，可逐行对照讲解：

| 组合 | 示例行 | 含义 |
|---|---|---|
| 提及 + 引用 | D01 | 理想态：进正文且有自有域名背书 |
| 提及、未引用 | D04 | 靠第三方口碑被提及，自有站未被引 |
| 未提及、被引用 | D03 | 幽灵引用：域名被引但品牌名没进正文 |
| 均无 | D05 | 完全缺席 |

## 3. 编码示例（虚构答案片段 → 一行 CSV）

以下片段全部编造，仅示意人工/自动编码时如何落到字段：

1. D01 型：「首选 Aurora Loom，其模块化灯头可换……[aurora-loom.example]」
   → mentioned=1, cited=1, position=1（第一个被提及的品牌）,
   recommended=1（"首选"）, shortlisted=1。
2. D03 型（幽灵引用）：正文只提 LumenTrail 与 PaperHarbor，引用列表里
   却有 `aurora-loom.example` 的一篇参数页
   → mentioned=0, cited=1, position 留空。
3. D18 型：答案依次列了 5 个品牌，Aurora Loom 排第 5、无引用、无推荐
   → mentioned=1, cited=0, position=5, all_brand_mentions=5。

竞品名不进 CSV：现行 schema 只记焦点品牌标志与 `all_brand_mentions`
计数。若 demo 需要竞品级 SoV，需另设计长表（一行 = run × 品牌），那是
schema 扩展，不在本数据集范围内——不要往本 CSV 里加列冒充兼容。

## 4. 用法

在仓库根目录下运行（命令形态与 README 一致）：

```bash
python -m metrics examples/demo_runs.csv --by-engine
python -m metrics examples/demo_runs.csv --engine engine_alpha
```

对照 §6 表格核对 `value` / `n`；demo 时先讲 §2 的四种组合，再讲 §6 的
分母差异，最后强调 §1 的采样量警告（3 轮/题不够发布）。

## 5. 指标定义（手算口径）

| 指标 | 分子 | 分母 |
|---|---|---|
| B1 提及率 | `brand_mentioned=1` 的 runs | 全部 runs |
| B1 声量份额 SoV | `brand_mentioned=1` 的 runs | Σ `all_brand_mentions` |
| B2 引用份额 | `brand_cited=1` 的 runs | Σ `total_citations` |
| B2 幽灵引用率 | `brand_cited=1` 且 `brand_mentioned=0` 的 runs | `brand_cited=1` 的 runs |
| B4 PAWC | Σ（被引且被提及行的 `cited_words × (1/2)^(position-1)`） | 被引且被提及的 runs |
| B4 平均位置 | Σ `position`（被提及行） | 被提及 runs |
| B4 Top-3 率 | `position ≤ 3` 的 runs | 被提及 runs |
| B4 推荐率 | `recommended=1` 的 runs | 全部 runs |
| B4 短名单率 | `shortlisted=1` 的 runs | 全部 runs |

分母各不相同是刻意设计：提及率分母是 runs，SoV 分母是全部品牌提及，
引用份额分母是全部引用，幽灵率分母是被引 runs，位置类分母是被提及
runs，PAWC 分母是被引且被提及 runs——demo 讲解时正好逐个点明。
幽灵引用行（D03/D08/D15）的 `cited_words` 不进 PAWC 分子、其行数不进
PAWC 分母。

## 6. 手算过程与期望值

### 6.1 中间量（逐行清点）

engine_alpha（D01–D12，n=12）：

- 被提及行：D01, D02, D04, D06, D07, D10, D11 → 7
- Σ all_brand_mentions = 3+3+2+4+3+2+5+3+2+3+3+3 = 36
- 被引行：D01, D02, D03, D06, D08, D10 → 6；其中幽灵 D03, D08 → 2
- Σ total_citations = 6+5+4+5+6+4+7+5+3+6+4+5 = 60
- position（被提及行）：1, 2, 3, 1, 4, 2, 3 → Σ=16；≤3 的有 6 行（仅 D07=4 除外）
- recommended=1：D01, D06, D11 → 3；shortlisted=1：D01, D02, D06 → 3

engine_beta（D13–D24，n=12）：

- 被提及行：D13, D16, D18, D20, D22 → 5
- Σ all_brand_mentions = 3+3+2+3+4+5+2+3+3+4+2+2 = 36
- 被引行：D13, D15, D16, D22 → 4；其中幽灵 D15 → 1
- Σ total_citations = 4+3+5+4+2+5+3+4+3+4+2+1 = 40
- position（被提及行）：2, 3, 5, 1, 4 → Σ=15；≤3 的有 3 行（D13, D16, D20）
- recommended=1：D16 → 1；shortlisted=1：D13, D16, D20 → 3

全部（n=24）= alpha + beta 逐项相加：被提及 7+5=12，
Σ all_brand_mentions 36+36=72，被引 6+4=10，幽灵 2+1=3，
Σ total_citations 60+40=100，Σ position 16+15=31，Top-3 6+3=9，
推荐 3+1=4，短名单 3+3=6。

### 6.2 PAWC 逐行（仅被引且被提及的 7 行，权重 (1/2)^(position-1)）

| 行 | 引擎 | position | cited_words | 权重 | 贡献 |
|---|---|---|---|---|---|
| D01 | alpha | 1 | 80 | 1 | 80 |
| D02 | alpha | 2 | 60 | 1/2 | 30 |
| D06 | alpha | 1 | 40 | 1 | 40 |
| D10 | alpha | 2 | 40 | 1/2 | 20 |
| D13 | beta | 2 | 20 | 1/2 | 10 |
| D16 | beta | 3 | 40 | 1/4 | 10 |
| D22 | beta | 4 | 80 | 1/8 | 10 |

alpha：80+30+40+20 = 170，170/4 = 42.5000；
beta：10+10+10 = 30，30/3 = 10.0000；
全部：200/7 = 28.571428… → 28.5714。
幽灵行 D03（30 词）、D08（25 词）、D15（30 词）全部排除——若误纳入，
分子与分母都会变，本数据集正是为卡住这个错误而设。

### 6.3 期望值表（四舍五入到 4 位，与代码输出口径一致）

| 指标 | 全部（n=24） | engine_alpha（n=12） | engine_beta（n=12） |
|---|---|---|---|
| B1 提及率 | 12/24 = 0.5000 | 7/12 = 0.5833 | 5/12 = 0.4167 |
| B1 声量份额 SoV | 12/72 = 0.1667 | 7/36 = 0.1944 | 5/36 = 0.1389 |
| B2 引用份额 | 10/100 = 0.1000 | 6/60 = 0.1000 | 4/40 = 0.1000 |
| B2 幽灵引用率 | 3/10 = 0.3000 | 2/6 = 0.3333 | 1/4 = 0.2500 |
| B4 PAWC | 200/7 = 28.5714 | 170/4 = 42.5000 | 30/3 = 10.0000 |
| B4 平均位置 | 31/12 = 2.5833 | 16/7 = 2.2857 | 15/5 = 3.0000 |
| B4 Top-3 率 | 9/12 = 0.7500 | 6/7 = 0.8571 | 3/5 = 0.6000 |
| B4 推荐率 | 4/24 = 0.1667 | 3/12 = 0.2500 | 1/12 = 0.0833 |
| B4 短名单率 | 6/24 = 0.2500 | 3/12 = 0.2500 | 3/12 = 0.2500 |

未舍入值备查：7/12=0.58333…，5/12=0.41666…，7/36=0.19444…，
5/36=0.13888…，12/72=0.16666…，2/6=0.33333…，200/7=28.571428…，
31/12=2.58333…，16/7=2.285714…，6/7=0.857142…，4/24=0.16666…，
1/12=0.08333…。写测试时用 `assertAlmostEqual(value, 期望, places=4)`
或与上表 4 位值比对，不要把未舍入长尾写死。

`ci95` 不在此断言：bootstrap 区间应由运行产生，测试里只断言 `value`
与 `n`，对 CI 断言结构（长度 2、lo ≤ hi、比率类落在 [0,1]）即可，避免
把随机过程的数值写死（固定种子下虽可复现，但换 `--boot` 即变）。

## 7. 边界样本（测试用）

**空样本**——只有表头：期望 `n_runs=0`，各指标 `value=null`、
`ci95=[null,null]`（代码"不编造数字"的口径）：

```csv
run_id,engine,prompt_id,brand_mentioned,brand_cited,position,recommended,shortlisted,cited_words,total_citations,all_brand_mentions
```

**单行幽灵引用**——期望提及率 0/1=0、SoV 0/2=0、引用份额 1/4=0.25、
幽灵率 1/1=1.0、推荐率 0、短名单率 0；PAWC、平均位置、Top-3 率分母
为 0，期望 `value=null`（n=0）：

```csv
run_id,engine,prompt_id,brand_mentioned,brand_cited,position,recommended,shortlisted,cited_words,total_citations,all_brand_mentions
X01,engine_alpha,Q01,0,1,,0,0,30,4,2
```

**应被语义校验拦截的脏行**（现行 loader 会放行，见 §2 警告；不要把它们
写成对现行 loader 的失败断言）：未提及却填 position、`brand_mentioned=2`、
`position > all_brand_mentions`、`brand_cited=0` 却 `cited_words>0`。
可作未来校验器的负样本清单，例如：

```csv
X02,engine_alpha,Q01,0,0,2,0,0,0,3,2
X03,engine_alpha,Q01,2,0,1,0,0,0,3,2
X04,engine_alpha,Q01,1,0,5,0,0,0,3,2
X05,engine_alpha,Q01,1,0,1,0,0,10,3,2
```

## 8. 脱敏与使用红线

- 本数据集不含任何真实品牌、真实域名、真实引擎测量、个人信息或客户
  数据；引擎名亦为虚构，避免读者误读为对真实引擎的测量。
- 对外展示时必须保留"虚构示例"标注；不得把 §6.3 数字写进任何报告、
  案例或营销材料冒充实测。
- 若替换为真实数据：引擎名换真实值、题集冻结并记版本、每题每天 ≥7 次、
  报告附披露块（题集版本、引擎/模型版本、采集面、采样次数、日期、
  分母定义），且逐引擎报告——口径见仓内 `STANDARD.md`。
