"""Tests for Draw.io Skill engine, XML/SVG compiler, and /api/diagrams endpoints."""

import base64
import xml.etree.ElementTree as ET
import zlib
from urllib.parse import quote

import pytest
from fastapi.testclient import TestClient

from app import diagram_studio
from app.main import create_app


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("AI_EDITOR_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("AI_EDITOR_API_KEY", "")
    with TestClient(create_app()) as test_client:
        yield test_client


def test_natural_language_to_drawio_xml_and_svg_crud(client):
    resp = client.post(
        "/api/diagrams/generate",
        json={
            "prompt": "需求评审 -> 硬件选型 -> 样机打样 -> NMPA型检 -> 临床试验 -> 注册上市",
            "diagram_type": "flowchart",
            "theme": "medical",
            "source_module": "editor",
        },
    )
    assert resp.status_code == 200
    rec = resp.json()
    assert rec["id"].startswith("diag_")
    assert "<mxfile" in rec["xml"]
    assert "<svg" in rec["svg"]

    # Validate XML is well-formed
    root = ET.fromstring(rec["xml"])
    assert root.tag == "mxfile"

    # Refine offline
    ref = client.post(
        f"/api/diagrams/{rec['id']}/refine",
        json={"instruction": "增加上市后不良事件监测节点"},
    )
    assert ref.status_code == 200
    assert len(ref.json()["ir"]["nodes"]) > len(rec["ir"]["nodes"])

    # Export .drawio and .svg
    ex_drawio = client.get(f"/api/diagrams/{rec['id']}/export/drawio")
    assert ex_drawio.status_code == 200
    assert "<mxfile" in ex_drawio.text

    ex_svg = client.get(f"/api/diagrams/{rec['id']}/export/svg")
    assert ex_svg.status_code == 200
    assert "<svg" in ex_svg.text

    # Update XML directly (simulating embed.diagrams.net save)
    upd = client.put(
        f"/api/diagrams/{rec['id']}",
        json={"title": "医疗器械注册全流程图", "xml": ex_drawio.text},
    )
    assert upd.status_code == 200
    assert upd.json()["title"] == "医疗器械注册全流程图"

    # List & Delete
    listed = client.get("/api/diagrams").json()
    assert any(x["id"] == rec["id"] for x in listed)
    assert client.delete(f"/api/diagrams/{rec['id']}").status_code == 200


def test_python_code_ast_to_class_architecture_diagram(client):
    sample_code = (
        "import sqlite3\n"
        "from fastapi import FastAPI\n\n"
        "class PatientService:\n"
        "    def get_record(self, pid):\n"
        "        return pid\n\n"
        "def export_report(service, pid):\n"
        "    return service.get_record(pid)\n"
    )
    resp = client.post(
        "/api/diagrams/generate",
        json={
            "title": "PatientService 架构图",
            "code": sample_code,
            "diagram_type": "class",
            "source_module": "codereview",
        },
    )
    assert resp.status_code == 200
    rec = resp.json()
    labels = [n["label"] for n in rec["ir"]["nodes"]]
    assert "PatientService" in labels
    assert "export_report" in labels
    assert ET.fromstring(rec["xml"]).tag == "mxfile"


def test_invalid_xml_update_rejected(client):
    rec = client.post(
        "/api/diagrams/generate",
        json={"prompt": "输入 -> 处理 -> 输出", "diagram_type": "auto"},
    ).json()
    bad = client.put(f"/api/diagrams/{rec['id']}", json={"xml": "<mxfile><broken>"})
    assert bad.status_code == 400


def test_saved_drawio_xml_drives_document_preview_and_incremental_refine(client):
    generated = client.post(
        "/api/diagrams/generate", json={"prompt": "输入 -> 网关 -> 输出"}
    ).json()
    endpoint = f"/api/diagrams/{generated['id']}"
    root = ET.fromstring(generated["xml"])
    model = root.find("diagram/mxGraphModel")
    graph = model.find("root")
    shape = ET.SubElement(graph, "UserObject", id="custom-box", label="手动添加")
    cell = ET.SubElement(
        shape, "mxCell", vertex="1", parent="1", style="ellipse;fillColor=#ff8800;"
    )
    ET.SubElement(
        cell,
        "mxGeometry",
        x="741",
        y="424",
        width="120",
        height="50",
        **{"as": "geometry"},
    )
    compressor = zlib.compressobj(wbits=-15)
    encoded = quote(ET.tostring(model, encoding="unicode"), safe="").encode()
    page = root.find("diagram")
    page.remove(model)
    page.text = base64.b64encode(
        compressor.compress(encoded) + compressor.flush()
    ).decode()
    xml = ET.tostring(root, encoding="unicode")
    saved = client.put(
        endpoint, json={"xml": xml, "expected_revision": generated["updated_at"]}
    )
    assert saved.status_code == 200, saved.text
    svg = client.get(f"{endpoint}/export/svg")
    assert "手动添加" in svg.text and "#ff8800" in svg.text
    assert svg.headers["cache-control"] == "no-store"
    stale = client.post(
        f"{endpoint}/refine",
        json={
            "instruction": "把手动添加改为人工修订",
            "expected_revision": generated["updated_at"],
        },
    )
    assert stale.status_code == 409
    refined = client.post(
        f"{endpoint}/refine",
        json={
            "instruction": "把手动添加改为人工修订",
            "expected_revision": saved.json()["updated_at"],
        },
    )
    assert refined.status_code == 200, refined.text
    saved_model = ET.fromstring(refined.json()["xml"])
    preserved = saved_model.find(".//UserObject[@id='custom-box']")
    assert preserved.get("label") == "人工修订"
    assert preserved.find("mxCell/mxGeometry").get("x") == "741"
    assert "#ff8800" in preserved.find("mxCell").get("style")
    assert len(saved_model.findall(".//mxCell[@edge='1']")) == len(
        root.findall(".//mxCell[@edge='1']")
    ) + len(model.findall(".//mxCell[@edge='1']"))
    svg = client.get(f"{endpoint}/export/svg")
    assert "人工修订" in svg.text and "手动添加" not in svg.text

    doc = client.post("/api/editor/docs", json={"title": "图纸同步测试"}).json()
    updated = client.put(
        f"/api/editor/docs/{doc['id']}",
        json={
            "title": doc["title"],
            "blocks": [
                {
                    "id": "img",
                    "type": "image",
                    "diagram_id": generated["id"],
                    "image_url": f"{endpoint}/export/svg",
                },
            ],
        },
    )
    assert updated.status_code == 200, updated.text
    assert (
        client.get(f"/api/editor/docs/{doc['id']}").json()["blocks"][0]["diagram_id"]
        == generated["id"]
    )


def test_model_refines_latest_saved_canvas(client, monkeypatch):
    generated = client.post("/api/diagrams/generate", json={"prompt": "A -> B"}).json()
    url = f"/api/diagrams/{generated['id']}"
    xml = (
        '<mxGraphModel><root><mxCell id="0"/><mxCell id="1" parent="0"/>'
        '<mxCell id="hand" value="手动模块" vertex="1" parent="1">'
        '<mxGeometry x="100" y="240" width="90" height="40" as="geometry"/>'
        "</mxCell></root></mxGraphModel>"
    )
    saved = client.put(url, json={"xml": xml})
    assert saved.status_code == 200, saved.text

    def answer(_, instructions, data):
        assert data["pages"][0]["cells"][0]["label"] == "手动模块"
        return {"edits": [{"action": "move", "page": 1, "id": "hand", "x": 300}]}

    monkeypatch.setattr(diagram_studio, "deepseek_client", lambda: object())
    monkeypatch.setattr(diagram_studio.ai_json, "ask", answer)
    response = client.post(
        f"{url}/refine", json={"instruction": "请将手动模块往右移动一些"}
    )
    assert response.status_code == 200, response.text
    geometry = ET.fromstring(response.json()["xml"]).find(
        ".//mxCell[@id='hand']/mxGeometry"
    )
    assert float(geometry.get("x")) == 300 and geometry.get("y") == "240"
