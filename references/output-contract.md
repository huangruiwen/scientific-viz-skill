# 输出契约与校验 (Output Contract)

## result.json 结构（脚本 assemble/run 生成）

```json
{
  "case_id": "...",
  "status": "success | partial | failed",
  "generated_at": "...",
  "input_identity": {"case_id": "...", "source": {...}, "versions": {...}},
  "analysis_results": {
    "cleaning": {"raw_shape": {...}, "issues": [...], "rule_table": [...]},
    "chart": {"type": "...", "reasons": [...], "rejected": [...],
               "encoding": {...}, "annotation": {...}},
    "statistics": {...},
    "figure_elements": [...],
    "exports": {...}
  },
  "quality_and_reproducibility": {
    "raw_snapshot": {...}, "semantic_schema": [...],
    "rule_table_file": "chart_plan.json", "code_file": "sciviz.py",
    "log_file": "run.log", "validation": {...}, "reproduce": "..."
  },
  "anomalies_and_exceptions": [...],
  "sources": [...],
  "uncertainty": [...],
  "change_log": [...]
}
```

## 与 /input/case.json 的 output_contract 对齐

- 运行时先读 `case.json` 中的 `output_contract`（若有），列出必需字段名。
- 脚本产出上表结构；若契约字段命名不同，把对应值**映射**到契约字段，但保留全部证据块。
- 顶层必须含 `case_id` 与 `status`。

## 校验清单（提交前逐项确认）

- [ ] `result.json` 存在且可被 `json.load` 解析。
- [ ] `case_id` 与输入一致。
- [ ] `status` 诚实（有失败不写 success）。
- [ ] 每个 output_contract 必需字段都有值。
- [ ] `figure_elements` 与 `raw_snapshot` 能对账。
- [ ] `validation.all_pass` 为 true，或有明确未通过的说明。
- [ ] `anomalies_and_exceptions` 覆盖所有已知异常。
- [ ] 图文件（png/pdf/svg）实际存在。

## 复跑命令

```bash
python sciviz.py run --case /input/case.json --data <path> --intent "..." --out /app/output
```
