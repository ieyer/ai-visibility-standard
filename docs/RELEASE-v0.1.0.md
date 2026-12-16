<!--
维护者说明（发布时删除本注释块，不要粘贴进 GitHub Release）：
- 状态：草稿，未打 tag、未发布。发布日把 <YYYY-MM-DD> 替换为实际日期。
- 版本三轴：标准方法论 Standard v2（文本 2.0.1，已冻结，见 STANDARD.md）/
  白皮书 v1.1（2026-11-25）/ 软件 SemVer v0.1.0（只有这一条进 git tag）。
  禁止给本仓打 v2.0.0 tag（与 Standard v2 撞车）。
- 与 30 号补丁原稿的一处适配：原稿写 "Standard v2 (draft)"，但 05 号补丁已把
  STANDARD.md 定为 2.0.1 已冻结，故本稿改为 frozen 口径；软件仍为 0.x，
  理由是参考实现覆盖未完整（见 Known limitations），不是标准未冻结。
- 发布门槛（全过才打 tag）：
  [ ] STANDARD.md 去内部化、外部数字补出处（05 号补丁，批次 A）
  [ ] Quick start 三条命令在干净环境跑通；metrics 实际覆盖的 B 层维度与
      README 表述一致（不暗示八维全实现）；README 全部链接可达
  [ ] CHANGELOG.md 定版 [0.1.0] - <YYYY-MM-DD>，compare 链接正确，
      与本 notes 无矛盾
  [ ] pyproject.toml version = 0.1.0（单一事实源；pyproject 落地前此项待办）
  [ ] 离线测试全绿：python -m unittest discover -s tests -v
  [ ] examples/ 行数与种子、B 层已实现维度清单与仓内实际一致
      （2026-12-16 核：synthetic_runs.csv 60 行数据 + 表头，种子 42）
- Tag：annotated tag v0.1.0，message：
  "v0.1.0 — AI Visibility Standard v2 (2.0.1) reference implementation"
  已推送 tag 永不移动/删除/复用；发错发下一个 patch 并标注 Superseded。
- 协同发布：negeny-ai-visibility v1.0.0 的 Release 说明在该仓维护，
  两仓同周发布、notes 互链。
-->

# v0.1.0 — AI Visibility Standard v2: first public release

Most "GEO tools" check whether your website is *ready* for AI. This standard
measures the *result*: how often AI engines actually mention, cite and
recommend your brand — per engine, per language, with confidence intervals.
Open methodology, open formulas, open code: audit it, reproduce it, refute it.

> 中文：AI 可见性标准 v2 参考实现首发——测 AI 回答中的结果，不测网站准备度。

## What's in this release

- **STANDARD.md** — the v2 standard (text version 2.0.1, frozen 2026-11-25):
  Layer A binary gates (pass/fail, unscored), Layer B eight outcome
  dimensions (each with bootstrap 95% CI), Layer C conditional dimensions
  (N/A, never scored 0), conformance levels L1–L3, sampling & disclosure
  discipline, glossary.
- **whitepaper/** — Whitepaper v1.1: Chinese full text + English executive summary.
- **audit_engine/** — Layer A gate checker. Pure standard library, zero dependencies.
  `python -m audit_engine your-domain.com`
- **metrics/** — Layer B outcome metrics from sampled AI answers (CSV in, JSON out;
  every metric carries `value`, `n`, `ci95`; empty samples return `null`).
  `python -m metrics examples/synthetic_runs.csv --by-engine`
- **examples/** — synthetic sample data (60 rows, fictional, fixed seed 42).
- **tests/** — offline unittest suite: `python -m unittest discover -s tests -v`
- **CITATION.cff** — machine-readable citation metadata; please cite the
  whitepaper and pin the software version you used.
- README in English and Chinese. Python 3.10+. MIT license.

## Versioning note — please read

This is **software v0.1.0 implementing Standard v2 (text 2.0.1, frozen)**.
The standard text is frozen; the reference implementation is 0.x because
code coverage of the standard is still growing. Any change that alters
computed numbers will be flagged as a Methodology change with an explicit
comparability statement in the changelog. Pin the tag if you cite numbers
from this implementation.

## Known limitations

- Example data is synthetic — this repo contains no real panel measurements.
- `audit_engine` is a readiness hygiene check (Layer A). It is not a proxy
  for visibility; that confusion is exactly what v2 was written to end.
- Not all Layer B dimensions are implemented in code yet; STANDARD.md is the
  normative text, code coverage grows in 0.x releases.
- The ghost-citation rate in `metrics/` is a run-level approximation of the
  standard's citation-count definition; reports must state which denominator
  they use (see the glossary in STANDARD.md).
- The standard guarantees method, not rankings.

## Feedback

Reproductions that disagree with our numbers are especially welcome — open an
issue with your disclosure block (prompt-set hash, engine/model versions,
sample counts, denominators). See CONTRIBUTING.md.

Full changelog: CHANGELOG.md
