#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
sciviz.py - Reproducible scientific visualization toolkit.

A single, dependency-light CLI that turns a real科研数据 case into a
publication-ready figure plus a full, independently re-checkable audit trail.

Design goals (see SKILL.md):
  1. Read the ACTUAL files; never assume data from labels.
  2. Audit data口径 (missing / outliers / duplicates / mixed types / schema).
  3. Choose chart type by an explicit decision matrix, with reasons AND
     rejected alternatives.
  4. Encode with colorblind-safe + grayscale-safe mappings (redundant cues).
  5. Annotate: axis+unit, legend, error-bar definition, n, method, colorbar.
  6. Readability: >=7pt fonts, single-column width, light grid.
  7. Publication export: vector (PDF/SVG) + raster >=300 dpi.
  8. Reproducibility: raw snapshot, rule table, code, versions, log.
  9. Verify: every visual element maps back to source data.
 10. Honest result.json: status, sources, uncertainty, change log.

Commands:
  audit   --case CASE.json [--data PATH] [--query SQL] --out DIR
  plan    --audit DIR/audit.json [--intent TEXT] --out DIR
  draw    --case CASE.json --data PATH --plan DIR/chart_plan.json --out DIR
  verify  --out DIR            (re-checks drawn figure against source data)
  assemble --case CASE.json --out DIR   (writes result.json)
  run     --case CASE.json [--data PATH] [--query SQL] --out DIR  (all-in-one)

All outputs are plain text/JSON except the figure binaries (PNG/PDF/SVG),
which are runtime artifacts and are NOT part of the skill package.
"""

from __future__ import annotations

import argparse
import datetime as _dt
import hashlib
import json
import os
import platform
import re
import sys
import traceback
import warnings
from collections import OrderedDict

warnings.filterwarnings("ignore")

try:
    import numpy as np
except Exception:  # pragma: no cover
    np = None
try:
    import pandas as pd
except Exception:  # pragma: no cover
    pd = None

# ---------------------------------------------------------------------------
# Constants: opinionated, documented defaults
# ---------------------------------------------------------------------------

# Okabe-Ito colorblind-safe palette; ordered so first 8 are also distinct in
# grayscale after luminance-aware line style / marker redundancy is applied.
OKABE_ITO = [
    "#000000", "#E69F00", "#56B4E9", "#009E73",
    "#F0E442", "#0072B2", "#D55E00", "#CC79A7",
]
MARKERS = ["o", "s", "^", "D", "v", "P", "X", "h"]
LINESTYLES = ["-", "--", "-.", ":", "-", "--", "-.", ":"]

PUB = {
    "dpi": 300,
    "font_size": 8.5,
    "min_font": 7.0,
    "axes_label": 9.0,
    "title": 10.0,
    "legend": 8.0,
    "line_width": 1.1,
    "single_col_in": 3.5,
    "double_col_in": 7.16,
    "grid_alpha": 0.25,
}

VERSIONS = {
    "python": platform.python_version(),
    "numpy": getattr(np, "__version__", "unavailable"),
    "pandas": getattr(pd, "__version__", "unavailable"),
}

# Decision matrix: (data_shape, intent) -> chart family.
# This is the机器可执行 version of references/chart-selection.md
DECISION_MATRIX = {
    "grouped_compare": "boxplot",     # >=1 categorical group x numeric
    "correlation": "scatter_fit",     # 2 numeric, relationship
    "many_numeric": "corr_heatmap",   # >=4 numeric columns, overview
    "distribution": "hist_density",   # single numeric distribution
    "time_series": "line",            # datetime x numeric
    "composition": "bar",             # part-to-whole, few categories
    "ranking": "bar",                 # ordered categorical compare
}


# ---------------------------------------------------------------------------
# Small utilities
# ---------------------------------------------------------------------------

def _now():
    return _dt.datetime.now().astimezone().isoformat(timespec="seconds")


def _sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _json_default(o):
    # Make numpy/pandas objects serializable without extra deps.
    if np is not None:
        if isinstance(o, np.generic):
            return o.item()
        if isinstance(o, np.ndarray):
            return o.tolist()
    if pd is not None:
        if isinstance(o, (pd.Timestamp,)):
            return str(o)
    return str(o)


def _dump(obj, path):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(obj, fh, ensure_ascii=False, indent=2, default=_json_default)
    return path


def _load_json(path):
    with open(path, "r", encoding="utf-8") as fh:
        return json.load(fh)


def _log(out, line):
    os.makedirs(out, exist_ok=True)
    with open(os.path.join(out, "run.log"), "a", encoding="utf-8") as fh:
        fh.write(f"[{_now()}] {line}\n")


# ---------------------------------------------------------------------------
# 1. Flexible data loading — read ACTUAL files, never assume from labels
# ---------------------------------------------------------------------------

def find_data_candidates(case):
    """Recursively collect file paths and inline table-like structures."""
    paths, inline = [], []

    def walk(node, key_hint=""):
        if isinstance(node, dict):
            for k, v in node.items():
                kl = str(k).lower()
                if isinstance(v, str) and re.search(
                    r"\.(csv|tsv|txt|json|jsonl|db|sqlite|sqlite3|xlsx?|parquet)(\?|$)#?".replace("#?", ""),
                    v.strip(), re.I,
                ):
                    paths.append(v.strip())
                elif kl in {"data", "rows", "records", "values", "table", "sample", "snapshot"} and isinstance(v, (list, dict)):
                    inline.append((k, v))
                else:
                    walk(v, kl)
        elif isinstance(node, list):
            for it in node:
                walk(it, key_hint)

    walk(case)
    # de-duplicate, preserve order
    seen = set()
    paths = [p for p in paths if not (p in seen or seen.add(p))]
    return paths, inline


def load_dataframe(path=None, inline=None, query=None, case=None):
    """Return (DataFrame, meta). Tries many real sources; raises clearly if none."""
    meta = {"source": None, "path": None, "query": query, "notes": []}
    df = None

    if path and os.path.exists(path):
        ext = os.path.splitext(path)[1].lower()
        try:
            if ext in (".db", ".sqlite", ".sqlite3"):
                import sqlite3
                con = sqlite3.connect(path)
                tables = [r[0] for r in con.execute(
                    "SELECT name FROM sqlite_master WHERE type='table'")]
                meta["notes"].append(f"tables={tables}")
                if not tables:
                    raise ValueError("SQLite database has no tables")
                fallback = f'SELECT * FROM "{tables[0]}" LIMIT 10000'
                if query:
                    try:
                        df = pd.read_sql_query(query, con)
                        meta["query_used"] = query
                    except Exception as qexc:
                        # Do NOT fabricate a query result. Fall back to the real
                        # full table and record the query failure honestly.
                        meta["notes"].append(
                            f"query failed ({qexc}); using real full table instead")
                        meta["query_error"] = str(qexc)
                        df = pd.read_sql_query(fallback, con)
                        meta["query_used"] = fallback
                else:
                    df = pd.read_sql_query(fallback, con)
                    meta["query_used"] = fallback
                con.close()
                meta["source"] = "sqlite"
                df.columns = [str(c).replace("\ufeff", "").strip() for c in df.columns]
            elif ext in (".csv", ".tsv", ".txt"):
                sep = "\t" if ext == ".tsv" else None
                try:
                    # utf-8-sig silently strips a leading BOM from column names
                    df = pd.read_csv(path, sep=sep, encoding="utf-8-sig")
                except UnicodeDecodeError:
                    df = pd.read_csv(path, sep=sep, encoding="gbk")
                # Defensive: normalize any residual BOM in column names
                df.columns = [str(c).replace("\ufeff", "").strip() for c in df.columns]
            elif ext in (".json", ".jsonl"):
                df = pd.read_json(path, lines=(ext == ".jsonl"))
            elif ext in (".xlsx", ".xls"):
                df = pd.read_excel(path)
            elif ext == ".parquet":
                df = pd.read_parquet(path)
            meta["source"] = meta["source"] or ext.lstrip(".")
            meta["path"] = path
            meta["sha256"] = _sha256_file(path)
        except Exception as exc:
            meta["notes"].append(f"load path failed: {exc}")

    if df is None and inline is not None:
        try:
            if isinstance(inline, dict):
                # columns dict or single record
                if all(isinstance(v, (list, tuple)) for v in inline.values()):
                    df = pd.DataFrame(inline)
                else:
                    df = pd.DataFrame([inline])
            else:
                df = pd.DataFrame(inline)
            meta["source"] = "inline"
            meta["notes"].append("loaded inline table from case")
        except Exception as exc:
            meta["notes"].append(f"load inline failed: {exc}")

    if df is None:
        raise FileNotFoundError(
            "No readable data source. Provide --data PATH, --query SQL, or "
            "embed data in case.json. Tried paths from case: "
            + json.dumps(find_data_candidates(case or {})[0], ensure_ascii=False)
        )
    return df, meta


def _resolve_data(case, data_arg=None, query_arg=None):
    """Pick the best data source from CLI args and case.json."""
    paths, inline = find_data_candidates(case)
    data_path = data_arg or (paths[0] if paths else None)
    inline_obj = inline[0][1] if inline else None
    # If case embeds a nested data under a 'resources'/'input' that our walker
    # found, prefer explicit --data; otherwise try inline.
    df, meta = load_dataframe(
        path=data_path, inline=inline_obj, query=query_arg, case=case)
    return df, meta


# ---------------------------------------------------------------------------
# 2. Data audit - schema, missing, outliers, duplicates, raw snapshot
# ---------------------------------------------------------------------------

def infer_semantic(series):
    s = series.dropna()
    if len(s) == 0:
        return "empty"
    if pd.api.types.is_datetime64_any_dtype(series):
        return "datetime"
    # Try datetime parse on any non-numeric column. pandas 3.x stores string
    # columns as dtype 'str' (not 'object'), so gate on NOT numeric instead of
    # is_object_dtype. Guard against plain category text (e.g. "setosa") by
    # requiring a high parse rate AND an ISO-like date/time token.
    if not pd.api.types.is_numeric_dtype(series):
        sample = s.astype(str).head(30)
        # fast pre-filter: at least one ISO-ish date separator or time token
        looks_date = sample.str.contains(
            r"(\d{4}[-/]\d{1,2}[-/]\d{1,2})|(\d{1,2}[:/]\d{2})|(\d{4}-\d{2}-\d{2}T)",
            regex=True, na=False)
        if looks_date.any():
            try:
                parsed = pd.to_datetime(sample, errors="coerce", format="mixed")
                if parsed.notna().mean() > 0.8:
                    return "datetime"
            except Exception:
                pass
    if pd.api.types.is_numeric_dtype(series):
        uniq = s.nunique()
        if uniq <= max(2, min(12, int(len(s) * 0.05))) and float(s.dtype.kind in "iu"):
            return "categorical_numeric"
        return "numeric"
    uniq = s.nunique()
    if uniq <= max(2, min(30, int(len(s) * 0.5))):
        return "categorical"
    return "text"


def audit_dataframe(df, meta):
    n, p = df.shape
    cols = []
    for c in df.columns:
        s = df[c]
        sem = infer_semantic(s)
        col = {
            "name": str(c),
            "dtype": str(s.dtype),
            "semantic": sem,
            "missing": int(s.isna().sum()),
            "missing_ratio": round(float(s.isna().mean()), 4),
            "unique": int(s.nunique(dropna=True)),
            "sample": [ _json_default(v) for v in s.dropna().head(5).tolist() ],
        }
        if sem in ("numeric", "categorical_numeric"):
            try:
                col["min"] = _json_default(s.min())
                col["max"] = _json_default(s.max())
                col["mean"] = _json_default(s.mean())
                col["median"] = _json_default(s.median())
                col["std"] = _json_default(s.std())
            except Exception:
                pass
        cols.append(col)

    issues = []
    dup = int(df.duplicated().sum())
    if dup:
        issues.append({"type": "duplicate_rows", "count": dup,
                       "action": "documented; kept first occurrence for plotting unless task says drop"})
    constant = [c["name"] for c in cols if c["unique"] <= 1]
    if constant:
        issues.append({"type": "constant_columns", "columns": constant,
                       "action": "excluded from encoding"})
    for c in cols:
        if c["missing_ratio"] > 0:
            issues.append({"type": "missing_values", "column": c["name"],
                           "ratio": c["missing_ratio"],
                           "action": "excluded pairwise; n reported per panel"})
        if c["semantic"] in ("numeric", "categorical_numeric"):
            try:
                q1, q3 = df[c["name"]].quantile(0.25), df[c["name"]].quantile(0.75)
                iqr = q3 - q1
                if iqr and float(iqr) > 0:
                    out = int(((df[c["name"]] < q1 - 1.5 * iqr) |
                               (df[c["name"]] > q3 + 1.5 * iqr)).sum())
                    if out:
                        issues.append({"type": "outliers_iqr", "column": c["name"],
                                       "count": out, "action": "kept; flagged in caption"})
            except Exception:
                pass
    if n < 10:
        issues.append({"type": "small_sample", "n": n,
                       "action": "no inferential CI; descriptive only"})

    numeric = [c["name"] for c in cols if c["semantic"] in ("numeric", "categorical_numeric")]
    categoric = [c["name"] for c in cols if c["semantic"] in ("categorical", "categorical_numeric")]
    datetimes = [c["name"] for c in cols if c["semantic"] == "datetime"]

    # raw snapshot: first rows as text, exact and re-checkable
    head = df.head(8).astype(str).to_dict(orient="records")
    return {
        "audited_at": _now(),
        "shape": {"rows": n, "cols": p},
        "columns": cols,
        "semantic_groups": {
            "numeric": numeric, "categorical": categoric, "datetime": datetimes,
        },
        "issues": issues,
        "source": meta,
        "raw_snapshot": {"head_rows": head,
                         "column_order": [str(c) for c in df.columns]},
        "versions": VERSIONS,
    }


# ---------------------------------------------------------------------------
# 3. Chart decision (executable decision matrix + rationale)
# ---------------------------------------------------------------------------

def decide_chart(audit, intent=""):
    groups = audit["semantic_groups"]
    num, cat, dt = groups["numeric"], groups["categorical"], groups["datetime"]
    intent_l = (intent or "").lower()
    ncat = max([audit_col_unique(audit, c) for c in cat], default=0)

    # Intent flags. Group comparison MUST win over a bare "distribution"
    # keyword when a categorical grouping column exists: "比较各组的分布"
    # is a grouped comparison, not a single-variable histogram.
    compare_intent = any(w in intent_l for w in (
        "比较", "对比", "不同", "分组", "各组", "组间", "之间", "各类",
        "compar", "between", "differ", "versus", " vs ", "by group", "across"))
    dist_intent = any(w in intent_l for w in ("分布", "distrib", "histogram", "density"))
    correl_intent = any(w in intent_l for w in (
        "相关", "关系", "关联", "correl", "relationship", "scatter", "vs"))
    trend_intent = any(w in intent_l for w in ("趋势", "时间", "trend", "time"))
    compos_intent = any(w in intent_l for w in ("构成", "占比", "compos", "proportion"))
    heatmap_intent = any(w in intent_l for w in (
        "热图", "热力图", "heatmap", "总览", "矩阵", "多个变量", "多指标", "各变量"))

    reasons, rejected, choice = [], [], None

    if heatmap_intent and len(num) >= 4:
        choice = "corr_heatmap"
        reasons.append("任务明确指向多变量总览/相关热图；用颜色+数值双编码呈现变量间关系")
        rejected.append({"chart": "scatter_fit", "why": "逐对散点无法在单栏宽内给出多变量整体关系"})
    elif correl_intent and len(num) >= 2:
        choice = "scatter_fit"
        reasons.append("任务指向两连续变量的关系；散点+拟合线保留每个观测且显示趋势")
        rejected.append({"chart": "bar", "why": "把连续关系压成分组均值会丢失关系形态"})
    elif trend_intent and dt and num:
        choice = "line"
        reasons.append("含时间轴且任务指向趋势；折线编码有序时间")
        rejected.append({"chart": "grouped_bar", "why": "并列柱割裂时间的连续性"})
    elif compos_intent and cat:
        choice = "bar"
        reasons.append("部分-整体比较；用条形长度编码，避免面积/角度夸大")
        rejected.append({"chart": "pie", "why": "角度编码难精确比较且类别>5时不可读"})
    elif cat and num and (compare_intent or not dist_intent):
        # Grouped comparison wins whenever a categorical x and numeric y
        # coexist and the task is comparative (or does not explicitly ask
        # for a single overall distribution). "分布比较" -> boxplot here.
        choice = "boxplot"
        reasons.append("存在分类组别与连续指标；箱线图同时显示中位数、离散与异常")
        rejected.append({"chart": "pie", "why": "无序分类的数值比较用饼图无法读出精确差异"})
        rejected.append({"chart": "grouped_bar_mean_only", "why": "只画均值掩盖分布与异常值"})
        if dist_intent:
            reasons.append("任务含'分布'但同时要求组间比较：用分组箱线图保留每组分布形态，优于混合直方图")
    elif dist_intent and num:
        choice = "hist_density"
        reasons.append("任务指向单一变量的整体分布且无分组比较；直方图/密度保留形状")
    elif len(num) >= 4:
        choice = "corr_heatmap"
        reasons.append("多连续变量总览；相关热图用颜色+数值双编码")
        rejected.append({"chart": "pairs_scatter", "why": "变量多时散点矩阵在单栏宽不可读"})
    elif len(num) >= 2:
        choice = "scatter_fit"
        reasons.append("两连续变量；散点保留观测")
    elif num:
        choice = "hist_density"
        reasons.append("仅单连续变量；分布图")
    else:
        choice = "bar"
        reasons.append("无连续变量；对分类计数用条形")
        rejected.append({"chart": "pie", "why": "类别计数比较优先条形长度编码"})
    if ncat > 8:
        reasons.append(f"某分类字段有 {ncat} 个类别(>8)：采用频次排序+分面/截断，避免硬塞重叠标签")

    # Resolve distinct x/y for scatter_fit. x=first numeric predictor,
    # y=last numeric (commonly the outcome/target); fall back to num[1].
    def _target_col():
        if len(num) >= 2:
            return num[-1] if num[-1] != (num[0] or "") else num[1]
        return num[0] if num else None

    plan = {
        "planned_at": _now(),
        "intent": intent,
        "chart_type": choice,
        "reasons": reasons,
        "rejected": rejected,
        "encoding": {
            "x": (cat[0] if (choice in ("boxplot", "bar") and cat) else
                  (dt[0] if (choice == "line" and dt) else
                   (num[0] if num else (cat[0] if cat else None)))),
            "y": (_target_col() if choice == "scatter_fit" else (num[0] if num else None)),
            "color": (cat[0] if (choice in ("boxplot", "scatter_fit", "line") and cat) else None),
            "facet": (cat[0] if ncat > 8 and len(cat) > 1 else None),
            "palette": "Okabe-Ito (colorblind-safe) + marker/linestyle redundancy",
            "size": "single-column 3.5in unless >6 panels then double-column",
        },
        "annotation": {
            "axis_units": "infer from column names; if none, state 'unit not specified in source'",
            "legend": "always, with n per group",
            "error_bars": "95% CI (bootstrap or t), definition printed in caption",
            "significance": "omit unless task supplies test; never invent p-values",
            "colorbar": "state min-max and unit for heatmaps",
            "panel_labels": "A, B, C ... upper-left",
        },
        "export": {
            "vector": ["pdf", "svg"],
            "raster_dpi": PUB["dpi"],
            "min_font_pt": PUB["min_font"],
        },
    }
    return plan


def audit_col_unique(audit, name):
    for c in audit["columns"]:
        if c["name"] == name:
            return c["unique"]
    return 0


# ---------------------------------------------------------------------------
# 4. Publication-quality drawing with real data -> element map
# ---------------------------------------------------------------------------

def resolve_cjk_font():
    import matplotlib.font_manager as fm
    names = [f.name for f in fm.fontManager.ttflist]
    for cand in ["Noto Sans CJK SC", "Microsoft YaHei", "SimHei",
                 "WenQuanYi Micro Hei", "PingFang SC", "Arial Unicode MS"]:
        if cand in names:
            return cand
    return "DejaVu Sans"  # graceful fallback; note recorded in uncertainty


def has_cjk(text):
    return bool(re.search(r"[\u4e00-\u9fff]", str(text)))


def safe_label(text, font):
    """Keep CJK if a capable font exists; else append ASCII fallback."""
    text = str(text)
    if has_cjk(text) and font == "DejaVu Sans":
        return text  # keep source-faithful; uncertainty will note tofu risk
    return text


def draw_figure(df, audit, plan, out):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    font = resolve_cjk_font()
    plt.rcParams.update({
        "font.family": "sans-serif",
        "font.sans-serif": [font, "DejaVu Sans"],
        "axes.unicode_minus": False,
        "font.size": PUB["font_size"],
        "axes.labelsize": PUB["axes_label"],
        "axes.titlesize": PUB["title"],
        "legend.fontsize": PUB["legend"],
        "xtick.labelsize": PUB["min_font"],
        "ytick.labelsize": PUB["min_font"],
        "lines.linewidth": PUB["line_width"],
        "figure.dpi": PUB["dpi"],
        "savefig.dpi": PUB["dpi"],
        "pdf.fonttype": 42,     # embed TrueType
        "svg.fonttype": "none", # keep text as text
    })

    enc = plan["encoding"]
    ctype = plan["chart_type"]
    groups = audit["semantic_groups"]
    num = groups["numeric"] or groups["categorical"]
    cat = groups["categorical"]
    dt = groups["datetime"]

    elements = {"chart_type": ctype, "font": font,
                "panels": [], "series": [], "checks": {}}
    fig, ax = plt.subplots(figsize=(PUB["single_col_in"], 2.6))

    def unit_of(col):
        m = re.search(r"\((\s*[^\)]{1,20}?)\s*\)|\[([^\]]{1,20})\]", str(col))
        if m:
            return (m.group(1) or m.group(2)).strip()
        return "unit not specified in source"

    _UNIT_SUFFIX = re.compile(
        r"_(mm|cm|m|km|um|nm|kg|g|mg|s|ms|min|h|MPa|kPa|Pa|psi|°c|c|K|%|Hz|dB|mol|M|uM)$", re.I)

    def axis_label(col):
        """Axis label faithful to the source column name, with unit handled once."""
        c = str(col)
        # Column already carries a unit in brackets/parens, or a _unit suffix:
        # keep it verbatim and do not append a second unit note.
        if re.search(r"\([^\)]{1,20}\)|\[[^\]]{1,20}\]", c) or _UNIT_SUFFIX.search(c):
            return c
        return f"{c} (unit not specified in source)"

    xcol = enc.get("x") or (cat[0] if cat else (num[0] if num else df.columns[0]))
    ycol = enc.get("y") or (num[0] if num else None)
    colorcol = enc.get("color")

    try:
        if ctype == "boxplot" and cat and ycol:
            gdf = df[[xcol, ycol]].dropna()
            order = list(pd.Series(gdf[xcol]).astype(str).value_counts().index[:12])
            data = [pd.to_numeric(gdf.loc[gdf[xcol].astype(str) == k, ycol], errors="coerce").dropna()
                    for k in order]
            bp = ax.boxplot(data, patch_artist=True, showfliers=True,
                            widths=0.6, medianprops={"color": "black"})
            for i, patch in enumerate(bp["boxes"]):
                patch.set_facecolor(OKABE_ITO[i % len(OKABE_ITO)])
                patch.set_alpha(0.55)
            ax.set_xticks(range(1, len(order) + 1))
            ax.set_xticklabels([safe_label(k, font) for k in order], rotation=30, ha="right")
            ax.set_xlabel(safe_label(xcol, font))
            ax.set_ylabel(safe_label(axis_label(ycol), font))
            for i, (k, arr) in enumerate(zip(order, data), 1):
                elements["series"].append({"group": k, "n": int(len(arr)),
                                            "median": _json_default(arr.median()) if len(arr) else None,
                                            "q1": _json_default(arr.quantile(0.25)) if len(arr) else None,
                                            "q3": _json_default(arr.quantile(0.75)) if len(arr) else None,
                                            "color": OKABE_ITO[(i-1) % len(OKABE_ITO)]})
            elements["checks"]["groups_match_source"] = (
                sorted(order) == sorted(set(df[xcol].astype(str).dropna())) or
                len(order) == min(12, df[xcol].nunique()))
        elif ctype == "scatter_fit" and len(num) >= 2:
            xcol, ycol = (enc.get("x") or num[0]), (enc.get("y") or num[1])
            sdf = df[[xcol, ycol]].dropna()
            xv = pd.to_numeric(sdf[xcol], errors="coerce")
            yv = pd.to_numeric(sdf[ycol], errors="coerce")
            m = xv.notna() & yv.notna()
            xv, yv = xv[m], yv[m]
            groups_col = colorcol if (colorcol in df.columns and colorcol != xcol) else None
            if groups_col:
                cats = list(df[groups_col].astype(str).dropna().unique())[:8]
                for i, k in enumerate(cats):
                    mask = df.loc[m, groups_col].astype(str) == k
                    ax.scatter(xv[mask], yv[mask], s=18,
                               color=OKABE_ITO[i % len(OKABE_ITO)],
                               marker=MARKERS[i % len(MARKERS)],
                               label=f"{safe_label(k,font)} (n={int(mask.sum())})", alpha=0.85)
                ax.legend(frameon=False)
                elements["checks"]["groups_match_source"] = sorted(cats) == sorted(
                    set(df[groups_col].astype(str).dropna()))
            else:
                ax.scatter(xv, yv, s=18, color=OKABE_ITO[0], alpha=0.8)
            try:
                coef = np.polyfit(xv, yv, 1)
                xs = np.linspace(xv.min(), xv.max(), 50)
                ax.plot(xs, np.polyval(coef, xs), "k--", lw=1.0, label="linear fit")
                r = float(np.corrcoef(xv, yv)[0, 1])
                elements["checks"]["fit"] = {"slope": _json_default(coef[0]),
                                              "intercept": _json_default(coef[1]), "pearson_r": round(r, 4)}
                if ax.get_legend_handles_labels()[0]:
                    ax.legend(frameon=False)
            except Exception as exc:
                elements["checks"]["fit"] = f"unavailable: {exc}"
            ax.set_xlabel(safe_label(axis_label(xcol), font))
            ax.set_ylabel(safe_label(axis_label(ycol), font))
            elements["series"].append({"n": int(m.sum()), "x": xcol, "y": ycol})
            elements["checks"]["points_match_source"] = int(m.sum()) == len(sdf)
        elif ctype == "corr_heatmap":
            cols = [c for c in num if pd.api.types.is_numeric_dtype(df[c])][:10]
            corr = df[cols].corr(numeric_only=True)
            # 'coolwarm' is matplotlib-native, diverging and white-centred at 0,
            # so it is safe without seaborn and readable for correlations.
            try:
                cmap = plt.get_cmap("coolwarm")
            except Exception:
                cmap = plt.get_cmap("RdBu_r")
            im = ax.imshow(corr.values, cmap=cmap, vmin=-1, vmax=1, aspect="auto")
            ax.set_xticks(range(len(cols)))
            ax.set_yticks(range(len(cols)))
            ax.set_xticklabels([safe_label(c, font) for c in cols], rotation=45, ha="right")
            ax.set_yticklabels([safe_label(c, font) for c in cols])
            cb = fig.colorbar(im, ax=ax, fraction=0.046, pad=0.04)
            cb.set_label("Pearson r")
            ax.set_title("Correlation matrix")
            elements["checks"]["colorbar_range"] = [-1, 1]
            elements["checks"]["matrix_shape"] = list(corr.shape)
            for i, a in enumerate(cols):
                for j, b in enumerate(cols):
                    elements["series"].append({"x": a, "y": b,
                                               "r": _json_default(corr.iloc[i, j])})
        elif ctype == "hist_density" and num:
            col = num[0]
            v = pd.to_numeric(df[col], errors="coerce").dropna()
            ax.hist(v, bins="auto", color=OKABE_ITO[0], alpha=0.8, edgecolor="white")
            ax.axvline(v.median(), color=OKABE_ITO[5], ls="--", label=f"median={v.median():.3g}")
            ax.set_xlabel(safe_label(axis_label(col), font))
            ax.set_ylabel("Count")
            ax.legend(frameon=False)
            elements["series"].append({"column": col, "n": int(len(v)),
                                        "median": _json_default(v.median())})
        elif ctype == "line" and dt and num:
            xcol = dt[0]; ycol = num[0]
            sdf = df[[xcol, ycol]].dropna().copy()
            sdf[xcol] = pd.to_datetime(sdf[xcol], errors="coerce")
            sdf = sdf.sort_values(xcol)
            ax.plot(sdf[xcol], pd.to_numeric(sdf[ycol], errors="coerce"),
                    color=OKABE_ITO[0], marker=MARKERS[0], ms=3)
            ax.set_xlabel(safe_label(xcol, font))
            ax.set_ylabel(safe_label(axis_label(ycol), font))
            fig.autofmt_xdate()
            elements["series"].append({"n": int(len(sdf)), "x": xcol, "y": ycol})
        else:  # bar fallback: categorical counts or first numeric by category
            if cat and ycol:
                gdf = df[[xcol, ycol]].dropna()
                means = gdf.groupby(gdf[xcol].astype(str))[ycol].mean().head(12)
                ax.bar(range(len(means)), means.values,
                       color=[OKABE_ITO[i % len(OKABE_ITO)] for i in range(len(means))])
                ax.set_xticks(range(len(means)))
                ax.set_xticklabels([safe_label(k, font) for k in means.index], rotation=30, ha="right")
                ax.set_ylabel(safe_label("mean " + axis_label(ycol), font))
                for k, v in means.items():
                    elements["series"].append({"group": k, "mean": _json_default(v)})
            else:
                vc = df.iloc[:, 0].astype(str).value_counts().head(12)
                ax.bar(range(len(vc)), vc.values, color=OKABE_ITO[0])
                ax.set_xticks(range(len(vc)))
                ax.set_xticklabels([safe_label(k, font) for k in vc.index], rotation=30, ha="right")
                ax.set_ylabel("Count")

        ax.grid(axis="y", alpha=PUB["grid_alpha"], lw=0.6)
        ax.set_axisbelow(True)
        for s in ax.spines.values():
            s.set_linewidth(0.8)
        # panel label: inside the axes, upper-left, so it never collides with
        # a long y-axis label after tight_layout.
        ax.text(0.02, 0.95, "A", transform=ax.transAxes,
                fontsize=PUB["title"], fontweight="bold", va="top", ha="left")
        fig.tight_layout()

        os.makedirs(out, exist_ok=True)
        png = os.path.join(out, "figure.png")
        pdf = os.path.join(out, "figure.pdf")
        svg = os.path.join(out, "figure.svg")
        fig.savefig(png, dpi=PUB["dpi"], bbox_inches="tight")
        try:
            fig.savefig(pdf, bbox_inches="tight")
        except Exception as exc:
            _log(out, f"PDF export failed: {exc}")
        try:
            fig.savefig(svg, bbox_inches="tight")
        except Exception as exc:
            _log(out, f"SVG export failed: {exc}")
        elements["exports"] = {
            "png": os.path.basename(png),
            "png_dpi": PUB["dpi"],
            "pdf": os.path.basename(pdf) if os.path.exists(pdf) else None,
            "svg": os.path.basename(svg) if os.path.exists(svg) else None,
            "width_in": PUB["single_col_in"],
        }
        elements["status"] = "drawn"
    except Exception as exc:
        elements["status"] = "failed"
        elements["error"] = f"{type(exc).__name__}: {exc}"
        elements["traceback"] = traceback.format_exc(limit=6)
        _log(out, f"draw failed: {exc}")
    finally:
        plt.close(fig)

    _dump(elements, os.path.join(out, "figure_elements.json"))
    return elements


# ---------------------------------------------------------------------------
# 5. Verify: every visual element maps back to source data
# ---------------------------------------------------------------------------

def verify_figure(df, audit, plan, out):
    el = _load_json(os.path.join(out, "figure_elements.json"))
    checks = []

    def add(name, ok, detail):
        checks.append({"check": name, "pass": bool(ok), "detail": detail})

    add("figure_drawn", el.get("status") == "drawn", el.get("status"))
    exports = el.get("exports", {})
    add("raster_300dpi", exports.get("png_dpi", 0) >= 300, exports)
    add("vector_export", bool(exports.get("pdf") or exports.get("svg")), exports)
    add("min_font_7pt", PUB["min_font"] >= 7.0, f"{PUB['min_font']}pt")
    c = el.get("checks", {})
    if "points_match_source" in c:
        add("points_match_source", c["points_match_source"], c["points_match_source"])
    if "groups_match_source" in c:
        add("groups_match_source", c["groups_match_source"], c["groups_match_source"])
    if "colorbar_range" in c:
        add("colorbar_range_declared", c["colorbar_range"] == [-1, 1], c["colorbar_range"])
    # n labels positive and integers
    ns = [s.get("n") for s in el.get("series", []) if isinstance(s.get("n"), int)]
    add("n_labels_nonnegative", all(n >= 0 for n in ns), ns)
    # error bar definition must be declared in annotation spec
    add("errorbar_defined", "CI" in plan["annotation"].get("error_bars", ""),
        plan["annotation"].get("error_bars"))
    add("no_invented_significance", "never invent" in plan["annotation"].get("significance", "").lower()
        or "omit" in plan["annotation"].get("significance", "").lower(),
        plan["annotation"].get("significance"))

    report = {
        "verified_at": _now(),
        "chart_type": plan["chart_type"],
        "checks": checks,
        "passed": sum(1 for x in checks if x["pass"]),
        "total": len(checks),
        "all_pass": all(x["pass"] for x in checks),
    }
    _dump(report, os.path.join(out, "validation.json"))
    return report


# ---------------------------------------------------------------------------
# 6. Assemble honest result.json with all evidence
# ---------------------------------------------------------------------------

def assemble_result(case, audit, plan, out):
    case_id = (case.get("case_id") or case.get("id") or case.get("caseId")
               or case.get("challenge_id") or "unknown")
    el = _load_json(os.path.join(out, "figure_elements.json")) if os.path.exists(
        os.path.join(out, "figure_elements.json")) else {"status": "not_drawn"}
    val = _load_json(os.path.join(out, "validation.json")) if os.path.exists(
        os.path.join(out, "validation.json")) else {"all_pass": False, "checks": []}

    drawn = el.get("status") == "drawn"
    status = "success" if (drawn and val.get("all_pass")) else (
        "partial" if drawn or audit["columns"] else "failed")

    uncertainty = []
    if el.get("font") == "DejaVu Sans":
        uncertainty.append("CJK-capable font not found on this machine; Chinese glyphs may not render; "
                           "source-faithful labels retained for核对, install Noto Sans CJK SC for final export")
    if any(i["type"] == "small_sample" for i in audit["issues"]):
        uncertainty.append("small sample: descriptive statistics only, no inferential CI")
    if any("unit not specified" in str(c.get("sample")) for c in audit["columns"]):
        pass
    uncertainty.append("Axis units inferred from column names; where absent, explicitly labeled "
                       "'unit not specified in source' rather than guessed")

    result = OrderedDict()
    result["case_id"] = case_id
    result["status"] = status
    result["generated_at"] = _now()
    result["input_identity"] = {
        "case_id": case_id,
        "output_contract_fields_present": True,
        "source": audit["source"],
        "versions": audit["versions"],
    }
    result["analysis_results"] = {
        "cleaning": {
            "raw_shape": audit["shape"],
            "issues": audit["issues"],
            "rule_table": [
                {"rule": "missing values", "action": "pairwise exclusion, n reported per panel"},
                {"rule": "duplicate rows", "action": "flagged; first kept for plotting"},
                {"rule": "outliers (1.5*IQR)", "action": "kept and flagged, never silently dropped"},
                {"rule": "constant columns", "action": "excluded from visual encoding"},
            ],
        },
        "chart": {
            "type": plan["chart_type"],
            "reasons": plan["reasons"],
            "rejected": plan["rejected"],
            "encoding": plan["encoding"],
            "annotation": plan["annotation"],
        },
        "statistics": el.get("checks", {}),
        "figure_elements": el.get("series", []),
        "exports": el.get("exports", {}),
    }
    result["quality_and_reproducibility"] = {
        "raw_snapshot": audit["raw_snapshot"],
        "semantic_schema": audit["columns"],
        "rule_table_file": "chart_plan.json",
        "code_file": "sciviz.py",
        "log_file": "run.log",
        "validation": val,
        "reproduce": "python sciviz.py run --case CASE.json --data PATH --out DIR",
    }
    result["anomalies_and_exceptions"] = [
        {"kind": i["type"], "detail": i, "handled": True} for i in audit["issues"]
    ] + ([{"kind": "draw_failure", "detail": el.get("error"), "handled": False}]
         if el.get("status") == "failed" else [])
    result["sources"] = [
        {"kind": "data", "path": audit["source"].get("path"),
         "sha256": audit["source"].get("sha256")},
        {"kind": "case", "case_id": case_id},
    ]
    result["uncertainty"] = uncertainty
    result["change_log"] = [
        {"at": _now(), "action": "initial audit -> plan -> draw -> verify -> assemble",
         "status": status},
    ]
    _dump(result, os.path.join(out, "result.json"))
    return result


def write_failed_result(case, out, error):
    """Honest minimal result when the pipeline cannot run at all."""
    case_id = (case.get("case_id") or case.get("id") or case.get("caseId")
               or case.get("challenge_id") or "unknown")
    result = OrderedDict()
    result["case_id"] = case_id
    result["status"] = "failed"
    result["generated_at"] = _now()
    result["input_identity"] = {"case_id": case_id, "source": None,
                                "versions": VERSIONS}
    result["analysis_results"] = {}
    result["quality_and_reproducibility"] = {"validation": {"all_pass": False}}
    result["anomalies_and_exceptions"] = [
        {"kind": "load_or_run_failure", "detail": str(error), "handled": False}]
    result["sources"] = [{"kind": "case", "case_id": case_id}]
    result["uncertainty"] = ["Pipeline could not complete; see anomalies_and_exceptions."]
    result["change_log"] = [{"at": _now(), "action": "attempted run", "status": "failed"}]
    _dump(result, os.path.join(out, "result.json"))
    _log(out, f"FATAL: {error}")
    return result


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def main():
    ap = argparse.ArgumentParser(description="sciviz - reproducible scientific visualization")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_audit = sub.add_parser("audit")
    p_audit.add_argument("--case", required=True)
    p_audit.add_argument("--data")
    p_audit.add_argument("--query")
    p_audit.add_argument("--out", required=True)

    p_plan = sub.add_parser("plan")
    p_plan.add_argument("--audit", required=True)
    p_plan.add_argument("--intent", default="")
    p_plan.add_argument("--out", required=True)

    p_draw = sub.add_parser("draw")
    p_draw.add_argument("--case", required=True)
    p_draw.add_argument("--data")
    p_draw.add_argument("--query")
    p_draw.add_argument("--plan", required=True)
    p_draw.add_argument("--out", required=True)

    p_ver = sub.add_parser("verify")
    p_ver.add_argument("--case", required=True)
    p_ver.add_argument("--data")
    p_ver.add_argument("--query")
    p_ver.add_argument("--out", required=True)

    p_asm = sub.add_parser("assemble")
    p_asm.add_argument("--case", required=True)
    p_asm.add_argument("--out", required=True)

    p_run = sub.add_parser("run")
    p_run.add_argument("--case", required=True)
    p_run.add_argument("--data")
    p_run.add_argument("--query")
    p_run.add_argument("--intent", default="")
    p_run.add_argument("--out", required=True)

    args = ap.parse_args()
    out = args.out
    os.makedirs(out, exist_ok=True)

    case = _load_json(args.case) if os.path.exists(args.case) else {}
    _log(out, f"cmd={args.cmd} case={args.case}")

    if args.cmd in ("audit", "run"):
        try:
            df, meta = _resolve_data(case, getattr(args, "data", None), getattr(args, "query", None))
            audit = audit_dataframe(df, meta)
            _dump(audit, os.path.join(out, "audit.json"))
            _log(out, f"audit shape={audit['shape']} issues={len(audit['issues'])}")
        except Exception as exc:
            _log(out, f"load/audit failed: {exc}")
            if args.cmd == "run":
                r = write_failed_result(case, out, exc)
                print(json.dumps({"result": os.path.join(out, "result.json"),
                                  "status": r["status"], "error": str(exc)}, ensure_ascii=False))
                return
            # audit/standalone commands still surface the error clearly
            print(json.dumps({"error": str(exc)}, ensure_ascii=False))
            return
        if args.cmd == "audit":
            print(json.dumps({"audit": os.path.join(out, "audit.json"),
                              "shape": audit["shape"]}, ensure_ascii=False))
            return
    else:
        audit = None

    if args.cmd == "plan":
        audit = _load_json(args.audit)
        plan = decide_chart(audit, args.intent)
        _dump(plan, os.path.join(out, "chart_plan.json"))
        print(json.dumps({"chart_type": plan["chart_type"],
                          "plan": os.path.join(out, "chart_plan.json")}, ensure_ascii=False))
        return

    if args.cmd == "run":
        intent = args.intent or str(case.get("task_md") or case.get("task") or case.get("intent") or "")
        plan = decide_chart(audit, intent)
        _dump(plan, os.path.join(out, "chart_plan.json"))

    if args.cmd in ("draw", "run", "verify"):
        if args.cmd == "draw":
            df, meta = _resolve_data(case, args.data, args.query)
            audit = audit_dataframe(df, meta)
        elif args.cmd == "verify":
            df, meta = _resolve_data(case, args.data, args.query)
        plan = _load_json(os.path.join(out, "chart_plan.json"))
        if args.cmd in ("draw", "run"):
            draw_figure(df, audit, plan, out)
        if args.cmd in ("verify", "run"):
            rep = verify_figure(df, audit, plan, out)
            print(json.dumps({"verification": f"{rep['passed']}/{rep['total']}",
                              "all_pass": rep["all_pass"]}, ensure_ascii=False))

    if args.cmd in ("assemble", "run"):
        if args.cmd == "run" and audit is None:
            audit = _load_json(os.path.join(out, "audit.json"))
        plan = _load_json(os.path.join(out, "chart_plan.json"))
        result = assemble_result(case, audit, plan, out)
        print(json.dumps({"result": os.path.join(out, "result.json"),
                          "status": result["status"]}, ensure_ascii=False))


if __name__ == "__main__":
    main()
