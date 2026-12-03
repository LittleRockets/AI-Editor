"""Lightweight Draw.io Skill engine: IR generation, deterministic anti-overlap layout,
standard <mxfile> .drawio XML compilation, offline SVG rendering, and JSON persistence.

Zero Electron / draw.io Desktop CLI dependencies — 100% portable pure Python.
"""

from __future__ import annotations

import ast
import html
import json
import logging
import os
import re
import threading
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

from app import llm as ai_json, drawio_xml
from app.common import now, uid
from app.knowledge import deepseek_client

log = logging.getLogger(__name__)
_LOCK = threading.Lock()

SKILL_PATH = Path(__file__).with_name("diagram_skills") / "drawio-skill" / "SKILL.md"

DiagramType = Literal[
    "auto",
    "architecture",
    "flowchart",
    "sequence",
    "class",
    "erd",
    "swimlane",
    "hardware",
]
NodeKind = Literal["primary", "service", "data", "decision", "external", "danger"]
ThemeName = Literal["navy", "medical", "slate", "warm"]

THEMES: dict[str, dict[str, dict[str, str]]] = {
    "navy": {
        "group": {"fill": "#F1F5F9", "stroke": "#94A3B8", "font": "#1E293B"},
        "primary": {"fill": "#182E48", "stroke": "#0F172A", "font": "#FFFFFF"},
        "service": {"fill": "#E0F2FE", "stroke": "#0284C7", "font": "#0C4A6E"},
        "data": {"fill": "#ECFDF5", "stroke": "#059669", "font": "#064E3B"},
        "decision": {"fill": "#FEF3C7", "stroke": "#D97706", "font": "#78350F"},
        "external": {"fill": "#F3E8FF", "stroke": "#7C3AED", "font": "#4C1D95"},
        "danger": {"fill": "#FFE4E6", "stroke": "#E11D48", "font": "#881337"},
        "edge": {"stroke": "#475569", "font": "#334155"},
    },
    "medical": {
        "group": {"fill": "#F0FDFA", "stroke": "#5EEAD4", "font": "#134E4A"},
        "primary": {"fill": "#087E8B", "stroke": "#0F766E", "font": "#FFFFFF"},
        "service": {"fill": "#E0F2FE", "stroke": "#0EA5E9", "font": "#0369A1"},
        "data": {"fill": "#EEF2FF", "stroke": "#6366F1", "font": "#312E81"},
        "decision": {"fill": "#FEF9C3", "stroke": "#CA8A04", "font": "#713F12"},
        "external": {"fill": "#F1F5F9", "stroke": "#64748B", "font": "#334155"},
        "danger": {"fill": "#FEE2E2", "stroke": "#DC2626", "font": "#7F1D1D"},
        "edge": {"stroke": "#0F766E", "font": "#134E4A"},
    },
    "slate": {
        "group": {"fill": "#F8FAFC", "stroke": "#CBD5E1", "font": "#334155"},
        "primary": {"fill": "#334155", "stroke": "#0F172A", "font": "#FFFFFF"},
        "service": {"fill": "#FFFFFF", "stroke": "#64748B", "font": "#1E293B"},
        "data": {"fill": "#F1F5F9", "stroke": "#475569", "font": "#0F172A"},
        "decision": {"fill": "#FEF3C7", "stroke": "#D97706", "font": "#78350F"},
        "external": {"fill": "#E2E8F0", "stroke": "#475569", "font": "#1E293B"},
        "danger": {"fill": "#FFE4E6", "stroke": "#E11D48", "font": "#881337"},
        "edge": {"stroke": "#475569", "font": "#334155"},
    },
    "warm": {
        "group": {"fill": "#FFFBEB", "stroke": "#FCD34D", "font": "#78350F"},
        "primary": {"fill": "#B45309", "stroke": "#78350F", "font": "#FFFFFF"},
        "service": {"fill": "#FFEDD5", "stroke": "#EA580C", "font": "#7C2D12"},
        "data": {"fill": "#ECFDF5", "stroke": "#059669", "font": "#064E3B"},
        "decision": {"fill": "#FEF3C7", "stroke": "#D97706", "font": "#78350F"},
        "external": {"fill": "#F3E8FF", "stroke": "#9333EA", "font": "#581C87"},
        "danger": {"fill": "#FFE4E6", "stroke": "#E11D48", "font": "#881337"},
        "edge": {"stroke": "#92400E", "font": "#78350F"},
    },
}


class DiagramGroup(BaseModel):
    model_config = {"extra": "ignore"}
    id: str = Field(min_length=1, max_length=40)
    label: str = Field(min_length=1, max_length=40)
    layer: int = Field(default=0, ge=0, le=12)


class DiagramNode(BaseModel):
    model_config = {"extra": "ignore"}
    id: str = Field(min_length=1, max_length=40)
    label: str = Field(min_length=1, max_length=40)
    sublabel: str = Field(default="", max_length=50)
    group_id: str = Field(default="", max_length=40)
    kind: NodeKind = "service"


class DiagramEdge(BaseModel):
    model_config = {"extra": "ignore"}
    source: str = Field(min_length=1, max_length=40)
    target: str = Field(min_length=1, max_length=40)
    label: str = Field(default="", max_length=30)
    dashed: bool = False


class DiagramIR(BaseModel):
    model_config = {"extra": "ignore"}
    title: str = Field(default="系统架构图", max_length=80)
    diagram_type: Literal[
        "architecture", "flowchart", "sequence", "class", "erd", "swimlane", "hardware"
    ] = "architecture"
    direction: Literal["TB", "LR"] = "TB"
    theme: ThemeName = "navy"
    groups: list[DiagramGroup] = Field(default_factory=list, max_length=8)
    nodes: list[DiagramNode] = Field(default_factory=list, max_length=32)
    edges: list[DiagramEdge] = Field(default_factory=list, max_length=60)


class DiagramGenerateRequest(BaseModel):
    model_config = {"extra": "ignore"}
    prompt: str = Field(default="", max_length=12000)
    code: str = Field(default="", max_length=25000)
    diagram_type: DiagramType = "auto"
    theme: ThemeName = "navy"
    title: str = Field(default="", max_length=80)
    source_module: str = Field(default="studio", max_length=40)


class DiagramRefineRequest(BaseModel):
    model_config = {"extra": "ignore"}
    instruction: str = Field(min_length=2, max_length=4000)
    theme: ThemeName | None = None
    expected_revision: str | None = None


class DiagramUpdateRequest(BaseModel):
    model_config = {"extra": "ignore"}
    title: str | None = Field(default=None, max_length=80)
    xml: str | None = Field(default=None, max_length=500000)
    svg: str | None = Field(default=None, max_length=500000)
    expected_revision: str | None = None


class DiagramConflict(Exception):
    pass


def _diagrams_dir() -> Path:
    root = Path(
        os.getenv("AI_EDITOR_DATA_DIR")
        or (Path(__file__).resolve().parents[1] / "data")
    )
    d = root / "diagrams"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _safe_id(identifier: str) -> str:
    clean = re.sub(r"[^a-zA-Z0-9_-]", "", str(identifier or ""))
    if not clean:
        raise ValueError("无效的图纸 ID")
    return clean


def _sanitize_ir(ir: DiagramIR) -> DiagramIR:
    """Self-check & auto-fix IR: deduplicate IDs, ensure valid group & edge references."""
    seen_groups: dict[str, DiagramGroup] = {}
    for g in ir.groups:
        gid = re.sub(r"[^a-zA-Z0-9_-]", "_", g.id) or f"g_{len(seen_groups) + 1}"
        if gid not in seen_groups:
            seen_groups[gid] = DiagramGroup(id=gid, label=g.label[:32], layer=g.layer)
    if not seen_groups:
        seen_groups["g_main"] = DiagramGroup(id="g_main", label="核心模块", layer=0)

    default_gid = next(iter(seen_groups))
    seen_nodes: dict[str, DiagramNode] = {}
    for n in ir.nodes:
        nid = re.sub(r"[^a-zA-Z0-9_-]", "_", n.id) or f"n_{len(seen_nodes) + 1}"
        gid = re.sub(r"[^a-zA-Z0-9_-]", "_", n.group_id) if n.group_id else default_gid
        if gid not in seen_groups:
            gid = default_gid
        if nid not in seen_nodes:
            seen_nodes[nid] = DiagramNode(
                id=nid,
                label=n.label.strip()[:36] or nid,
                sublabel=n.sublabel.strip()[:44],
                group_id=gid,
                kind=n.kind,
            )

    if not seen_nodes:
        seen_nodes["n_1"] = DiagramNode(
            id="n_1",
            label=ir.title[:24] or "核心节点",
            group_id=default_gid,
            kind="primary",
        )

    valid_edges: list[DiagramEdge] = []
    seen_edge_keys: set[tuple[str, str, str]] = set()
    for e in ir.edges:
        src = re.sub(r"[^a-zA-Z0-9_-]", "_", e.source)
        tgt = re.sub(r"[^a-zA-Z0-9_-]", "_", e.target)
        if src in seen_nodes and tgt in seen_nodes and src != tgt:
            key = (src, tgt, e.label[:24])
            if key not in seen_edge_keys:
                seen_edge_keys.add(key)
                valid_edges.append(
                    DiagramEdge(
                        source=src,
                        target=tgt,
                        label=e.label.strip()[:24],
                        dashed=e.dashed,
                    )
                )

    return DiagramIR(
        title=ir.title.strip()[:80] or "系统架构图",
        diagram_type=ir.diagram_type,
        direction=ir.direction,
        theme=ir.theme,
        groups=sorted(seen_groups.values(), key=lambda g: g.layer),
        nodes=list(seen_nodes.values()),
        edges=valid_edges,
    )


def _compute_layout(ir: DiagramIR) -> tuple[dict[str, dict], dict[str, dict], int, int]:
    """Deterministic anti-overlap layered grid layout for groups and nodes."""
    node_w, node_h = 188, 66
    pad_x, pad_y = 28, 44
    gap_x, gap_y = 34, 30
    group_gap = 44
    margin = 36

    by_group: dict[str, list[DiagramNode]] = {g.id: [] for g in ir.groups}
    for n in ir.nodes:
        by_group.setdefault(n.group_id, []).append(n)

    non_empty_groups = [g for g in ir.groups if by_group.get(g.id)]
    if not non_empty_groups:
        non_empty_groups = ir.groups[:1]

    group_boxes: dict[str, dict] = {}
    node_boxes: dict[str, dict] = {}

    if ir.direction == "LR":
        # Left-to-right columns per group
        cur_x = margin
        max_h = 240
        for g in non_empty_groups:
            gnodes = by_group.get(g.id, [])
            cols = 1 if len(gnodes) <= 4 else 2
            rows = max(1, (len(gnodes) + cols - 1) // cols)
            gw = pad_x * 2 + cols * node_w + (cols - 1) * gap_x
            gh = pad_y + 22 + rows * node_h + (rows - 1) * gap_y
            group_boxes[g.id] = {
                "x": cur_x,
                "y": margin + 44,
                "w": gw,
                "h": gh,
                "label": g.label,
            }
            for idx, n in enumerate(gnodes):
                r, c = divmod(idx, cols)
                nx = cur_x + pad_x + c * (node_w + gap_x)
                ny = margin + 44 + pad_y + r * (node_h + gap_y)
                node_boxes[n.id] = {
                    "x": nx,
                    "y": ny,
                    "w": node_w,
                    "h": node_h,
                    "node": n,
                }
            cur_x += gw + group_gap
            max_h = max(max_h, gh)
        total_w = max(780, cur_x - group_gap + margin)
        total_h = margin + 44 + max_h + margin
    else:
        # Top-to-bottom horizontal swimlane/layer bands per group
        # First compute max row width so all layers align nicely
        max_cols = max(
            (min(4, max(1, len(by_group.get(g.id, [])))) for g in non_empty_groups),
            default=2,
        )
        band_w = pad_x * 2 + max_cols * node_w + (max_cols - 1) * gap_x
        cur_y = margin + 48
        for g in non_empty_groups:
            gnodes = by_group.get(g.id, [])
            cols = min(4, max(1, len(gnodes)))
            rows = max(1, (len(gnodes) + cols - 1) // cols)
            gh = pad_y + 20 + rows * node_h + (rows - 1) * gap_y
            group_boxes[g.id] = {
                "x": margin,
                "y": cur_y,
                "w": band_w,
                "h": gh,
                "label": g.label,
            }
            for idx, n in enumerate(gnodes):
                r, c = divmod(idx, cols)
                # Center nodes horizontally within the row
                row_count = min(cols, len(gnodes) - r * cols)
                row_total_w = row_count * node_w + (row_count - 1) * gap_x
                start_x = margin + (band_w - row_total_w) // 2
                nx = start_x + c * (node_w + gap_x)
                ny = cur_y + pad_y + r * (node_h + gap_y)
                node_boxes[n.id] = {
                    "x": nx,
                    "y": ny,
                    "w": node_w,
                    "h": node_h,
                    "node": n,
                }
            cur_y += gh + group_gap
        total_w = max(780, band_w + margin * 2)
        total_h = max(420, cur_y - group_gap + margin)

    return group_boxes, node_boxes, int(total_w), int(total_h)


def compile_ir_to_drawio_xml(ir: DiagramIR) -> str:
    """Compile DiagramIR into valid, standards-compliant <mxfile> .drawio XML."""
    clean = _sanitize_ir(ir)
    palette = THEMES.get(clean.theme, THEMES["navy"])
    group_boxes, node_boxes, total_w, total_h = _compute_layout(clean)

    mxfile = ET.Element(
        "mxfile",
        host="AI-Editor",
        modified=now().isoformat(),
        agent="AI-Editor Draw.io Skill",
        version="24.0.0",
        type="device",
    )
    diagram = ET.SubElement(mxfile, "diagram", id="page_1", name=clean.title[:40])
    model = ET.SubElement(
        diagram,
        "mxGraphModel",
        dx="1200",
        dy="800",
        grid="1",
        gridSize="10",
        guides="1",
        tooltips="1",
        connect="1",
        arrows="1",
        fold="1",
        page="1",
        pageScale="1",
        pageWidth=str(total_w),
        pageHeight=str(total_h),
        math="0",
        shadow="0",
    )
    root = ET.SubElement(model, "root")
    ET.SubElement(root, "mxCell", id="0")
    ET.SubElement(root, "mxCell", id="1", parent="0")

    # Title banner cell
    title_cell = ET.SubElement(
        root,
        "mxCell",
        id="title_banner",
        value=clean.title,
        style="text;html=1;align=left;verticalAlign=middle;resizable=0;points=[];autosize=1;strokeColor=none;fillColor=none;fontSize=18;fontStyle=1;fontColor=#0F172A;fontFamily=Microsoft YaHei;",
        vertex="1",
        parent="1",
    )
    ET.SubElement(
        title_cell,
        "mxGeometry",
        x="36",
        y="16",
        width=str(max(300, total_w - 72)),
        height="34",
        **{"as": "geometry"},
    )

    # Group containers
    g_pal = palette["group"]
    for gid, gb in group_boxes.items():
        g_style = (
            f"rounded=1;whiteSpace=wrap;html=1;arcSize=8;container=1;collapsible=0;"
            f"fillColor={g_pal['fill']};strokeColor={g_pal['stroke']};strokeWidth=1.4;dashed=1;"
            f"verticalAlign=top;align=left;spacingLeft=12;spacingTop=6;fontSize=12;fontStyle=1;"
            f"fontColor={g_pal['font']};fontFamily=Microsoft YaHei;"
        )
        gcell = ET.SubElement(
            root,
            "mxCell",
            id=f"grp_{gid}",
            value=gb["label"],
            style=g_style,
            vertex="1",
            parent="1",
        )
        ET.SubElement(
            gcell,
            "mxGeometry",
            x=str(gb["x"]),
            y=str(gb["y"]),
            width=str(gb["w"]),
            height=str(gb["h"]),
            **{"as": "geometry"},
        )

    # Nodes
    for nid, nb in node_boxes.items():
        node: DiagramNode = nb["node"]
        npal = palette.get(node.kind, palette["service"])
        label_html = f"<b>{html.escape(node.label)}</b>"
        if node.sublabel:
            label_html += f"<br/><font style='font-size:10px;'>{html.escape(node.sublabel)}</font>"

        if node.kind == "decision":
            shape_prefix = "rhombus;whiteSpace=wrap;html=1;"
        elif node.kind == "data":
            shape_prefix = "shape=cylinder3;whiteSpace=wrap;html=1;boundedLbl=1;backgroundOutline=1;size=10;"
        else:
            shape_prefix = "rounded=1;whiteSpace=wrap;html=1;arcSize=12;"

        n_style = (
            f"{shape_prefix}fillColor={npal['fill']};strokeColor={npal['stroke']};strokeWidth=1.6;"
            f"fontColor={npal['font']};fontSize=12;fontFamily=Microsoft YaHei;"
        )
        ncell = ET.SubElement(
            root,
            "mxCell",
            id=f"node_{nid}",
            value=label_html,
            style=n_style,
            vertex="1",
            parent="1",
        )
        ET.SubElement(
            ncell,
            "mxGeometry",
            x=str(nb["x"]),
            y=str(nb["y"]),
            width=str(nb["w"]),
            height=str(nb["h"]),
            **{"as": "geometry"},
        )

    # Edges
    epal = palette["edge"]
    for idx, edge in enumerate(clean.edges, 1):
        dash = "dashed=1;dashPattern=6 4;" if edge.dashed else ""
        e_style = (
            f"edgeStyle=orthogonalEdgeStyle;rounded=1;orthogonalLoop=1;jettySize=auto;html=1;"
            f"endArrow=classic;endFill=1;strokeWidth=1.5;strokeColor={epal['stroke']};"
            f"fontColor={epal['font']};fontSize=10;fontFamily=Microsoft YaHei;labelBackgroundColor=#FFFFFF;{dash}"
        )
        ecell = ET.SubElement(
            root,
            "mxCell",
            id=f"edge_{idx}",
            value=edge.label,
            style=e_style,
            edge="1",
            parent="1",
            source=f"node_{edge.source}",
            target=f"node_{edge.target}",
        )
        ET.SubElement(ecell, "mxGeometry", relative="1", **{"as": "geometry"})

    return ET.tostring(mxfile, encoding="unicode")


def compile_ir_to_svg(ir: DiagramIR) -> str:
    """Compile DiagramIR into a crisp, offline-viewable standalone SVG diagram."""
    clean = _sanitize_ir(ir)
    palette = THEMES.get(clean.theme, THEMES["navy"])
    group_boxes, node_boxes, total_w, total_h = _compute_layout(clean)

    epal = palette["edge"]
    gpal = palette["group"]
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {total_w} {total_h}" width="{total_w}" height="{total_h}" style="background:#FFFFFF;font-family:\'Microsoft YaHei\',\'Noto Sans CJK SC\',sans-serif;">',
        f'<defs><marker id="arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M 0 1 L 10 5 L 0 9 z" fill="{epal["stroke"]}"/></marker></defs>',
        f'<rect x="0" y="0" width="{total_w}" height="{total_h}" fill="#FFFFFF"/>',
        f'<text x="36" y="42" font-size="18" font-weight="700" fill="#0F172A">{html.escape(clean.title)}</text>',
    ]

    # Groups
    for gb in group_boxes.values():
        parts.append(
            f'<rect x="{gb["x"]}" y="{gb["y"]}" width="{gb["w"]}" height="{gb["h"]}" rx="10" '
            f'fill="{gpal["fill"]}" stroke="{gpal["stroke"]}" stroke-width="1.4" stroke-dasharray="6 4"/>'
            f'<text x="{gb["x"] + 14}" y="{gb["y"] + 24}" font-size="12" font-weight="700" fill="{gpal["font"]}">{html.escape(gb["label"])}</text>'
        )

    # Edges (drawn beneath nodes for clean visual hierarchy)
    for edge in clean.edges:
        sb = node_boxes.get(edge.source)
        tb = node_boxes.get(edge.target)
        if not sb or not tb:
            continue
        sx, sy = sb["x"] + sb["w"] / 2, sb["y"] + sb["h"] / 2
        tx, ty = tb["x"] + tb["w"] / 2, tb["y"] + tb["h"] / 2
        dx, dy = tx - sx, ty - sy
        if abs(dy) >= abs(dx):
            p1x, p1y = sx, sb["y"] + sb["h"] if dy > 0 else sb["y"]
            p2x, p2y = tx, tb["y"] if dy > 0 else tb["y"] + tb["h"]
            mid_y = (p1y + p2y) / 2
            path_d = f"M {p1x:.1f} {p1y:.1f} L {p1x:.1f} {mid_y:.1f} L {p2x:.1f} {mid_y:.1f} L {p2x:.1f} {p2y:.1f}"
            lx, ly = (p1x + p2x) / 2, mid_y - 6
        else:
            p1x, p1y = (sb["x"] + sb["w"] if dx > 0 else sb["x"]), sy
            p2x, p2y = (tb["x"] if dx > 0 else tb["x"] + tb["w"]), ty
            mid_x = (p1x + p2x) / 2
            path_d = f"M {p1x:.1f} {p1y:.1f} L {mid_x:.1f} {p1y:.1f} L {mid_x:.1f} {p2y:.1f} L {p2x:.1f} {p2y:.1f}"
            lx, ly = mid_x, (p1y + p2y) / 2 - 6
        dash = ' stroke-dasharray="6 4"' if edge.dashed else ""
        parts.append(
            f'<path d="{path_d}" fill="none" stroke="{epal["stroke"]}" stroke-width="1.6"{dash} marker-end="url(#arrow)"/>'
        )
        if edge.label:
            lbl = html.escape(edge.label)
            bw = max(40, len(edge.label) * 11 + 12)
            parts.append(
                f'<rect x="{lx - bw / 2:.1f}" y="{ly - 11:.1f}" width="{bw}" height="18" rx="4" fill="#FFFFFF" fill-opacity="0.92"/>'
                f'<text x="{lx:.1f}" y="{ly + 2:.1f}" text-anchor="middle" font-size="10.5" fill="{epal["font"]}">{lbl}</text>'
            )

    # Nodes
    for nb in node_boxes.values():
        node: DiagramNode = nb["node"]
        npal = palette.get(node.kind, palette["service"])
        x, y, w, h = nb["x"], nb["y"], nb["w"], nb["h"]
        cx, cy = x + w / 2, y + h / 2
        if node.kind == "decision":
            pts = f"{cx},{y} {x + w},{cy} {cx},{y + h} {x},{cy}"
            parts.append(
                f'<polygon points="{pts}" fill="{npal["fill"]}" stroke="{npal["stroke"]}" stroke-width="1.6"/>'
            )
        elif node.kind == "data":
            parts.append(
                f'<rect x="{x}" y="{y + 8}" width="{w}" height="{h - 16}" rx="6" fill="{npal["fill"]}" stroke="{npal["stroke"]}" stroke-width="1.6"/>'
                f'<ellipse cx="{cx}" cy="{y + 8}" rx="{w / 2}" ry="8" fill="{npal["fill"]}" stroke="{npal["stroke"]}" stroke-width="1.6"/>'
            )
        else:
            parts.append(
                f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="10" fill="{npal["fill"]}" stroke="{npal["stroke"]}" stroke-width="1.6"/>'
            )
        if node.sublabel:
            parts.append(
                f'<text x="{cx}" y="{cy - 4}" text-anchor="middle" font-size="12.5" font-weight="700" fill="{npal["font"]}">{html.escape(node.label[:18])}</text>'
                f'<text x="{cx}" y="{cy + 14}" text-anchor="middle" font-size="10" fill="{npal["font"]}" opacity="0.88">{html.escape(node.sublabel[:24])}</text>'
            )
        else:
            parts.append(
                f'<text x="{cx}" y="{cy + 5}" text-anchor="middle" font-size="12.5" font-weight="700" fill="{npal["font"]}">{html.escape(node.label[:18])}</text>'
            )

    parts.append("</svg>")
    return "\n".join(parts)


def _deterministic_ir(req: DiagramGenerateRequest) -> DiagramIR:
    """Smart offline fallback parser for Python code, SQL, or natural-language workflow descriptions."""
    code = req.code.strip()
    prompt = req.prompt.strip()
    dtype = req.diagram_type if req.diagram_type != "auto" else "architecture"

    # 1. Python AST code analysis
    if code:
        try:
            tree = ast.parse(code)
            classes = [n for n in tree.body if isinstance(n, ast.ClassDef)]
            funcs = [
                n
                for n in tree.body
                if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
            ]
            imports = []
            for n in tree.body:
                if isinstance(n, ast.Import):
                    imports.extend(alias.name.split(".")[0] for alias in n.names)
                elif isinstance(n, ast.ImportFrom) and n.module:
                    imports.append(n.module.split(".")[0])
            imports = list(dict.fromkeys(imports))[:5]

            groups = [
                DiagramGroup(id="g_ext", label="外部依赖 / 模块导入", layer=0),
                DiagramGroup(id="g_core", label="核心类与业务函数", layer=1),
            ]
            nodes: list[DiagramNode] = []
            edges: list[DiagramEdge] = []
            for i, imp in enumerate(imports, 1):
                nodes.append(
                    DiagramNode(
                        id=f"imp_{i}",
                        label=imp,
                        sublabel="依赖模块",
                        group_id="g_ext",
                        kind="external",
                    )
                )
            for i, cls in enumerate(classes[:6], 1):
                methods = [
                    m.name
                    for m in cls.body
                    if isinstance(m, (ast.FunctionDef, ast.AsyncFunctionDef))
                ]
                nodes.append(
                    DiagramNode(
                        id=f"cls_{i}",
                        label=cls.name,
                        sublabel=f"{len(methods)} 个方法",
                        group_id="g_core",
                        kind="primary",
                    )
                )
                if imports:
                    edges.append(
                        DiagramEdge(source="imp_1", target=f"cls_{i}", label="依赖")
                    )
            for i, fn in enumerate(funcs[:8], 1):
                nodes.append(
                    DiagramNode(
                        id=f"fn_{i}",
                        label=fn.name,
                        sublabel=f"{len(fn.args.args)} 参数",
                        group_id="g_core",
                        kind="service",
                    )
                )
                if i > 1:
                    edges.append(
                        DiagramEdge(
                            source=f"fn_{i - 1}", target=f"fn_{i}", label="调用流"
                        )
                    )
            if nodes:
                return DiagramIR(
                    title=req.title or "代码模块与调用架构图",
                    diagram_type="class" if classes else "architecture",
                    direction="TB",
                    theme=req.theme,
                    groups=groups,
                    nodes=nodes,
                    edges=edges,
                )
        except SyntaxError:
            pass

    # 2. Natural-language / list / arrow-separated steps
    text = prompt or code or "输入需求 -> 方案分析 -> 架构设计 -> 评审落地"
    raw_steps = [
        re.sub(r"^[\d一二三四五六七八九十]+[、.．)\s]+|^[-*•]\s*", "", s).strip()
        for s in re.split(r"[\n;；。]|->|→|=>", text)
        if len(s.strip()) >= 2
    ][:10]
    if len(raw_steps) < 2:
        raw_steps = ["需求输入", "核心处理引擎", "数据/知识库层", "结果交付与输出"]

    groups = [
        DiagramGroup(id="g_in", label="输入与触发", layer=0),
        DiagramGroup(id="g_proc", label="核心处理流程", layer=1),
        DiagramGroup(id="g_out", label="输出与交付", layer=2),
    ]
    nodes = []
    edges = []
    for idx, step in enumerate(raw_steps):
        gid = (
            "g_in" if idx == 0 else ("g_out" if idx == len(raw_steps) - 1 else "g_proc")
        )
        kind: NodeKind = (
            "external"
            if idx == 0
            else ("primary" if idx == len(raw_steps) - 1 else "service")
        )
        if re.search(r"是否|判断|审核|校验|门禁", step):
            kind = "decision"
        elif re.search(r"风险|高危|漏洞|告警|异常", step):
            kind = "danger"
        elif re.search(r"数据库|存储|知识库|缓存|BOM", step, re.I):
            kind = "data"
        nodes.append(
            DiagramNode(
                id=f"n_{idx + 1}",
                label=step[:18],
                sublabel=step[18:38] if len(step) > 18 else "",
                group_id=gid,
                kind=kind,
            )
        )
        if idx > 0:
            edges.append(
                DiagramEdge(source=f"n_{idx}", target=f"n_{idx + 1}", label="流转")
            )

    return DiagramIR(
        title=req.title or (raw_steps[0][:16] + " 流程图"),
        diagram_type="flowchart" if dtype == "auto" else dtype,
        direction="LR" if len(nodes) <= 5 else "TB",
        theme=req.theme,
        groups=groups,
        nodes=nodes,
        edges=edges,
    )


def _generate_ir(req: DiagramGenerateRequest, client=None) -> DiagramIR:
    llm = client or deepseek_client()
    if llm is not None:
        try:
            if hasattr(llm, "model_copy"):
                llm = llm.model_copy(
                    update={"request_timeout": 45, "max_retries": 0, "max_tokens": 2600}
                )
            skill_text = (
                SKILL_PATH.read_text(encoding="utf-8-sig")
                if SKILL_PATH.is_file()
                else ""
            )
            sys_prompt = (
                skill_text
                + "\n\n只输出严格符合以下 JSON Schema 的 DiagramIR JSON（不要输出解释文本）：\n"
                + json.dumps(DiagramIR.model_json_schema(), ensure_ascii=False)
            )
            payload = {
                "title_hint": req.title,
                "diagram_type": req.diagram_type,
                "theme": req.theme,
                "source_module": req.source_module,
                "prompt": req.prompt[:6000],
                "code": req.code[:12000],
            }
            raw = ai_json.ask(llm, sys_prompt, payload)
            ir = DiagramIR.model_validate(raw)
            if req.theme:
                ir.theme = req.theme
            if req.title:
                ir.title = req.title
            if ir.nodes:
                return _sanitize_ir(ir)
        except Exception:
            log.warning(
                "Diagram LLM IR generation failed, using deterministic fallback",
                exc_info=True,
            )
    return _sanitize_ir(_deterministic_ir(req))


def _save_record(record: dict, expected: str | None = None) -> dict:
    path = _diagrams_dir() / f"{_safe_id(record['id'])}.json"
    with _LOCK:
        if expected is not None:
            if (
                not path.is_file()
                or json.loads(path.read_text(encoding="utf-8")).get("updated_at")
                != expected
            ):
                raise DiagramConflict("图纸已更新，请重新打开后再修改。")
        temp = path.with_suffix(".tmp")
        temp.write_text(
            json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        temp.replace(path)
    return record


def list_diagrams() -> list[dict]:
    items = []
    for p in sorted(
        _diagrams_dir().glob("*.json"), key=lambda x: x.stat().st_mtime, reverse=True
    )[:50]:
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
            items.append(
                {
                    "id": d["id"],
                    "title": d.get("title", "未命名图纸"),
                    "diagram_type": d.get("diagram_type", "architecture"),
                    "theme": d.get("theme", "navy"),
                    "source_module": d.get("source_module", "studio"),
                    "node_count": d.get(
                        "node_count", len((d.get("ir") or {}).get("nodes", []))
                    ),
                    "edge_count": d.get(
                        "edge_count", len((d.get("ir") or {}).get("edges", []))
                    ),
                    "updated_at": d.get("updated_at", ""),
                }
            )
        except Exception:
            continue
    return items


def get_diagram(identifier: str) -> dict:
    path = _diagrams_dir() / f"{_safe_id(identifier)}.json"
    if not path.is_file():
        raise LookupError("图纸不存在")
    record = json.loads(path.read_text(encoding="utf-8"))
    if not record.get("preview_in_sync"):
        try:
            _, pages = drawio_xml.parse_diagram(record["xml"])
            _, original = drawio_xml.parse_diagram(
                compile_ir_to_drawio_xml(
                    DiagramIR.model_validate(record.get("ir") or {})
                )
            )
            if [ET.tostring(page) for page in pages] != [
                ET.tostring(page) for page in original
            ]:
                record["svg"] = drawio_xml.render_preview(pages)
        except ValueError:
            pass
    return record


def delete_diagram(identifier: str) -> dict:
    path = _diagrams_dir() / f"{_safe_id(identifier)}.json"
    if not path.is_file():
        raise LookupError("图纸不存在")
    with _LOCK:
        path.unlink(missing_ok=True)
    return {"deleted": identifier}


def generate_diagram(req: DiagramGenerateRequest, client=None) -> dict:
    if not req.prompt.strip() and not req.code.strip():
        raise ValueError("请输入自然语言描述或粘贴代码/SQL 内容")
    ir = _generate_ir(req, client=client)
    xml_str = compile_ir_to_drawio_xml(ir)
    svg_str = compile_ir_to_svg(ir)
    ts = now().isoformat()
    record = {
        "id": "diag_" + uid()[:10],
        "title": ir.title,
        "diagram_type": ir.diagram_type,
        "theme": ir.theme,
        "source_module": req.source_module,
        "prompt": req.prompt[:4000],
        "ir": ir.model_dump(),
        "xml": xml_str,
        "svg": svg_str,
        "preview_in_sync": True,
        "created_at": ts,
        "updated_at": ts,
    }
    return _save_record(record)


def refine_diagram(identifier: str, req: DiagramRefineRequest, client=None) -> dict:
    existing = get_diagram(identifier)
    basis = existing.get("updated_at", "")
    if req.expected_revision is not None and req.expected_revision != basis:
        raise DiagramConflict("图纸已更新，请重新打开后再微调。")
    root, models = drawio_xml.parse_diagram(existing["xml"])
    pages = drawio_xml.describe(models)
    edits = _local_edits(req.instruction, pages)
    llm = client or deepseek_client()
    if edits is None and llm is not None:
        try:
            if hasattr(llm, "model_copy"):
                llm = llm.model_copy(
                    update={"request_timeout": 45, "max_retries": 0, "max_tokens": 2600}
                )
            raw = ai_json.ask(
                llm,
                "根据用户指令仅返回必要的 Draw.io 局部修改。page 从 1 开始。rename/remove/color/move 的 id 必须是当前页面对应图形，connect 使用 source 和 target，add 可指定新 id。保留所有无关元素和已有布局。无法确定目标时返回空 edits。\n"
                + json.dumps(drawio_xml.Edits.model_json_schema(), ensure_ascii=False),
                {"pages": pages, "instruction": req.instruction},
            )
            edits = drawio_xml.Edits.model_validate(raw)
        except Exception as exc:
            log.warning("Draw.io refinement did not yield valid edits", exc_info=True)
            raise ValueError("未能确定有效的图纸修改，请明确节点名称和操作。") from exc
    if edits is None:
        raise ValueError(
            "请明确节点名称和操作，例如「把网关改为 API 网关」「新增缓存节点」。"
        )
    drawio_xml.apply_edits(models, edits, lambda: "edit_" + uid()[:12])
    if req.theme and req.theme != existing.get("theme"):
        before = THEMES.get(existing.get("theme"), THEMES["navy"])
        after = THEMES[req.theme]
        for property_name, color_key in (
            ("fillColor", "fill"),
            ("strokeColor", "stroke"),
            ("fontColor", "font"),
        ):
            replacements = {
                colors[color_key].lower(): after[kind][color_key]
                for kind, colors in before.items()
                if color_key in colors
            }
            for model in models:
                for _, cell in drawio_xml.cells(model).values():
                    raw_style = cell.get("style", "")
                    changed = re.sub(
                        rf"\b{property_name}=(#[a-fA-F0-9]{{6}})\b",
                        lambda match: (
                            f"{property_name}={replacements.get(match[1].lower(), match[1])}"
                        ),
                        raw_style,
                    )
                    if changed != raw_style:
                        cell.set("style", changed)
        existing["theme"] = req.theme
    xml = ET.tostring(root, encoding="unicode")
    if xml == ET.tostring(
        drawio_xml.parse_diagram(existing["xml"])[0], encoding="unicode"
    ):
        raise ValueError("该指令没有改变当前图纸。")
    return _write_xml(existing, xml, models, basis)


def _local_edits(instruction: str, pages):
    text = instruction.strip().rstrip("。！! ")
    operations = (
        ("rename", r"(?:把|将)?\s*(.+?)\s*(?:改名为|重命名为|改为|改成)\s*(.+)"),
        ("remove", r"(?:删除|移除)\s*(.+)"),
        ("color", r"(?:把|将)\s*(.+?)\s*(?:标|涂|改为)(红|蓝|绿|黄)(?:色)?"),
    )

    def clean(label):
        return re.sub(r"[「」『』“”\"']", "", label).strip()

    for action, pattern in (operations[2], *operations[:2]):
        match = re.fullmatch(pattern, text)
        if not match:
            continue
        name = clean(match[1])
        matched = [
            (page["page"], cell["id"])
            for page in pages
            for cell in page["cells"]
            if cell["label"].split("\n", 1)[0] == name or cell["id"] == name
        ]
        if len(matched) == 1:
            page, identifier = matched[0]
            extra = {"label": clean(match[2])} if action == "rename" else {}
            if action == "color":
                extra["color"] = {
                    "红": "#EF4444",
                    "蓝": "#3B82F6",
                    "绿": "#22C55E",
                    "黄": "#EAB308",
                }[match[2]]
            return drawio_xml.Edits(
                edits=[
                    drawio_xml.Edit(action=action, page=page, id=identifier, **extra)
                ]
            )
        return None
    if match := re.fullmatch(
        r"(?:新增|添加|增加)\s*(?:一个)?\s*(.{1,80}?)(?:节点)?", text
    ):
        return drawio_xml.Edits(
            edits=[drawio_xml.Edit(action="add", label=clean(match[1]))]
        )
    return None


def _write_xml(existing, xml, models, basis, svg=None):
    all_cells = [cell for page in drawio_xml.describe(models) for cell in page["cells"]]
    nodes = [
        cell
        for cell in all_cells
        if cell["type"] == "node"
        and cell["id"] != "title_banner"
        and not cell["id"].startswith("grp_")
    ]
    edges = [cell for cell in all_cells if cell["type"] == "edge"]
    ir = existing.get("ir") or {}
    ir["theme"] = existing.get("theme", "navy")
    previous_nodes = {node["id"]: node for node in ir.get("nodes", [])}
    ir["nodes"] = [
        {
            **previous_nodes.get(cell["id"].removeprefix("node_"), {}),
            "id": cell["id"].removeprefix("node_"),
            "label": cell["label"][:40] or cell["id"][:40],
        }
        for cell in nodes[:32]
    ]
    ir["edges"] = [
        {
            "source": (cell["source"] or "").removeprefix("node_"),
            "target": (cell["target"] or "").removeprefix("node_"),
            "label": cell["label"][:30],
        }
        for cell in edges[:60]
        if cell["source"] and cell["target"]
    ]
    existing.update(
        xml=xml,
        svg=svg or drawio_xml.render_preview(models),
        ir=ir,
        node_count=len(nodes),
        edge_count=len(edges),
        preview_in_sync=True,
        updated_at=now().isoformat(),
    )
    return _save_record(existing, basis)


def update_diagram(identifier: str, req: DiagramUpdateRequest) -> dict:
    existing = get_diagram(identifier)
    basis = existing.get("updated_at", "")
    if req.expected_revision is not None and req.expected_revision != basis:
        raise DiagramConflict("图纸已更新，请重新打开后再保存。")
    svg = req.svg.strip() if req.svg else None
    if svg:
        try:
            if drawio_xml.parse_xml(svg).tag not in {
                "svg",
                "{http://www.w3.org/2000/svg}svg",
            }:
                raise ValueError("Draw.io 预览不是有效的 SVG")
        except ValueError:
            if not req.xml:
                raise
            svg = None
    if req.title is not None and req.title.strip():
        existing["title"] = req.title.strip()[:80]
    if req.xml is not None and req.xml.strip():
        _, models = drawio_xml.parse_diagram(req.xml)
        return _write_xml(existing, req.xml, models, basis, svg)
    if svg:
        existing["svg"] = svg
        existing["preview_in_sync"] = True
    existing["updated_at"] = now().isoformat()
    return _save_record(existing, basis)
