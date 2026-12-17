# 科研数据可视化 Skill — 使用与方法说明

## 一句话

把一个真实科研数据案例，走完"审计口径 → 选图 → 编码 → 标注 → 发表级导出 → 一致性校验 → 结构化结果"的完整链条，任何人都能按记录重跑并逐元素核对。

## 文件结构

```
submission/
├── SKILL.md                       # Skill 本体（YAML frontmatter + 指令）
├── README.md                      # 本说明
├── SUBMISSION.md                  # 好任务 / 好作品 / 好效果
├── GITHUB_URL.txt                 # 公开作品链接（附加分）
├── scripts/
│   └── sciviz.py                  # 唯一运行时依赖：审计/决策/绘制/校验/汇总
├── references/
│   ├── chart-selection.md         # 图型选择决策表
│   ├── encoding-color.md          # 色盲友好 + 灰度可辨编码
│   ├── annotation-caption.md      # 标注与图注模板
│   ├── publication-export.md      # 发表级导出规格
│   └── output-contract.md         # 结果契约与校验清单
└── examples/
    ├── minimal-example.md         # 最小调用示例（示意）
    ├── example_case.json
    └── example_data.csv           # 合成示例数据
```

## 依赖与安装

- Python 3.8+，依赖 `numpy`、`pandas`、`matplotlib`（`scipy` 可选）。
- `pip install numpy pandas matplotlib`
- 无网络依赖；全部逻辑在 `scripts/sciviz.py`。

## 完整调用步骤

见 `SKILL.md` 第 0–6 步。最简：

```bash
python scripts/sciviz.py run --case CASE.json --data DATA.csv --intent "任务问题" --out /app/output
```

分步（需要人工微调图型决策时）：

```bash
python scripts/sciviz.py audit   --case CASE.json --data DATA.csv --out /app/output
python scripts/sciviz.py plan    --audit /app/output/audit.json --intent "..." --out /app/output
# 可选：编辑 /app/output/chart_plan.json
python scripts/sciviz.py draw    --case CASE.json --data DATA.csv --plan /app/output/chart_plan.json --out /app/output
python scripts/sciviz.py verify  --case CASE.json --data DATA.csv --out /app/output
python scripts/sciviz.py assemble --case CASE.json --out /app/output
```

SQLite 数据用 `--query "SELECT ..."` 把实际查询结果作为输入。

## 输入输出解释

- 输入：`case.json`（含 case_id、任务意图、可选 output_contract）、真实数据文件/内嵌表格/SQLite 查询、任务问题文本。
- 输出：`result.json`（主结果 + 证据 + 异常 + 不确定性 + 变更记录）、`audit.json`、`chart_plan.json`、`figure.png/pdf/svg`、`figure_elements.json`、`validation.json`、`run.log`。

## 关键方法

1. **读实际数据**：从路径/内嵌表/SQL 查询加载，先读数据字典再读数据，禁止按标签脑补。
2. **数据口径审计**：语义类型推断、缺失率、IQR 异常、重复行、常量列、小样本、原始快照+SHA256。
3. **可执行决策矩阵**：数据结构×意图→图型，强制写出理由与被排除项。
4. **冗余编码**：Okabe-Ito 色盲友好 + 形状/线型，灰度可辨，类别>8 排序/分面。
5. **标注与图注**：单位、图例含 n、误差线类型、色标范围、面板编号；显著性不编造。
6. **发表级导出**：300dpi + PDF/SVG + 字体嵌入 + 字号下限 + 栏宽匹配。
7. **一致性校验**：逐元素核对图与源数据（点数/n/分组/色标/误差线/无编造显著性）。

## 适用场景

- UCI Concrete 等回归/相关数据的散点拟合、相关热图。
- Iris/Wine 等分组比较数据的箱线图、分组散点。
- 含缺失列、字段类型混杂、中文列名、日期时间列、宽表/长表。
- 需要论文配图、报告图件、可复核出图的场景。

## 限制与不适用

- 不做实验设计、统计方法创新、论文写作、图像后期美化。
- 图表类型覆盖常见科研图（箱线、散点拟合、相关热图、直方/密度、折线、条形）；特殊领域图（如森林图、火山图、地理图）需扩展脚本。
- 统计检验显著性需外部提供；本 Skill 不自行编造。
- CJK 字体需系统安装才能正确渲染中文（推荐 Noto Sans CJK SC），缺失时会回退并在 uncertainty 说明。

## 失败处理与自查

- 见 `SKILL.md` 异常处理表与 `references/output-contract.md` 校验清单。
- 自检命令：`python scripts/sciviz.py verify --case CASE.json --data DATA.csv --out /app/output`，`validation.all_pass` 应为 true。
