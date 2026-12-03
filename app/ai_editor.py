"""AI Co-Creation Document Editor: block model, SSE ghost text, Matplotlib charts, snapshots & export."""

from __future__ import annotations

import base64
import io
import json
import logging
import os
import re
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Iterator, Literal

from pydantic import BaseModel, Field

from app import llm as ai_json, fonts
from app.common import uid
from app.knowledge import deepseek_client

log = logging.getLogger(__name__)
_LOCK = threading.Lock()

BlockType = Literal[
    "heading",
    "paragraph",
    "list",
    "quote",
    "callout",
    "code",
    "divider",
    "table",
    "chart",
    "image",
]
WidthMode = Literal["full", "wide", "center"]
AlignMode = Literal["left", "center", "right", "justify"]
ChartType = Literal["bar", "barh", "line", "scatter", "box", "pie"]
LineStyle = Literal["solid", "dashed", "dashdot", "dotted"]
RewriteAction = Literal["polish", "expand", "shorten", "tone", "structure"]

PALETTES: dict[str, list[str]] = {
    "medical": ["#0ea5e9", "#6366f1", "#14b8a6", "#f59e0b", "#ec4899", "#64748b"],
    "ocean": ["#0284c7", "#38bdf8", "#0369a1", "#22d3ee", "#818cf8", "#0f766e"],
    "emerald": ["#059669", "#10b981", "#34d399", "#0d9488", "#0284c7", "#84cc16"],
    "warm": ["#ea580c", "#f59e0b", "#ef4444", "#d97706", "#ec4899", "#8b5cf6"],
    "slate": ["#334155", "#0ea5e9", "#64748b", "#475569", "#94a3b8", "#1e293b"],
}

GHOST_SYSTEM_PROMPT = (
    "你是专业文档共创助手，负责在用户输入标题或停顿时，续写下一段高质量、逻辑严密的正文建议。\n"
    "严格防幻觉规则：\n"
    "1. 只输出可直接接在光标后的纯正文（80-180字），不要重复标题，不要输出解释性开场白或 Markdown 标题符号。\n"
    "2. 遇到上下文或参考资料中未核实、缺失的具体数值、注册证编号、医保收费编码、技术参数或日期时，"
    "必须明确输出 `[待补充: 具体事项]` 占位符（例如：`市场规模约 [待补充: 2026年细分市场规模]`、`注册证号 [待补充: NMPA注册证号]`），绝对禁止编造数据。\n"
    "3. 语言风格保持客观、克制、正式、可直接用于正式报告。"
)

REWRITE_PROMPTS: dict[str, str] = {
    "polish": "请对以下段落进行专业润色，提升表达流畅度、专业度与条理性，保留所有原始事实，禁止编造新数据。",
    "expand": "请对以下内容进行结构化扩写，补充分析维度与逻辑推演；如涉及未给出的具体数值/编码/日期，必须使用 `[待补充: 具体事项]` 占位符，严禁编造。",
    "shorten": "请精简以下内容，保留核心结论与关键数据，删除冗余修饰，使表达更紧凑有力。",
    "tone": "请调整以下内容的语气，使其更符合正式商业/临床研究报告的客观、审慎、决策导向风格。",
    "structure": "请补全并优化以下内容的结构层次（如背景—核心发现—影响/建议），必要时使用清晰分点；缺失事实以 `[待补充: 具体事项]` 标注。",
}


class ChartSeries(BaseModel):
    model_config = {"extra": "ignore"}
    name: str = Field(default="系列1", max_length=60)
    values: list[float] = Field(default_factory=list, max_length=50)


class ChartData(BaseModel):
    model_config = {"extra": "ignore"}
    labels: list[str] = Field(default_factory=list, max_length=50)
    series: list[ChartSeries] = Field(default_factory=list, max_length=8)
    unit: str = Field(default="", max_length=30)
    suggested_type: ChartType = "bar"
    title: str = Field(default="数据对比图", max_length=120)


class ChartStyle(BaseModel):
    model_config = {"extra": "ignore"}
    chart_type: ChartType = "bar"
    title: str = Field(default="数据对比图", max_length=120)
    xlabel: str = Field(default="", max_length=60)
    ylabel: str = Field(default="", max_length=60)
    palette: str = Field(default="medical", max_length=30)
    primary_color: str = Field(default="#0ea5e9", max_length=20)
    line_style: LineStyle = "solid"
    show_legend: bool = True
    show_grid: bool = True
    show_values: bool = True


class BlockModel(BaseModel):
    model_config = {"extra": "ignore"}
    id: str = Field(default_factory=lambda: "blk_" + uid()[:8])
    type: BlockType = "paragraph"
    level: int = Field(default=2, ge=1, le=4)
    content: str = Field(default="", max_length=12000)
    html: str = Field(default="", max_length=24000)
    list_style: Literal["bullet", "ordered"] = "bullet"
    callout_tone: Literal["info", "tip", "warn"] = "info"
    table_data: dict | None = None
    chart_data: dict | None = None
    chart_style: dict | None = None
    chart_url: str = Field(default="", max_length=400)
    image_url: str = Field(default="", max_length=400)
    diagram_id: str = Field(default="", pattern=r"^(?:|diag_[a-zA-Z0-9_-]{1,64})$")
    caption: str = Field(default="", max_length=200)
    width: WidthMode = "full"
    align: AlignMode = "left"
    locked: bool = False


class AssetUploadRequest(BaseModel):
    model_config = {"extra": "forbid"}
    data_url: str = Field(min_length=20, max_length=8_000_000)
    caption: str = Field(default="手绘示意图", max_length=200)


class DocumentCreate(BaseModel):
    model_config = {"extra": "forbid", "str_strip_whitespace": True}
    title: str = Field(default="未命名共创文档", min_length=1, max_length=160)
    kb_id: str | None = None


class DocumentSave(BaseModel):
    model_config = {"extra": "ignore"}
    title: str = Field(min_length=1, max_length=160)
    kb_id: str | None = None
    blocks: list[BlockModel] = Field(default_factory=list, max_length=300)
    editor_settings: dict | None = None
    snapshot_reason: str | None = Field(default=None, max_length=120)


class BlockRewriteRequest(BaseModel):
    model_config = {"extra": "forbid"}
    content: str = Field(min_length=1, max_length=12000)
    action: RewriteAction = "polish"
    instruction: str = Field(default="", max_length=600)
    context: str = Field(default="", max_length=2000)


class BatchPolishRequest(BaseModel):
    model_config = {"extra": "forbid"}
    action: RewriteAction = "polish"
    instruction: str = Field(default="", max_length=400)


class GhostStreamRequest(BaseModel):
    model_config = {"extra": "forbid"}
    doc_id: str = Field(default="", max_length=64)
    block_id: str = Field(default="", max_length=64)
    heading: str = Field(default="", max_length=240)
    prefix: str = Field(default="", max_length=4000)
    outline: list[str] = Field(default_factory=list, max_length=60)
    surrounding: str = Field(default="", max_length=4000)
    kb_id: str | None = None


class SelectionChartRequest(BaseModel):
    model_config = {"extra": "forbid"}
    doc_id: str = Field(min_length=1, max_length=64)
    selection_text: str = Field(min_length=2, max_length=8000)
    preferred_type: ChartType | None = None


class ChartRenderRequest(BaseModel):
    model_config = {"extra": "forbid"}
    doc_id: str = Field(min_length=1, max_length=64)
    chart_data: ChartData
    chart_style: ChartStyle


class SnapshotCreateRequest(BaseModel):
    model_config = {"extra": "forbid"}
    reason: str = Field(default="手动保存版本快照", min_length=1, max_length=120)


def now_cn_iso() -> str:
    return datetime.now(timezone(timedelta(hours=8))).isoformat(timespec="seconds")


def editor_root() -> Path:
    base = Path(os.getenv("AI_EDITOR_DATA_DIR", "data")) / "ai-editor"
    base.mkdir(parents=True, exist_ok=True)
    return base


def assets_dir(doc_id: str) -> Path:
    safe = re.sub(r"[^a-zA-Z0-9_-]", "", doc_id) or "default"
    d = editor_root() / "assets" / safe
    d.mkdir(parents=True, exist_ok=True)
    return d


def _doc_path(doc_id: str) -> Path:
    safe = re.sub(r"[^a-zA-Z0-9_-]", "", doc_id)
    if not safe:
        raise ValueError("非法的文档编号")
    return editor_root() / f"{safe}.json"


def _seed_default_document() -> dict:
    timestamp = now_cn_iso()
    blocks = [BlockModel(type="heading", level=1, content="欢迎使用 AI-Editor").model_dump(),
              BlockModel(content="在这里编写文档、关联知识库，或把选中的文字转换成图表与 Draw.io 绘图。示例内容仅用于演示。").model_dump()]
    doc = {"id": "doc_welcome", "title": "欢迎使用 AI-Editor", "kb_id": None,
           "created_at": timestamp, "updated_at": timestamp, "blocks": blocks, "snapshots": []}
    _doc_path(doc["id"]).write_text(json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8")
    return doc


def seed_showcase_document(overwrite: bool = False) -> dict:
    doc = create_document(DocumentCreate(title="AI-Editor 功能示例"))
    data = ChartData(labels=["方案 A", "方案 B", "方案 C"], series=[ChartSeries(name="示例数值", values=[20, 35, 28])])
    style = ChartStyle(title="演示数据（非真实统计）")
    chart = render_chart_png(doc["id"], data, style)
    return save_document(doc["id"], DocumentSave(title=doc["title"], blocks=[
        BlockModel(type="heading", level=1, content="文档与可视化示例"),
        BlockModel(content="这些数值为虚构演示数据。选中文字可生成图表，锁定段落可避免批量润色覆盖。"),
        BlockModel(type="chart", chart_data=data.model_dump(), chart_style=style.model_dump(), chart_url=chart["chart_url"], caption=style.title)
    ]))


def list_documents() -> list[dict]:
    root = editor_root()
    files = sorted(root.glob("doc_*.json"), key=lambda p: p.stat().st_mtime, reverse=True)
    if not files:
        _seed_default_document()
        files = sorted(root.glob("doc_*.json"), key=lambda p: p.stat().st_mtime, reverse=True)
    items = []
    for p in files:
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
            items.append(
                {
                    "id": d["id"],
                    "title": d.get("title", "未命名文档"),
                    "updated_at": d.get("updated_at", ""),
                    "block_count": len(d.get("blocks", [])),
                    "snapshot_count": len(d.get("snapshots", [])),
                }
            )
        except Exception:
            continue
    return items


def get_document(doc_id: str) -> dict:
    p = _doc_path(doc_id)
    if not p.is_file():
        raise LookupError("文档不存在")
    return json.loads(p.read_text(encoding="utf-8"))


def create_document(payload: DocumentCreate) -> dict:
    doc_id = "doc_" + uid()[:10]
    now = now_cn_iso()
    blocks = [
        {
            "id": "blk_" + uid()[:8],
            "type": "heading",
            "level": 1,
            "content": payload.title,
            "width": "full",
            "align": "left",
            "locked": False,
        },
        {
            "id": "blk_" + uid()[:8],
            "type": "paragraph",
            "content": "",
            "width": "full",
            "align": "left",
            "locked": False,
        },
    ]
    doc = {
        "id": doc_id,
        "title": payload.title,
        "kb_id": payload.kb_id,
        "created_at": now,
        "updated_at": now,
        "blocks": blocks,
        "snapshots": [
            {"id": "snap_" + uid()[:8], "created_at": now, "reason": "新建文档", "blocks": blocks}
        ],
    }
    with _LOCK:
        _doc_path(doc_id).write_text(json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8")
    return doc


def delete_document(doc_id: str) -> dict:
    p = _doc_path(doc_id)
    if not p.is_file():
        raise LookupError("文档不存在")
    p.unlink()
    return {"deleted": doc_id}


def _push_snapshot(doc: dict, reason: str):
    snaps = doc.setdefault("snapshots", [])
    snaps.insert(
        0,
        {
            "id": "snap_" + uid()[:8],
            "created_at": now_cn_iso(),
            "reason": reason[:120],
            "blocks": json.loads(json.dumps(doc.get("blocks", []), ensure_ascii=False)),
        },
    )
    doc["snapshots"] = snaps[:25]


def save_document(doc_id: str, payload: DocumentSave) -> dict:
    with _LOCK:
        doc = get_document(doc_id)
        if payload.snapshot_reason:
            _push_snapshot(doc, payload.snapshot_reason)
        doc["title"] = payload.title
        doc["kb_id"] = payload.kb_id
        doc["blocks"] = [b.model_dump() for b in payload.blocks]
        if payload.editor_settings is not None:
            doc["editor_settings"] = payload.editor_settings
        doc["updated_at"] = now_cn_iso()
        _doc_path(doc_id).write_text(json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8")
    return doc


def save_data_url_asset(doc_id: str, data_url: str) -> dict:
    """Save a base64 PNG/JPEG drawing or image asset for an editor document."""
    raw = data_url.strip()
    if "," in raw:
        raw = raw.split(",", 1)[1]
    try:
        binary = base64.b64decode(raw, validate=True)
    except Exception as exc:
        raise ValueError("图片 Base64 数据格式无效") from exc
    if len(binary) > 6_000_000:
        raise ValueError("图片体积超过 6MB 上限")
    fname = f"draw_{uid()[:10]}.png"
    target = assets_dir(doc_id) / fname
    target.write_bytes(binary)
    return {
        "filename": fname,
        "image_url": f"/api/editor/assets/{doc_id}/{fname}",
    }


def create_snapshot(doc_id: str, reason: str) -> dict:
    with _LOCK:
        doc = get_document(doc_id)
        _push_snapshot(doc, reason)
        doc["updated_at"] = now_cn_iso()
        _doc_path(doc_id).write_text(json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8")
    return doc


def restore_snapshot(doc_id: str, snap_id: str) -> dict:
    with _LOCK:
        doc = get_document(doc_id)
        target = next((s for s in doc.get("snapshots", []) if s["id"] == snap_id), None)
        if not target:
            raise LookupError("版本快照不存在")
        _push_snapshot(doc, f"回退至「{target.get('reason', snap_id)}」前自动备份")
        doc["blocks"] = json.loads(json.dumps(target["blocks"], ensure_ascii=False))
        doc["updated_at"] = now_cn_iso()
        _doc_path(doc_id).write_text(json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8")
    return doc


def _hex_shades(primary: str) -> list[str]:
    h = primary.strip().lstrip("#")
    if not re.fullmatch(r"[0-9a-fA-F]{6}", h):
        return PALETTES["medical"]
    r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    factors = [1.0, 0.78, 1.2, 0.58, 1.35, 0.42]
    colors = []
    for f in factors:
        nr = max(0, min(255, int(r * f)))
        ng = max(0, min(255, int(g * f)))
        nb = max(0, min(255, int(b * f)))
        colors.append(f"#{nr:02x}{ng:02x}{nb:02x}")
    return colors


def render_chart_png(
    doc_id: str,
    chart_data: dict | ChartData,
    chart_style: dict | ChartStyle,
    filename: str | None = None,
) -> dict:
    """Render a high-DPI CJK-capable Matplotlib PNG chart from structured data + style."""
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import numpy as np
    from matplotlib.font_manager import FontProperties

    data = chart_data if isinstance(chart_data, ChartData) else ChartData.model_validate(chart_data)
    style = chart_style if isinstance(chart_style, ChartStyle) else ChartStyle.model_validate(chart_style)

    if not data.series or not any(s.values for s in data.series):
        raise ValueError("图表缺少可绘制的数值系列")

    font_path = fonts.cjk_font()
    fp = FontProperties(fname=str(font_path)) if font_path else FontProperties()
    if font_path:
        plt.rcParams["font.sans-serif"] = [fp.get_name()]
    plt.rcParams["axes.unicode_minus"] = False

    colors = (
        _hex_shades(style.primary_color)
        if style.palette == "custom"
        else PALETTES.get(style.palette, PALETTES["medical"])
    )

    fig, ax = plt.subplots(figsize=(7.6, 4.4), dpi=200)
    fig.patch.set_facecolor("#ffffff")
    ax.set_facecolor("#f8fafc")

    labels = data.labels or [f"项{i + 1}" for i in range(len(data.series[0].values))]
    n_labels = len(labels)
    x = np.arange(n_labels)
    ctype = style.chart_type

    line_style_map = {"solid": "-", "dashed": "--", "dashdot": "-.", "dotted": ":"}
    ls = line_style_map.get(getattr(style, "line_style", "solid"), "-")
    show_values = getattr(style, "show_values", True)

    if ctype == "bar":
        width = 0.72 / max(len(data.series), 1)
        for idx, s in enumerate(data.series):
            vals = (s.values + [0.0] * n_labels)[:n_labels]
            offset = (idx - (len(data.series) - 1) / 2) * width
            bars = ax.bar(x + offset, vals, width=width * 0.9, label=s.name, color=colors[idx % len(colors)], edgecolor="none", zorder=3)
            if show_values:
                for b in bars:
                    h_val = b.get_height()
                    ax.annotate(
                        f"{h_val:g}",
                        xy=(b.get_x() + b.get_width() / 2, h_val),
                        xytext=(0, 3),
                        textcoords="offset points",
                        ha="center",
                        va="bottom",
                        fontsize=8.5,
                        color="#334155",
                        fontproperties=fp,
                    )
        ax.set_xticks(x)
        ax.set_xticklabels(labels, fontproperties=fp, fontsize=9.5)
    elif ctype == "barh":
        height = 0.72 / max(len(data.series), 1)
        for idx, s in enumerate(data.series):
            vals = (s.values + [0.0] * n_labels)[:n_labels]
            offset = (idx - (len(data.series) - 1) / 2) * height
            bars = ax.barh(x + offset, vals, height=height * 0.9, label=s.name, color=colors[idx % len(colors)], zorder=3)
            if show_values:
                for b in bars:
                    w_val = b.get_width()
                    ax.annotate(
                        f"{w_val:g}",
                        xy=(w_val, b.get_y() + b.get_height() / 2),
                        xytext=(4, 0),
                        textcoords="offset points",
                        ha="left",
                        va="center",
                        fontsize=8.5,
                        color="#334155",
                        fontproperties=fp,
                    )
        ax.set_yticks(x)
        ax.set_yticklabels(labels, fontproperties=fp, fontsize=9.5)
        ax.invert_yaxis()
    elif ctype == "line":
        for idx, s in enumerate(data.series):
            vals = (s.values + [0.0] * n_labels)[:n_labels]
            c = colors[idx % len(colors)]
            ax.plot(x, vals, marker="o", linestyle=ls, linewidth=2.4, markersize=6, label=s.name, color=c, zorder=3)
            if show_values:
                for xi, yi in zip(x, vals):
                    ax.annotate(
                        f"{yi:g}",
                        xy=(xi, yi),
                        xytext=(0, 6),
                        textcoords="offset points",
                        ha="center",
                        fontsize=8.5,
                        color="#334155",
                        fontproperties=fp,
                    )
        ax.set_xticks(x)
        ax.set_xticklabels(labels, fontproperties=fp, fontsize=9.5)
    elif ctype == "scatter":
        for idx, s in enumerate(data.series):
            vals = (s.values + [0.0] * n_labels)[:n_labels]
            ax.scatter(x, vals, s=78, alpha=0.88, label=s.name, color=colors[idx % len(colors)], edgecolors="#ffffff", linewidth=1.0, zorder=3)
            if show_values:
                for xi, yi in zip(x, vals):
                    ax.annotate(
                        f"{yi:g}",
                        xy=(xi, yi),
                        xytext=(0, 6),
                        textcoords="offset points",
                        ha="center",
                        fontsize=8,
                        color="#475569",
                        fontproperties=fp,
                    )
        ax.set_xticks(x)
        ax.set_xticklabels(labels, fontproperties=fp, fontsize=9.5)
    elif ctype == "box":
        box_data = [s.values for s in data.series if s.values]
        box_labels = [s.name for s in data.series if s.values]
        try:
            bp = ax.boxplot(box_data, patch_artist=True, tick_labels=box_labels)
        except TypeError:
            bp = ax.boxplot(box_data, patch_artist=True, labels=box_labels)
        for idx, patch in enumerate(bp["boxes"]):
            patch.set_facecolor(colors[idx % len(colors)])
            patch.set_alpha(0.75)
        for lbl in ax.get_xticklabels():
            lbl.set_fontproperties(fp)
    elif ctype == "pie":
        first_vals = (data.series[0].values + [0.0] * n_labels)[:n_labels]
        pie_pairs = [(lb, max(float(v), 0.0)) for lb, v in zip(labels, first_vals) if float(v) > 0]
        if not pie_pairs:
            pie_pairs = [(lb, 1.0) for lb in labels]
        pie_labels = [p[0] for p in pie_pairs]
        pie_vals = [p[1] for p in pie_pairs]
        pie_colors = [colors[i % len(colors)] for i in range(len(pie_vals))]
        wedges, texts, *rest = ax.pie(
            pie_vals,
            labels=pie_labels if not style.show_legend else None,
            colors=pie_colors,
            autopct="%1.1f%%" if show_values else None,
            startangle=90,
            pctdistance=0.76,
            wedgeprops={"linewidth": 1.2, "edgecolor": "#ffffff"},
        )
        for t in texts:
            t.set_fontproperties(fp)
            t.set_fontsize(9)
            t.set_color("#334155")
        if rest:
            for at in rest[0]:
                at.set_fontproperties(fp)
                at.set_fontsize(8.5)
                at.set_color("#0f172a")
        ax.axis("equal")
        if style.show_legend:
            ax.legend(wedges, pie_labels, prop=fp, loc="center left", bbox_to_anchor=(1.0, 0.5), frameon=True, facecolor="#ffffff", edgecolor="#e2e8f0", fontsize=9)

    title_text = style.title or data.title or "数据图表"
    ax.set_title(title_text, fontproperties=fp, fontsize=12.5, fontweight="bold", color="#0f172a", pad=12)
    if ctype != "pie":
        if style.xlabel:
            ax.set_xlabel(style.xlabel, fontproperties=fp, fontsize=10, color="#334155")
        ylabel = style.ylabel or (f"数值（{data.unit}）" if data.unit else "")
        if ylabel and ctype != "barh":
            ax.set_ylabel(ylabel, fontproperties=fp, fontsize=10, color="#334155")
        elif ylabel and ctype == "barh" and not style.xlabel:
            ax.set_xlabel(ylabel, fontproperties=fp, fontsize=10, color="#334155")

        if style.show_grid:
            ax.grid(True, linestyle="--", alpha=0.45, color="#cbd5e1", zorder=0)
        else:
            ax.grid(False)

        ax.spines["top"].set_visible(False)
        ax.spines["right"].set_visible(False)
        ax.spines["left"].set_color("#cbd5e1")
        ax.spines["bottom"].set_color("#cbd5e1")

        if style.show_legend and ctype != "box" and len(data.series) >= 1:
            ax.legend(prop=fp, frameon=True, facecolor="#ffffff", edgecolor="#e2e8f0", fontsize=9)

    fig.tight_layout()
    fname = filename or f"chart_{uid()[:10]}.png"
    safe_fname = re.sub(r"[^a-zA-Z0-9._-]", "", fname)
    if not safe_fname.endswith(".png"):
        safe_fname += ".png"
    out_path = assets_dir(doc_id) / safe_fname
    fig.savefig(out_path, dpi=200, bbox_inches="tight", facecolor="#ffffff")
    plt.close(fig)

    safe_doc = re.sub(r"[^a-zA-Z0-9_-]", "", doc_id) or "default"
    return {
        "filename": safe_fname,
        "chart_url": f"/api/editor/assets/{safe_doc}/{safe_fname}",
    }


def _deterministic_parse_chart_data(text: str) -> ChartData:
    """Parse Markdown tables, CSV/TSV rows, or 'label: number' text snippets into ChartData."""
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    # 1. Markdown table or delimited rows
    table_rows = []
    for ln in lines:
        if re.fullmatch(r"[\|\-\s:]+", ln):
            continue
        if "|" in ln:
            cells = [c.strip() for c in ln.strip("|").split("|")]
            if len(cells) >= 2:
                table_rows.append(cells)
        elif "\t" in ln:
            cells = [c.strip() for c in ln.split("\t")]
            if len(cells) >= 2:
                table_rows.append(cells)

    if len(table_rows) >= 2:
        header = table_rows[0]
        data_rows = table_rows[1:]
        num_cols = []
        for c_idx in range(1, len(header)):
            vals = []
            for row in data_rows:
                if c_idx < len(row):
                    m = re.search(r"-?\d+(?:\.\d+)?", row[c_idx].replace(",", ""))
                    if m:
                        vals.append(float(m.group(0)))
            if len(vals) >= max(1, len(data_rows) // 2):
                num_cols.append(c_idx)
        if num_cols:
            labels = [r[0][:24] for r in data_rows]
            series = []
            for c_idx in num_cols[:4]:
                vals = []
                for row in data_rows:
                    cell = row[c_idx] if c_idx < len(row) else "0"
                    m = re.search(r"-?\d+(?:\.\d+)?", cell.replace(",", ""))
                    vals.append(float(m.group(0)) if m else 0.0)
                series.append(ChartSeries(name=header[c_idx][:28], values=vals))
            unit_m = re.search(r"(万元|亿元|元|%|MHz|台|套|家|例)", " ".join(header))
            return ChartData(
                labels=labels,
                series=series,
                unit=unit_m.group(1) if unit_m else "",
                suggested_type="bar",
                title="选区数据可视化对比",
            )

    # 2. Inline label-number pairs: e.g. "迈瑞 68.5万，科诺 58万" or "2023年: 120"
    pairs = re.findall(
        r"([\u4e00-\u9fa5A-Za-z0-9_.\-]{1,22})\s*[:：为约达\s]\s*(-?\d+(?:\.\d+)?)\s*(万元|亿元|万|%|MHz|台|套)?",
        text,
    )
    if pairs:
        labels = [p[0] for p in pairs[:12]]
        values = [float(p[1]) for p in pairs[:12]]
        unit = next((p[2] for p in pairs if p[2]), "")
        if all(re.search(r"20\d{2}|Q[1-4]|月|周|第\d+年", lb) for lb in labels):
            suggested: ChartType = "line"
        elif (unit == "%" or re.search(r"占比|份额|比例|构成", text)) and len(values) >= 2 and all(v > 0 for v in values):
            suggested = "pie"
        elif len(labels) >= 6 and max(len(lb) for lb in labels) >= 5:
            suggested = "barh"
        else:
            suggested = "bar"
        return ChartData(
            labels=labels,
            series=[ChartSeries(name="提取指标", values=values)],
            unit=unit,
            suggested_type=suggested,
            title="选区数据提取图表",
        )

    raise ValueError("未能从选区文本中识别出可绘图的数值数据，请框选包含数字或表格的内容")


def parse_selection_to_chart_data(selection_text: str, client=None) -> ChartData:
    llm = client or deepseek_client()
    if llm is not None:
        try:
            if hasattr(llm, "model_copy"):
                llm = llm.model_copy(update={"request_timeout": 35, "max_retries": 0, "max_tokens": 1200})
            extracted = ai_json.ask(
                llm,
                "你是数据图表提取器。将用户框选的中文文本或表格解析为可直接绘图的结构化 JSON。\n"
                "规则：1. 严禁编造选区中不存在的数字；"
                "2. 自动分析数据语义并推荐最合适的图表类型（时间趋势选 line、占比/份额构成选 pie、多类别对比选 bar、长标签排名选 barh、相关性分布选 scatter、多组离散分布选 box）；"
                "3. 自动识别单位 unit 与简洁图标题 title。\n"
                "只输出严格符合 JSON Schema 的 JSON：\n"
                + json.dumps(ChartData.model_json_schema(), ensure_ascii=False),
                {"selection_text": selection_text[:4000]},
            )
            parsed = ChartData.model_validate(extracted)
            if parsed.labels and parsed.series and any(s.values for s in parsed.series):
                return parsed
        except Exception:
            log.warning("Chart LLM extraction failed, falling back to deterministic parser", exc_info=True)
    return _deterministic_parse_chart_data(selection_text)


def rewrite_block(payload: BlockRewriteRequest, client=None) -> dict:
    llm = client or deepseek_client()
    base_prompt = REWRITE_PROMPTS.get(payload.action, REWRITE_PROMPTS["polish"])
    if llm is not None:
        try:
            if hasattr(llm, "model_copy"):
                llm = llm.model_copy(update={"request_timeout": 40, "max_retries": 0, "max_tokens": 1600})
            user_msg = f"操作要求：{base_prompt}\n"
            if payload.instruction:
                user_msg += f"附加指令：{payload.instruction}\n"
            if payload.context:
                user_msg += f"前后文参考：{payload.context[:1200]}\n"
            user_msg += f"\n待改写原文：\n{payload.content}"
            resp = llm.invoke(
                [
                    (
                        "system",
                        "你是专业文档共创编辑助手。仅输出改写后的正文内容，不要添加多余解释。遇到缺失的具体数值、编码或日期时输出 `[待补充: 具体事项]`，严禁编造数据。",
                    ),
                    ("human", user_msg),
                ]
            )
            suggested = (getattr(resp, "content", "") or "").strip()
            if suggested:
                return {"original": payload.content, "suggested": suggested, "rewritten": suggested, "action": payload.action}
        except Exception:
            log.warning("Block rewrite LLM failed, using deterministic fallback", exc_info=True)

    # Deterministic fallback when LLM key is absent
    text = payload.content.strip()
    if payload.action == "shorten":
        suggested = text[: max(40, len(text) // 2)].rstrip("，,；;") + "。"
    elif payload.action == "expand":
        suggested = (
            f"{text}\n需进一步核实关键论据与量化指标，包括 [待补充: 支撑数据] 及 [待补充: 来源与适用条件]。"
        )
    elif payload.action == "structure":
        suggested = f"【核心结论】{text}\n【关键依据】[待补充: 支撑数据与资料来源]\n【后续建议】结合实际使用场景持续验证。"
    elif payload.action == "tone":
        suggested = f"综合现有资料研判，{text.lstrip('综合现有资料研判，')}"
    else:
        suggested = re.sub(r"\s+", " ", text)
        if not suggested.endswith(("。", "！", "？", ".")):
            suggested += "。"
    return {"original": payload.content, "suggested": suggested, "rewritten": suggested, "action": payload.action}


def batch_polish_document(doc_id: str, payload: BatchPolishRequest, client=None) -> dict:
    with _LOCK:
        doc = get_document(doc_id)
        _push_snapshot(doc, f"全局AI批处理({payload.action})前自动快照")
        updated_ids: list[str] = []
        skipped_locked_ids: list[str] = []
        for blk in doc.get("blocks", []):
            if blk.get("type") != "paragraph" or not (blk.get("content") or "").strip():
                continue
            if blk.get("locked"):
                skipped_locked_ids.append(blk["id"])
                continue
            res = rewrite_block(
                BlockRewriteRequest(
                    content=blk["content"],
                    action=payload.action,
                    instruction=payload.instruction,
                ),
                client=client,
            )
            blk["content"] = res["suggested"]
            updated_ids.append(blk["id"])
        doc["updated_at"] = now_cn_iso()
        _doc_path(doc_id).write_text(json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8")
    return {
        "document": doc,
        "updated_ids": updated_ids,
        "skipped_locked_ids": skipped_locked_ids,
    }


def stream_ghost_text(
    payload: GhostStreamRequest,
    database=None,
    client=None,
) -> Iterator[str]:
    """Yield SSE events (`event: delta` / `event: done`) for inline Ghost Text completion."""
    kb_snippets = ""
    if payload.kb_id and database is not None:
        try:
            from app.knowledge_api import retrieve

            query = (payload.heading + " " + payload.prefix[-120:]).strip()
            if query:
                hits = retrieve(payload.kb_id, query, limit=3)
                kb_snippets = "\n".join(f"- {h.get('text', '')[:300]}" for h in hits)
        except Exception:
            log.debug("KB retrieval skipped for ghost text", exc_info=True)

    llm = client or deepseek_client()
    user_prompt = (
        f"文档大纲：{' / '.join(payload.outline[:20]) or '暂无'}\n"
        f"当前所属标题：{payload.heading or '正文段落'}\n"
        f"前后文内容：{payload.surrounding[:1500] or '暂无'}\n"
        f"光标前已输入文本：{payload.prefix[-600:] or '（新段落开头）'}\n"
    )
    if kb_snippets:
        user_prompt += f"关联知识库参考素材：\n{kb_snippets}\n"
    user_prompt += "\n请直接续写下一段灰色幽灵建议文本（80-160字），缺失具体数据必须用 `[待补充: 具体事项]` 标注："

    if llm is not None:
        try:
            if hasattr(llm, "model_copy"):
                llm = llm.model_copy(update={"request_timeout": 30, "max_retries": 0, "max_tokens": 360})
            for chunk in llm.stream([("system", GHOST_SYSTEM_PROMPT), ("human", user_prompt)]):
                token = getattr(chunk, "content", "") or ""
                if token:
                    yield f"event: delta\ndata: {json.dumps({'text': token}, ensure_ascii=False)}\n\n"
            yield 'event: done\ndata: {"done": true}\n\n'
            return
        except Exception:
            log.warning("Ghost stream LLM failed, falling back to structured placeholder", exc_info=True)

    # Deterministic anti-hallucination streaming fallback
    topic = payload.heading.strip() or "本节核心议题"
    fallback_text = (
        f"围绕“{topic}”，建议先明确目标与适用范围，再补充关键依据。"
        "当前尚需核实 [待补充: 关键事实与数据来源]，并确认 [待补充: 实施步骤与验证标准]。"
        "请配置 API Key 以启用模型续写；当前内容为本地规则建议。"
    )
    step = 10
    for i in range(0, len(fallback_text), step):
        yield f"event: delta\ndata: {json.dumps({'text': fallback_text[i : i + step]}, ensure_ascii=False)}\n\n"
    yield 'event: done\ndata: {"done": true}\n\n'


def compute_figure_numbers(blocks: list[dict]) -> dict[str, str]:
    """Auto-assign '图 X-Y' numbering based on H1 chapters and figure blocks (chart/image)."""
    chapter = 1
    fig_in_chapter = 0
    seen_h1 = False
    mapping: dict[str, str] = {}
    for blk in blocks:
        if blk.get("type") == "heading" and int(blk.get("level") or 2) == 1:
            if seen_h1:
                chapter += 1
            seen_h1 = True
            fig_in_chapter = 0
        elif blk.get("type") in {"chart", "image"}:
            fig_in_chapter += 1
            mapping[blk["id"]] = f"图 {chapter}-{fig_in_chapter}"
    return mapping


def _asset_local_path(doc_id: str, url: str) -> Path | None:
    if not url or "/api/editor/assets/" not in url:
        return None
    fname = url.rstrip("/").split("/")[-1]
    safe = re.sub(r"[^a-zA-Z0-9._-]", "", fname)
    p = assets_dir(doc_id) / safe
    return p if p.is_file() else None


def export_markdown(doc_id: str) -> str:
    doc = get_document(doc_id)
    blocks = doc.get("blocks", [])
    fig_nums = compute_figure_numbers(blocks)
    lines = [f"# {doc.get('title', '共创文档')}", ""]
    for blk in blocks:
        btype = blk.get("type")
        if btype == "heading":
            lvl = max(1, min(4, int(blk.get("level") or 2)))
            lines.append(f"{'#' * lvl} {blk.get('content', '').strip()}")
            lines.append("")
        elif btype == "paragraph":
            txt = (blk.get("content") or "").strip()
            if txt:
                lines.append(txt)
                lines.append("")
        elif btype == "list":
            items = [ln.strip() for ln in (blk.get("content") or "").splitlines() if ln.strip()]
            ordered = blk.get("list_style") == "ordered"
            for i, it in enumerate(items, 1):
                lines.append(f"{i}. {it}" if ordered else f"- {it}")
            if items:
                lines.append("")
        elif btype == "quote":
            for ln in (blk.get("content") or "").splitlines():
                if ln.strip():
                    lines.append(f"> {ln.strip()}")
            lines.append("")
        elif btype == "callout":
            tone = {"info": "NOTE", "tip": "TIP", "warn": "WARNING"}.get(blk.get("callout_tone", "info"), "NOTE")
            lines.append(f"> [!{tone}]")
            for ln in (blk.get("content") or "").splitlines():
                lines.append(f"> {ln}")
            lines.append("")
        elif btype == "code":
            lines.append("```")
            lines.append((blk.get("content") or "").rstrip())
            lines.append("```")
            lines.append("")
        elif btype == "divider":
            lines.append("---")
            lines.append("")
        elif btype == "table":
            td = blk.get("table_data") or {}
            headers = td.get("headers") or []
            rows = td.get("rows") or []
            if headers:
                lines.append("| " + " | ".join(str(h) for h in headers) + " |")
                lines.append("| " + " | ".join("---" for _ in headers) + " |")
                for row in rows:
                    padded = [str(row[i]) if i < len(row) else "" for i in range(len(headers))]
                    lines.append("| " + " | ".join(padded) + " |")
                if blk.get("caption"):
                    lines.append(f"\n*表：{blk['caption']}*")
                lines.append("")
        elif btype in {"chart", "image"}:
            url = blk.get("chart_url") if btype == "chart" else blk.get("image_url")
            fig_tag = fig_nums.get(blk["id"], "图")
            cap = blk.get("caption") or (blk.get("chart_style") or {}).get("title") or "数据图表"
            if url:
                lines.append(f"![{fig_tag} {cap}]({url})")
            lines.append(f"*{fig_tag} {cap}*")
            lines.append("")
    return "\n".join(lines).strip() + "\n"


def export_docx(doc_id: str) -> bytes:
    from docx import Document as DocxDocument
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.oxml.ns import qn
    from docx.shared import Inches, Pt, RGBColor

    def _apply_simsun(font_obj, size_pt: float | None = None):
        font_obj.name = "宋体"
        if size_pt is not None:
            font_obj.size = Pt(size_pt)
        rpr = font_obj._element.get_or_add_rPr()
        rfonts = rpr.find(qn("w:rFonts"))
        if rfonts is None:
            from docx.oxml import OxmlElement

            rfonts = OxmlElement("w:rFonts")
            rpr.insert(0, rfonts)
        for attr in ("w:ascii", "w:hAnsi", "w:eastAsia", "w:cs"):
            rfonts.set(qn(attr), "宋体")

    doc = get_document(doc_id)
    blocks = doc.get("blocks", [])
    fig_nums = compute_figure_numbers(blocks)
    word = DocxDocument()

    # Configure default styles to 宋体 (SimSun) so exported Word docs render consistently
    style_sizes = {
        "Normal": 10.5,
        "Title": 18,
        "Heading 1": 16,
        "Heading 2": 14,
        "Heading 3": 12,
        "Heading 4": 11,
        "List Bullet": 10.5,
        "List Number": 10.5,
    }
    for sname, sz in style_sizes.items():
        if sname in word.styles:
            st = word.styles[sname]
            _apply_simsun(st.font, sz)
            if sname == "Normal":
                st.font.color.rgb = RGBColor(0x1E, 0x29, 0x3B)

    word.add_heading(doc.get("title", "共创文档"), level=0)

    for blk in blocks:
        btype = blk.get("type")
        if btype == "heading":
            lvl = max(1, min(4, int(blk.get("level") or 2)))
            word.add_heading(blk.get("content", "").strip(), level=lvl)
        elif btype in {"paragraph", "quote", "callout", "code"}:
            txt = (blk.get("content") or "").strip()
            if txt:
                prefix = "【提示】" if btype == "callout" else ("「引用」" if btype == "quote" else "")
                word.add_paragraph(prefix + txt)
        elif btype == "list":
            items = [ln.strip() for ln in (blk.get("content") or "").splitlines() if ln.strip()]
            style = "List Number" if blk.get("list_style") == "ordered" else "List Bullet"
            for it in items:
                word.add_paragraph(it, style=style)
        elif btype == "divider":
            word.add_paragraph("────────────────────────────")
        elif btype == "table":
            td = blk.get("table_data") or {}
            headers = td.get("headers") or []
            rows = td.get("rows") or []
            if headers:
                tbl = word.add_table(rows=1 + len(rows), cols=len(headers))
                tbl.style = "Table Grid"
                for c_idx, h in enumerate(headers):
                    tbl.rows[0].cells[c_idx].text = str(h)
                for r_idx, row in enumerate(rows, start=1):
                    for c_idx in range(len(headers)):
                        tbl.rows[r_idx].cells[c_idx].text = str(row[c_idx]) if c_idx < len(row) else ""
                if blk.get("caption"):
                    p = word.add_paragraph(f"表：{blk['caption']}")
                    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        elif btype in {"chart", "image"}:
            url = blk.get("chart_url") if btype == "chart" else blk.get("image_url")
            local_img = _asset_local_path(doc_id, url or "")
            if local_img:
                width_in = {"full": 6.0, "wide": 5.2, "center": 4.2}.get(blk.get("width", "wide"), 5.2)
                pic_p = word.add_paragraph()
                pic_p.alignment = WD_ALIGN_PARAGRAPH.CENTER
                pic_p.add_run().add_picture(str(local_img), width=Inches(width_in))
            fig_tag = fig_nums.get(blk["id"], "图")
            cap = blk.get("caption") or (blk.get("chart_style") or {}).get("title") or "数据图表"
            cap_p = word.add_paragraph(f"{fig_tag} {cap}")
            cap_p.alignment = WD_ALIGN_PARAGRAPH.CENTER

    # Ensure every run in body paragraphs and tables explicitly binds 宋体
    for p in word.paragraphs:
        for run in p.runs:
            _apply_simsun(run.font)
    for tbl in word.tables:
        for row in tbl.rows:
            for cell in row.cells:
                for p in cell.paragraphs:
                    for run in p.runs:
                        _apply_simsun(run.font, 10)

    buf = io.BytesIO()
    word.save(buf)
    return buf.getvalue()


def export_pdf(doc_id: str) -> bytes:
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import cm
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.platypus import (
        Image as RLImage,
    )
    from reportlab.platypus import (
        Paragraph,
        SimpleDocTemplate,
        Spacer,
        Table,
        TableStyle,
    )

    doc = get_document(doc_id)
    blocks = doc.get("blocks", [])
    fig_nums = compute_figure_numbers(blocks)

    font_name = "Helvetica"
    font_path = fonts.cjk_font()
    if font_path:
        try:
            pdfmetrics.registerFont(TTFont("EditorCJK", str(font_path), subfontIndex=0))
            font_name = "EditorCJK"
        except Exception:
            log.debug("PDF CJK font registration fallback", exc_info=True)

    buf = io.BytesIO()
    pdf = SimpleDocTemplate(buf, pagesize=A4, leftMargin=2 * cm, rightMargin=2 * cm, topMargin=2 * cm, bottomMargin=2 * cm)

    def _esc(s: str) -> str:
        return (s or "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")

    s_title = ParagraphStyle("Title", fontName=font_name, fontSize=18, leading=24, spaceAfter=14, textColor=colors.HexColor("#0f172a"))
    s_h1 = ParagraphStyle("H1", fontName=font_name, fontSize=14, leading=20, spaceBefore=12, spaceAfter=6, textColor=colors.HexColor("#0f172a"))
    s_h2 = ParagraphStyle("H2", fontName=font_name, fontSize=12, leading=17, spaceBefore=10, spaceAfter=4, textColor=colors.HexColor("#1e293b"))
    s_body = ParagraphStyle("Body", fontName=font_name, fontSize=10.2, leading=16, spaceAfter=8, textColor=colors.HexColor("#334155"))
    s_cap = ParagraphStyle("Cap", fontName=font_name, fontSize=9, leading=13, alignment=1, spaceAfter=10, textColor=colors.HexColor("#64748b"))

    story = [Paragraph(_esc(doc.get("title", "共创文档")), s_title)]
    for blk in blocks:
        btype = blk.get("type")
        if btype == "heading":
            lvl = int(blk.get("level") or 2)
            story.append(Paragraph(_esc(blk.get("content", "")), s_h1 if lvl == 1 else s_h2))
        elif btype in {"paragraph", "quote", "callout", "code"}:
            txt = (blk.get("content") or "").strip()
            if txt:
                story.append(Paragraph(_esc(txt).replace("\n", "<br/>"), s_body))
        elif btype == "list":
            items = [ln.strip() for ln in (blk.get("content") or "").splitlines() if ln.strip()]
            ordered = blk.get("list_style") == "ordered"
            for i, it in enumerate(items, 1):
                mark = f"{i}. " if ordered else "• "
                story.append(Paragraph(_esc(mark + it), s_body))
        elif btype == "divider":
            story.append(Spacer(1, 8))
        elif btype == "table":
            td = blk.get("table_data") or {}
            headers = td.get("headers") or []
            rows = td.get("rows") or []
            if headers:
                data_matrix = [[_esc(str(h)) for h in headers]] + [
                    [_esc(str(r[i])) if i < len(r) else "" for i in range(len(headers))]
                    for r in rows
                ]
                tbl = Table(data_matrix, repeatRows=1)
                tbl.setStyle(
                    TableStyle(
                        [
                            ("FONTNAME", (0, 0), (-1, -1), font_name),
                            ("FONTSIZE", (0, 0), (-1, -1), 9),
                            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e2e8f0")),
                            ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#cbd5e1")),
                            ("PADDING", (0, 0), (-1, -1), 5),
                        ]
                    )
                )
                story.append(tbl)
                story.append(Spacer(1, 8))
        elif btype in {"chart", "image"}:
            url = blk.get("chart_url") if btype == "chart" else blk.get("image_url")
            local_img = _asset_local_path(doc_id, url or "")
            if local_img:
                story.append(RLImage(str(local_img), width=14 * cm, height=8.1 * cm))
            fig_tag = fig_nums.get(blk["id"], "图")
            cap = blk.get("caption") or (blk.get("chart_style") or {}).get("title") or "数据图表"
            story.append(Paragraph(_esc(f"{fig_tag} {cap}"), s_cap))

    pdf.build(story)
    return buf.getvalue()
