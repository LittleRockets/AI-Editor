"""Tests for the AI Co-Creation Document Editor (AI编辑器)."""

import json
import pytest
from fastapi.testclient import TestClient

from app import ai_editor
from app.main import create_app


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("AI_EDITOR_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("AI_EDITOR_API_KEY", "")
    with TestClient(create_app()) as test_client:
        yield test_client


def test_editor_crud_locking_batch_polish_and_snapshots(client):
    # Initial seeded document exists
    docs = client.get("/api/editor/docs").json()
    assert len(docs) >= 1

    # Create a new doc with locked & unlocked paragraphs
    created = client.post("/api/editor/docs", json={"title": "皮肤超声临床共创稿"}).json()
    doc_id = created["id"]
    blocks = [
        {"id": "b_h1", "type": "heading", "level": 1, "content": "一、临床需求分析", "locked": False},
        {"id": "b_p_locked", "type": "paragraph", "content": "已锁定核实段落不可被批量覆盖", "locked": True},
        {"id": "b_p_open", "type": "paragraph", "content": "待润色开放段落", "locked": False},
    ]
    saved = client.put(
        f"/api/editor/docs/{doc_id}",
        json={"title": "皮肤超声临床共创稿", "blocks": blocks, "snapshot_reason": "保存初稿"},
    )
    assert saved.status_code == 200
    assert len(saved.json()["snapshots"]) >= 2

    # Global batch polish skips locked block and auto-creates snapshot
    polished = client.post(f"/api/editor/docs/{doc_id}/batch-polish", json={"action": "expand"})
    assert polished.status_code == 200
    res = polished.json()
    assert "b_p_locked" in res["skipped_locked_ids"]
    assert "b_p_open" in res["updated_ids"]
    by_id = {b["id"]: b for b in res["document"]["blocks"]}
    assert by_id["b_p_locked"]["content"] == "已锁定核实段落不可被批量覆盖"
    assert "[待补充:" in by_id["b_p_open"]["content"]

    # Rollback to earlier snapshot restores open paragraph
    snap_id = res["document"]["snapshots"][0]["id"]
    restored = client.post(f"/api/editor/docs/{doc_id}/snapshots/{snap_id}/restore")
    assert restored.status_code == 200
    restored_map = {b["id"]: b for b in restored.json()["blocks"]}
    assert restored_map["b_p_open"]["content"] == "待润色开放段落"


def test_editor_ghost_stream_anti_hallucination_and_local_rewrite(client):
    # Local AI rewrite
    rw = client.post(
        "/api/editor/rewrite",
        json={"content": "高频皮肤超声适用于浅表皮肤病灶评估", "action": "structure"},
    )
    assert rw.status_code == 200
    assert rw.json()["original"] == "高频皮肤超声适用于浅表皮肤病灶评估"
    assert "[待补充:" in rw.json()["suggested"]

    # SSE Ghost Text stream must emit delta/done and enforce [待补充: ...] placeholder
    with client.stream(
        "POST",
        "/api/editor/ghost-stream",
        json={
            "doc_id": "doc_welcome",
            "block_id": "blk_p1",
            "heading": "2.1 市场规模与医保收费编码",
            "prefix": "",
            "outline": ["一、研究背景", "2.1 市场规模与医保收费编码"],
            "surrounding": "",
        },
    ) as resp:
        assert resp.status_code == 200
        body = "".join(resp.iter_text())
    assert "event: delta" in body
    assert "event: done" in body
    deltas = [json.loads(line[6:])["text"] for line in body.splitlines()
              if line.startswith('data: ') and '"text"' in line]
    assert "[待补充:" in ''.join(deltas)


def test_editor_selection_to_matplotlib_all_chart_types_and_exports(client):
    doc = client.post("/api/editor/docs", json={"title": "图表导出测试文档"}).json()
    doc_id = doc["id"]

    # Parse selection text -> render Matplotlib PNG
    sel = client.post(
        "/api/editor/charts/from-selection",
        json={
            "doc_id": doc_id,
            "selection_text": "| 品牌 | 2026中标价（万元） |\n| --- | --- |\n| 迈瑞医疗 | 68.5 |\n| 科诺医疗 | 58.0 |\n| 开立医疗 | 44.0 |",
        },
    )
    assert sel.status_code == 200
    payload = sel.json()
    assert payload["chart_data"]["labels"] == ["迈瑞医疗", "科诺医疗", "开立医疗"]
    assert payload["chart_url"].startswith(f"/api/editor/assets/{doc_id}/")

    # Asset endpoint serves valid PNG bytes
    img_resp = client.get(payload["chart_url"])
    assert img_resp.status_code == 200
    assert img_resp.content[:8] == b"\x89PNG\r\n\x1a\n"

    # Re-render with all 6 supported chart types, line_style, show_values & custom color
    for ctype in ("bar", "barh", "line", "scatter", "box", "pie"):
        re_resp = client.post(
            "/api/editor/charts/render",
            json={
                "doc_id": doc_id,
                "chart_data": payload["chart_data"],
                "chart_style": {
                    "chart_type": ctype,
                    "title": f"测试图表-{ctype}",
                    "xlabel": "品牌",
                    "ylabel": "万元",
                    "palette": "custom" if ctype == "line" else "medical",
                    "primary_color": "#6366f1",
                    "line_style": "dashed" if ctype == "line" else "solid",
                    "show_legend": True,
                    "show_grid": True,
                    "show_values": True,
                },
            },
        )
        assert re_resp.status_code == 200
        assert re_resp.json()["chart_style"]["chart_type"] == ctype

    # Verify auto-detection of pie chart from proportion text
    pie_sel = client.post(
        "/api/editor/charts/from-selection",
        json={
            "doc_id": doc_id,
            "selection_text": "市场份额占比：迈瑞医疗 45%，科诺医疗 30%，开立医疗 25%",
        },
    )
    assert pie_sel.status_code == 200
    assert pie_sel.json()["chart_data"]["suggested_type"] == "pie"
    assert pie_sel.json()["chart_style"]["chart_type"] == "pie"

    # Save chart into doc & test Markdown / DOCX / PDF exports
    blocks = [
        {"id": "h1", "type": "heading", "level": 1, "content": "一、招采数据分析"},
        {"id": "p1", "type": "paragraph", "content": "各品牌中标价格对比如下。"},
        {
            "id": "c1",
            "type": "chart",
            "chart_data": payload["chart_data"],
            "chart_style": payload["chart_style"],
            "chart_url": payload["chart_url"],
            "caption": "主流品牌中标价格对比",
            "width": "wide",
            "align": "center",
        },
    ]
    assert client.put(f"/api/editor/docs/{doc_id}", json={"title": "图表导出测试文档", "blocks": blocks}).status_code == 200

    # Verify auto figure numbering
    assert ai_editor.compute_figure_numbers(blocks)["c1"] == "图 1-1"

    md = client.get(f"/api/editor/docs/{doc_id}/export/md")
    assert md.status_code == 200 and "图 1-1 主流品牌中标价格对比" in md.text

    docx = client.get(f"/api/editor/docs/{doc_id}/export/docx")
    assert docx.status_code == 200 and docx.content[:2] == b"PK"

    pdf = client.get(f"/api/editor/docs/{doc_id}/export/pdf")
    assert pdf.status_code == 200 and pdf.content[:4] == b"%PDF"


def test_editor_rich_blocks_paper_settings_and_drawing_asset_upload(client):
    import base64
    from io import BytesIO
    from PIL import Image

    doc = client.post("/api/editor/docs", json={"title": "通栏富文本与绘图测试"}).json()
    doc_id = doc["id"]

    # Upload a small PNG drawing from the right-side canvas
    buf = BytesIO()
    Image.new("RGB", (64, 48), (255, 255, 255)).save(buf, format="PNG")
    data_url = "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode("ascii")
    up = client.post(
        f"/api/editor/docs/{doc_id}/assets",
        json={"data_url": data_url, "caption": "系统架构草图"},
    )
    assert up.status_code == 200
    img_url = up.json()["image_url"]
    assert client.get(img_url).status_code == 200

    # Save rich blocks (H3/H4, list, quote, callout, divider, image) + paper background theme
    blocks = [
        {"id": "h1", "type": "heading", "level": 1, "content": "第一章 概述"},
        {"id": "h3", "type": "heading", "level": 3, "content": "1.1.1 细分指标"},
        {"id": "h4", "type": "heading", "level": 4, "content": "补充说明"},
        {"id": "p1", "type": "paragraph", "content": "核心结论", "html": "<b>核心结论</b>"},
        {"id": "l1", "type": "list", "list_style": "ordered", "content": "要点一\n要点二"},
        {"id": "q1", "type": "quote", "content": "关键行业引述"},
        {"id": "c1", "type": "callout", "callout_tone": "tip", "content": "重点提示内容"},
        {"id": "d1", "type": "divider"},
        {"id": "i1", "type": "image", "image_url": img_url, "caption": "系统架构草图"},
    ]
    saved = client.put(
        f"/api/editor/docs/{doc_id}",
        json={
            "title": "通栏富文本与绘图测试",
            "blocks": blocks,
            "editor_settings": {"paper_theme": "paper-warm", "custom_bg": "#faf6ee"},
        },
    )
    assert saved.status_code == 200
    body = saved.json()
    assert body["editor_settings"]["paper_theme"] == "paper-warm"
    assert len(body["blocks"]) == 9

    md = client.get(f"/api/editor/docs/{doc_id}/export/md")
    assert md.status_code == 200
    assert "### 1.1.1 细分指标" in md.text
    assert "#### 补充说明" in md.text
    assert "1. 要点一" in md.text
    assert "> [!TIP]" in md.text
    assert client.get(f"/api/editor/docs/{doc_id}/export/docx").status_code == 200
    assert client.get(f"/api/editor/docs/{doc_id}/export/pdf").status_code == 200
