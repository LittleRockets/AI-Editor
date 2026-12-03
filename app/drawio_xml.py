"""Read, preview and patch Draw.io XML without rebuilding its layout."""

from __future__ import annotations

import base64
import html
import math
import re
import xml.etree.ElementTree as ET
import zlib
from typing import Literal
from urllib.parse import unquote

from pydantic import BaseModel, Field

MAX_EXPANDED = 2_000_000


def parse_xml(value: str) -> ET.Element:
    if re.search(r"<!\s*(?:DOCTYPE|ENTITY)", value, re.I):
        raise ValueError("图纸不支持 XML 文档类型或实体声明")
    try:
        return ET.fromstring(value)
    except ET.ParseError as exc:
        raise ValueError("Draw.io XML 格式无效") from exc


def parse_diagram(xml: str):
    root = parse_xml(xml)
    if root.tag == "mxGraphModel":
        entries = [(None, root)]
    elif root.tag == "mxfile":
        entries = []
        remaining = MAX_EXPANDED
        for page in root.findall("diagram"):
            model = page.find("mxGraphModel")
            if model is None and page.text and page.text.strip():
                try:
                    decoder = zlib.decompressobj(-15)
                    expanded = decoder.decompress(
                        base64.b64decode(page.text.strip(), validate=True),
                        remaining + 1,
                    )
                    if len(expanded) > remaining or not decoder.eof:
                        raise ValueError("压缩图纸过大或不完整")
                    remaining -= len(expanded)
                    model = parse_xml(unquote(expanded.decode("utf-8")))
                except (ValueError, zlib.error) as exc:
                    raise ValueError("无法读取 Draw.io 压缩页面") from exc
                page.text = None
                page.append(model)
            if model is None:
                raise ValueError("Draw.io 页面缺少图形模型")
            entries.append((page, model))
    else:
        raise ValueError("需要 mxfile 或 mxGraphModel 格式的 Draw.io XML")
    models = [model for _, model in entries]
    if not models or any(
        model.tag != "mxGraphModel" or model.find("root") is None for model in models
    ):
        raise ValueError("Draw.io 图纸缺少有效页面")
    return root, models


def cells(model):
    result = {}
    for entry in model.find("root"):
        cell = entry if entry.tag == "mxCell" else entry.find("mxCell")
        if cell is not None and (key := entry.get("id") or cell.get("id")):
            result[key] = (entry, cell)
    return result


def label_of(entry, cell):
    value = (
        cell.get("value", "")
        if entry is cell
        else entry.get("label", entry.get("value", ""))
    )
    lines = re.sub(r"<br\s*/?>|</(?:p|div)>", "\n", value, flags=re.I)
    return html.unescape(re.sub(r"<[^>]+>", "", lines)).strip()


def style_of(cell):
    return {
        key: value
        for token in cell.get("style", "").split(";")
        if token
        for key, _, value in [token.partition("=")]
    }


def describe(models):
    return [
        {
            "page": index + 1,
            "cells": [
                {
                    "id": key,
                    "type": "edge" if cell.get("edge") == "1" else "node",
                    "label": label_of(entry, cell)[:160],
                    "source": cell.get("source"),
                    "target": cell.get("target"),
                    "parent": cell.get("parent"),
                }
                for key, (entry, cell) in cells(model).items()
                if cell.get("vertex") == "1" or cell.get("edge") == "1"
            ],
        }
        for index, model in enumerate(models)
    ]


def number(value, default=0.0):
    try:
        val = float(value)
        return max(-100_000, min(100_000, val)) if math.isfinite(val) else default
    except (TypeError, ValueError):
        return default


def box(cell, entries):
    geo = cell.find("mxGeometry")
    if geo is None:
        return None
    x, y, w, h = (number(geo.get(key)) for key in ("x", "y", "width", "height"))
    parent_id = cell.get("parent")
    seen = set()
    while parent_id in entries and parent_id not in seen:
        seen.add(parent_id)
        parent = entries[parent_id][1]
        ancestor = parent.find("mxGeometry")
        if ancestor is not None:
            x += number(ancestor.get("x"))
            y += number(ancestor.get("y"))
        parent_id = parent.get("parent")
    return x, y, max(w, 0), max(h, 0)


def render_preview(models):
    """Portable first-page SVG preview, including saved coordinates and labels."""
    entries = cells(models[0])
    boxes = {
        key: area
        for key, (_, cell) in entries.items()
        if cell.get("vertex") == "1" and (area := box(cell, entries))
    }
    x0 = min((b[0] for b in boxes.values()), default=0) - 24
    y0 = min((b[1] for b in boxes.values()), default=0) - 24
    width = max(200, max((x + w for x, _, w, _ in boxes.values()), default=0) - x0 + 24)
    height = max(
        100, max((y + h for _, y, _, h in boxes.values()), default=0) - y0 + 24
    )
    svg = ET.Element(
        "svg",
        xmlns="http://www.w3.org/2000/svg",
        viewBox=f"{x0:g} {y0:g} {width:g} {height:g}",
        width=str(min(1600, width)),
        height=str(min(1600, width) * height / width),
    )
    layers = [ET.SubElement(svg, "g") for _ in range(3)]
    arrow = ET.SubElement(
        ET.SubElement(svg, "defs"),
        "marker",
        id="arrow",
        viewBox="0 0 10 10",
        refX="9",
        refY="5",
        markerWidth="6",
        markerHeight="6",
        orient="auto-start-reverse",
    )
    ET.SubElement(arrow, "path", d="M 0 0 L 10 5 L 0 10 z", fill="#475569")

    def color(style, name, default):
        value = style.get(name, default)
        return (
            value
            if re.fullmatch(r"#[0-9a-fA-F]{3,8}|[a-zA-Z]{1,20}", value)
            else default
        )

    def draw_text(layer, x, y, label, style, anchor="middle"):
        if not label:
            return
        font = max(7, min(50, number(style.get("fontSize"), 12)))
        for i, line in enumerate(label.splitlines()[:30]):
            text = ET.SubElement(
                layer,
                "text",
                x=f"{x:g}",
                y=f"{y + i * font * 1.15:g}",
                fill=color(style, "fontColor", "#0f172a"),
                **{
                    "font-size": str(font),
                    "font-family": "Microsoft YaHei, sans-serif",
                    "text-anchor": anchor,
                },
            )
            text.text = line[:400]

    for key, (entry, cell) in entries.items():
        style = style_of(cell)
        label = label_of(entry, cell)
        stroke = color(style, "strokeColor", "#475569")
        if key in boxes:
            x, y, w, h = boxes[key]
            group = style.get("container") == "1" or "swimlane" in style
            layer = layers[0 if group else 2]
            fill = color(style, "fillColor", "#ffffff")
            attrs = {
                "fill": fill,
                "stroke": stroke,
                "stroke-width": str(
                    max(0, min(16, number(style.get("strokeWidth"), 1)))
                ),
            }
            if "text" not in style:
                if "ellipse" in style or style.get("shape") == "ellipse":
                    ET.SubElement(
                        layer,
                        "ellipse",
                        cx=f"{x + w / 2:g}",
                        cy=f"{y + h / 2:g}",
                        rx=f"{w / 2:g}",
                        ry=f"{h / 2:g}",
                        **attrs,
                    )
                elif "rhombus" in style or style.get("shape") == "rhombus":
                    ET.SubElement(
                        layer,
                        "polygon",
                        points=f"{x + w / 2:g},{y:g} {x + w:g},{y + h / 2:g} {x + w / 2:g},{y + h:g} {x:g},{y + h / 2:g}",
                        **attrs,
                    )
                else:
                    ET.SubElement(
                        layer,
                        "rect",
                        x=f"{x:g}",
                        y=f"{y:g}",
                        width=f"{w:g}",
                        height=f"{h:g}",
                        rx="8" if style.get("rounded") == "1" else "0",
                        **attrs,
                    )
            left = style.get("align") == "left" or group
            draw_text(
                layer,
                x + 9 if left else x + w / 2,
                y + 17 if group else y + h / 2 + 4,
                label,
                style,
                "start" if left else "middle",
            )
        elif cell.get("edge") == "1":
            geo = cell.find("mxGeometry")
            points = []
            for attr, endpoint in (
                ("source", "sourcePoint"),
                ("target", "targetPoint"),
            ):
                if (target := boxes.get(cell.get(attr))) is not None:
                    x, y, w, h = target
                    points.append((x + w / 2, y + h / 2))
                elif (
                    geo is not None
                    and (point := geo.find(f"mxPoint[@as='{endpoint}']")) is not None
                ):
                    points.append((number(point.get("x")), number(point.get("y"))))
            if len(points) != 2:
                continue
            via = (
                []
                if geo is None
                else [
                    (number(p.get("x")), number(p.get("y")))
                    for p in geo.findall("Array/mxPoint")
                ]
            )
            a, b = points
            attrs = {
                "points": " ".join(f"{x:g},{y:g}" for x, y in [a, *via, b]),
                "stroke": stroke,
                "fill": "none",
            }
            if style.get("endArrow", "classic") != "none":
                attrs["marker-end"] = "url(#arrow)"
            if style.get("dashed") == "1":
                attrs["stroke-dasharray"] = "6 4"
            ET.SubElement(layers[1], "polyline", **attrs)
            draw_text(layers[2], (a[0] + b[0]) / 2, (a[1] + b[1]) / 2 - 5, label, style)
    return ET.tostring(svg, encoding="unicode")


class Edit(BaseModel):
    action: Literal["rename", "remove", "add", "connect", "color", "move"]
    page: int = Field(default=1, ge=1)
    id: str = Field(default="", max_length=160)
    label: str = Field(default="", max_length=250)
    source: str = Field(default="", max_length=160)
    target: str = Field(default="", max_length=160)
    color: str = Field(default="", pattern=r"^(?:|#[0-9a-fA-F]{6})$")
    x: float | None = Field(default=None, ge=-50_000, le=50_000)
    y: float | None = Field(default=None, ge=-50_000, le=50_000)


class Edits(BaseModel):
    edits: list[Edit] = Field(min_length=1, max_length=24)


def apply_edits(models, changes: Edits, new_id):
    for edit in changes.edits:
        if edit.page > len(models):
            raise ValueError("修改指向不存在的图纸页")
        model = models[edit.page - 1]
        root = model.find("root")
        entries = cells(model)
        layer = next(
            (key for key, (_, cell) in entries.items() if cell.get("parent") == "0"),
            None,
        )
        if layer is None:
            raise ValueError("图纸没有可编辑的图层")
        visible = {
            key: (entry, cell)
            for key, (entry, cell) in entries.items()
            if cell.get("vertex") == "1" or cell.get("edge") == "1"
        }
        if edit.action == "add":
            if not edit.label.strip():
                raise ValueError("新增节点缺少名称")
            if edit.id and edit.id in entries:
                raise ValueError("新增节点编号已存在")
            areas = [
                area
                for _, cell in visible.values()
                if cell.get("vertex") == "1" and (area := box(cell, entries))
            ]
            bottom = max((y + h for _, y, _, h in areas), default=20)
            cell = ET.SubElement(
                root,
                "mxCell",
                id=edit.id or new_id(),
                parent=layer,
                value=edit.label,
                vertex="1",
                style="rounded=1;whiteSpace=wrap;html=0;fillColor=#e0f2fe;strokeColor=#0284c7;",
            )
            ET.SubElement(
                cell,
                "mxGeometry",
                x=str(edit.x if edit.x is not None else 36),
                y=str(edit.y if edit.y is not None else bottom + 32),
                width="168",
                height="52",
                **{"as": "geometry"},
            )
        elif edit.action == "connect":
            if edit.source == edit.target or any(
                key not in visible or visible[key][1].get("vertex") != "1"
                for key in (edit.source, edit.target)
            ):
                raise ValueError("连线端点不存在或不明确")
            cell = ET.SubElement(
                root,
                "mxCell",
                id=new_id(),
                parent=layer,
                source=edit.source,
                target=edit.target,
                value=edit.label,
                edge="1",
                style="edgeStyle=orthogonalEdgeStyle;endArrow=classic;html=0;",
            )
            ET.SubElement(cell, "mxGeometry", relative="1", **{"as": "geometry"})
        elif edit.id not in visible:
            raise ValueError("找不到要修改的图形，请提供确切的节点名称")
        else:
            entry, cell = visible[edit.id]
            if edit.action == "rename":
                attr = "value" if entry is cell else "label"
                value = edit.label.strip()
                if not value:
                    raise ValueError("节点名称不能为空")
                if style_of(cell).get("html") == "1":
                    value = html.escape(value)
                    old = entry.get(attr, "")
                    if bold := re.match(r"(<b>).*?(</b>)(.*)", old, flags=re.I | re.S):
                        value = bold[1] + value + bold[2] + bold[3]
                entry.set(attr, value)
            elif edit.action == "color":
                if not edit.color:
                    raise ValueError("改色指令缺少颜色")
                style = style_of(cell)
                style["strokeColor" if cell.get("edge") == "1" else "fillColor"] = (
                    edit.color
                )
                cell.set(
                    "style",
                    ";".join(
                        f"{key}={val}" if val else key for key, val in style.items()
                    )
                    + ";",
                )
            elif edit.action == "move":
                geo = cell.find("mxGeometry")
                if geo is None or (edit.x is None and edit.y is None):
                    raise ValueError("移动指令缺少可用的坐标")
                for name, value in (("x", edit.x), ("y", edit.y)):
                    if value is not None:
                        geo.set(name, str(value))
            elif edit.action == "remove":
                removed = {edit.id}
                while (
                    more := {
                        key
                        for key, (_, item) in visible.items()
                        if any(
                            item.get(attr) in removed
                            for attr in ("parent", "source", "target")
                        )
                    }
                    - removed
                ):
                    removed.update(more)
                for key in removed:
                    root.remove(visible[key][0])
