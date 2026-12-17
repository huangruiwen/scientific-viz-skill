---
name: scientific-data-visualization
description: 把一份真实科研数据走完"从原始表到可投稿图件"的完整链条，并留下可复核证据。当用户需要科研数据清洗、统计、图表选择、视觉编码、标注图注、色盲/灰度可读性、发表级导出（300dpi/矢量）或对图表与源数据一致性做校验时使用。触发词：科研图表、论文配图、发表级导出、箱线图、散点拟合、相关热图、图注、色盲友好、300dpi、可复跑出图、数据口径核查。适用于宽表/长表、含缺失列、字段类型混杂、中文列名、日期时间列、SQLite 查询等多种数据形态。
---

# 科研数据可视化 Skill

## 用途与边界

把一份**真实**科研数据变成**能直接进入论文/正式报告**的图件，并让任何第三方按记录独立重跑、逐元素核对。

本 Skill **做**：数据口径审计 → 图型决策 → 视觉编码 → 标注图注 → 可读性控制 → 发表级导出 → 一致性校验 → 结构化结果。
本 Skill **不做**：实验设计、统计方法创新、论文写作、图像后期美化。不负责覆盖整个"科研数据分析"领域。

**判断是否做对的标准**：不看画了多少张图、代码多少行，而看 (1) 图上每个视觉元素是否与源数据一一对应；(2) 图能否不经二次修补直接投稿；(3) 从数据到成图的过程能否被他人按记录重跑。

## 五条硬规则（不可违反）

1. **读实际文件，不按标签脑补数据。** 输入是 `/input/case.json` 与 `task.md`，材料按题目提供。先读数据字典/字段语义/约束，再读真实数据。禁止根据字段名或领域标签补造数据。
2. **不静默修改/掩盖异常。** 缺失、异常、重复、查询失败、样本量不足、无法解释的结果必须显式记录到 `result.json` 的 `anomalies_and_exceptions`。
3. **图型必须匹配数据结构与分析目的**，并写明为什么排除其他图型。禁止把无序分类比较画成饼图、时间序列画成并列柱、只画均值掩盖分布。
4. **误差线与显著性不得编造。** 误差线必须写明是 SD / SE / 95%CI；题目未给检验就省略显著性标记，绝不编造 p 值。
5. **发表级导出 + 可复核。** 位图 ≥300 dpi 且同时导出矢量（PDF/SVG）；字号 ≥7pt；交付原始数据快照、规则表、代码、版本、日志、校验报告。

## 工作流程

平台在容器内运行。工作目录 `/app/work`，最终产物写 `/app/output`。

### 第 0 步：读题与材料
- 读 `/input/case.json` 和 `task.md`，提取 `case_id`、`output_contract` 字段清单、任务意图。
- 确认实际数据位置：case 中的路径、内嵌表格、或 SQLite 数据库；有 `resources.yaml` 先读预装工具。
- 若材料缺失/无法判断/运行失败，分别如实说明，不猜测。

### 第 1 步：数据审计（先口径，后作图）
```bash
python /skills/weekly-skill/scripts/sciviz.py audit \
  --case /input/case.json --data <真实数据路径> [--query "<SQL>"] --out /app/output
```
产出 `audit.json`：形状、逐列语义类型（numeric/categorical/datetime/text）、缺失率、唯一值、分位数、1.5×IQR 异常值、重复行、常量列、小样本，以及**原始数据快照（前若干行 + 列顺序 + SHA256）**。
> 必须用 `--query` 把 SQL 查询结果作为数据，而不是假想表结构。查询失败要记录失败原因，不得伪造查询结果。

### 第 2 步：图型决策（executable decision matrix）
```bash
python /skills/weekly-skill/scripts/sciviz.py plan \
  --audit /app/output/audit.json --intent "<任务要表达的问题>" --out /app/output
```
产出 `chart_plan.json`：`chart_type`、推荐理由、被排除图型及原因、编码映射、标注规格、导出规格。规则详见 `references/chart-selection.md`。可按任务意图手工微调 plan（用文本编辑器改 JSON），改后记录到 `change_log`。

### 第 3 步：发表级绘制
```bash
python /skills/weekly-skill/scripts/sciviz.py draw \
  --case /input/case.json --data <真实数据路径> --plan /app/output/chart_plan.json --out /app/output
```
产出 `figure.png`（300dpi）、`figure.pdf`、`figure.svg`、`figure_elements.json`（每个系列/组/点对应的源值、n、中位数、四分位、颜色）。绘制自动采用 Okabe-Ito 色盲友好配色 + 形状/线型冗余编码，单栏宽 3.5in，字号 ≥7pt，图框/网格规范。配色与编码详见 `references/encoding-color.md`。

### 第 4 步：一致性校验（新增能力）
```bash
python /skills/weekly-skill/scripts/sciviz.py verify \
  --case /input/case.json --data <真实数据路径> --out /app/output
```
产出 `validation.json`：逐项检查图元素与源数据一致（点数/n 标签/分组/色标范围/误差线定义/无编造显著性/300dpi/矢量/字号）。任一项不通过要修正后重画，不得忽略。

### 第 5 步：汇总结果
```bash
python /skills/weekly-skill/scripts/sciviz.py assemble \
  --case /input/case.json --out /app/output
```
产出 `result.json`，字段见下。也可一步完成全部：
```bash
python /skills/weekly-skill/scripts/sciviz.py run \
  --case /input/case.json --data <真实数据路径> --intent "<任务问题>" --out /app/output
```

### 第 6 步：图注（Caption）
按 `references/annotation-caption.md` 写 `caption.md`，保证图注脱离正文可读：坐标轴标目+单位、图例与系列对应、误差线定义、每组 n、统计方法、色标范围与单位、面板编号。写完自查：把图注单独给一个没看过正文的人，他能否读懂？

## result.json 字段契约

脚本生成的 `result.json` 已覆盖以下块；若 `/input/case.json` 的 `output_contract` 另有指定字段名，把对应值映射到该字段名，但**不得删减证据**。

| 顶层块 | 内容 |
|-|-|
| `case_id` | 输入标识，来自 case |
| `status` | `success` / `partial` / `failed`，诚实标注 |
| `input_identity` | case_id、来源、软件版本、契约字段 |
| `analysis_results` | 清洗（口径+规则表）、图型（理由+排除项+编码+标注）、统计量、图元素、导出规格 |
| `quality_and_reproducibility` | 原始快照、语义 schema、规则表、代码、日志、校验报告、重跑命令 |
| `anomalies_and_exceptions` | 每类异常的类型、细节、是否已处理 |
| `sources` | 数据路径 + SHA256、case 标识 |
| `uncertainty` | 单位缺失、字体缺失、小样本等不确定性 |
| `change_log` | 每步动作与时间 |

## 异常处理（务必执行）

| 情况 | 处置 |
|-|-|
| 缺数据文件 / 查询失败 | 记录到 anomalies，`status=partial/failed`，不伪造结果 |
| 缺失值 | 成对剔除并在各面板报告 n，不静默填充 |
| 异常值 | 保留并标注，不静默删除 |
| 样本量不足(<10) | 仅描述统计，不出推断性 CI，写入 uncertainty |
| 类别>8 | 频次排序 + 分面/截断，不硬塞重叠标签 |
| 中文字体缺失 | 保留源标签并在 uncertainty 说明；建议安装 Noto Sans CJK SC |
| PDF/SVG 导出失败 | 记录到 run.log，至少保证 300dpi PNG |
| 权限不足 | 如实报告，说明未能写入的路径 |

## 环境依赖

- Python 3.8+；`numpy`、`pandas`、`matplotlib`（`scipy` 可选）。
- 安装：`pip install numpy pandas matplotlib`
- 全部绘图/校验逻辑在 `scripts/sciviz.py`，无外部网络依赖。
- 资源清单与大小上限：≤50 个 UTF-8 文本文件，单文件 ≤500KB，总计 ≤2MB，无符号链接。

## 最小调用示例（示意，非任何正式案例结果）

见 `examples/minimal-example.md`。示例数据为合成数据，仅用于演示接口，不代表正式案例结论。
