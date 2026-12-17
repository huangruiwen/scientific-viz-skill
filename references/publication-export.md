# 发表级导出规格 (Publication Export)

## 目标规格（脚本默认已满足）

| 项目 | 要求 | 脚本默认 |
|-|-|-|
| 位图分辨率 | ≥ 300 dpi | 300 dpi |
| 矢量格式 | PDF / SVG 至少其一 | PDF + SVG 均尝试 |
| 字体嵌入 | PDF 用 TrueType 嵌入 | `pdf.fonttype=42` |
| 最小字号 | ≥ 7 pt | 刻度 7pt，正文 8.5pt |
| 线宽下限 | ≥ 0.5 pt | 主线 1.1pt，轴线 0.8pt |
| 画布宽度 | 匹配期刊栏宽 | 单栏 3.5 in，双栏 7.16 in |
| 中文/符号 | 无乱码、可嵌入 | 优先 Noto Sans CJK SC 等 |
| 中文字体回退 | 缺失时如实说明 | 回退 DejaVu + uncertainty 记录 |

## 导出检查流程

1. `verify` 检查 `rgba` 分辨率、矢量文件存在、字号下限、字体族。
2. 若目标期刊给出具体模板（栏宽、字体、字号），在 `chart_plan.export` 中覆盖默认值后重画。
3. PDF 用 `pdffonts` 检查字体是否嵌入（可选工具）。
4. 位图用图像查看器按 100% 缩放确认文字清晰、无 tofu（豆腐块）乱码。
5. 任何导出失败写入 `run.log` 与 `result.uncertainty`，不静默吞掉。

## 尺寸换算

- 1 in = 2.54 cm；单栏常见 85–90 mm，双栏 170–180 mm。
- 300 dpi 下 3.5 in 宽 ≈ 1050 px，7.16 in ≈ 2148 px。
- `bbox_inches='tight'` 会裁掉空白，可能导致同系列多图尺寸不一致；需统一时用固定 figsize 并关闭 tight。
