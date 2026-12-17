# 最小调用示例（示意，非任何正式案例结果）

> 本页数据为**合成示例**，仅用于演示接口与完整流程，不代表组织方任何正式案例的结论。

## 场景

一份合成数据：三种鸢尾花（species）各 10 株的花瓣长度（petal_length_cm）。任务问题："比较三个物种的花瓣长度分布"。

## 输入：example_case.json

```json
{
  "case_id": "demo-synthetic-iris",
  "intent": "比较三个物种的花瓣长度分布",
  "output_contract": ["case_id", "status", "analysis_results", "sources"]
}
```

示例数据 `example_data.csv`（节选，完整 30 行）：

```csv
species,petal_length_cm
setosa,1.4
setosa,1.5
versicolor,4.2
versicolor,4.5
virginica,5.8
virginica,6.1
```

## 调用（一条命令完成审计→决策→绘制→校验→汇总）

```bash
python sciviz.py run \
  --case examples/example_case.json \
  --data examples/example_data.csv \
  --intent "比较三个物种的花瓣长度分布" \
  --out /tmp/demo_out
```

## 示意输出（节选 result.json）

```json
{
  "case_id": "demo-synthetic-iris",
  "status": "success",
  "analysis_results": {
    "chart": {"type": "boxplot", "reasons": ["存在分类组别与连续指标..."]},
    "figure_elements": [
      {"group": "setosa", "n": 10, "median": 1.5, "color": "#000000"},
      {"group": "versicolor", "n": 10, "median": 4.4, "color": "#E69F00"},
      {"group": "virginica", "n": 10, "median": 6.0, "color": "#56B4E9"}
    ],
    "exports": {"png": "figure.png", "png_dpi": 300, "pdf": "figure.pdf", "svg": "figure.svg"}
  },
  "validation": {"passed": 8, "total": 8, "all_pass": true}
}
```

输出文件：`audit.json`、`chart_plan.json`、`figure.png/pdf/svg`、`figure_elements.json`、`validation.json`、`result.json`、`run.log`。

## 数据库案例（SQLite）

若数据在 SQLite 中，用 `--query` 把实际查询结果作为输入：

```bash
python sciviz.py run \
  --case /input/case.json \
  --data /input/data.db \
  --query "SELECT species, petal_length FROM iris WHERE petal_length IS NOT NULL" \
  --out /app/output
```
