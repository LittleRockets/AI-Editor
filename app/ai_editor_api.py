"""FastAPI router for the AI Co-Creation Document Editor."""

from __future__ import annotations

import re

from fastapi import APIRouter, HTTPException, Response
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, StreamingResponse

from app import ai_editor


def router(database=None):
    api = APIRouter(prefix="/api/editor", tags=["ai-editor"])

    @api.get("/docs")
    def list_docs():
        return ai_editor.list_documents()

    @api.post("/docs")
    def create_doc(payload: ai_editor.DocumentCreate):
        return ai_editor.create_document(payload)

    @api.post("/docs/seed-showcase")
    def seed_showcase():
        return ai_editor.seed_showcase_document(overwrite=True)

    @api.get("/docs/{doc_id}")
    def get_doc(doc_id: str):
        return ai_editor.get_document(doc_id)

    @api.put("/docs/{doc_id}")
    def save_doc(doc_id: str, payload: ai_editor.DocumentSave):
        return ai_editor.save_document(doc_id, payload)

    @api.delete("/docs/{doc_id}")
    def delete_doc(doc_id: str):
        return ai_editor.delete_document(doc_id)

    @api.post("/docs/{doc_id}/snapshots")
    def create_snap(doc_id: str, payload: ai_editor.SnapshotCreateRequest):
        return ai_editor.create_snapshot(doc_id, payload.reason)

    @api.post("/docs/{doc_id}/snapshots/{snap_id}/restore")
    def restore_snap(doc_id: str, snap_id: str):
        return ai_editor.restore_snapshot(doc_id, snap_id)

    @api.post("/rewrite")
    async def rewrite(payload: ai_editor.BlockRewriteRequest):
        return await run_in_threadpool(ai_editor.rewrite_block, payload)

    @api.post("/docs/{doc_id}/batch-polish")
    async def batch_polish(doc_id: str, payload: ai_editor.BatchPolishRequest):
        return await run_in_threadpool(ai_editor.batch_polish_document, doc_id, payload)

    @api.post("/ghost-stream")
    def ghost_stream(payload: ai_editor.GhostStreamRequest):
        return StreamingResponse(
            ai_editor.stream_ghost_text(payload, database=database),
            media_type="text/event-stream; charset=utf-8",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    @api.post("/charts/from-selection")
    async def chart_from_selection(payload: ai_editor.SelectionChartRequest):
        chart_data = await run_in_threadpool(ai_editor.parse_selection_to_chart_data, payload.selection_text)
        style = ai_editor.ChartStyle(
            chart_type=payload.preferred_type or chart_data.suggested_type,
            title=chart_data.title or "数据对比图",
            ylabel=f"数值（{chart_data.unit}）" if chart_data.unit else "",
        )
        rendered = await run_in_threadpool(ai_editor.render_chart_png, payload.doc_id, chart_data, style)
        return {
            "chart_data": chart_data.model_dump(),
            "chart_style": style.model_dump(),
            "chart_url": rendered["chart_url"],
            "filename": rendered["filename"],
        }

    @api.post("/charts/render")
    async def render_chart(payload: ai_editor.ChartRenderRequest):
        rendered = await run_in_threadpool(
            ai_editor.render_chart_png,
            payload.doc_id,
            payload.chart_data,
            payload.chart_style,
        )
        return {
            "chart_data": payload.chart_data.model_dump(),
            "chart_style": payload.chart_style.model_dump(),
            "chart_url": rendered["chart_url"],
            "filename": rendered["filename"],
        }

    @api.post("/docs/{doc_id}/assets")
    async def upload_asset(doc_id: str, payload: ai_editor.AssetUploadRequest):
        return await run_in_threadpool(
            ai_editor.save_data_url_asset, doc_id, payload.data_url
        )

    @api.get("/assets/{doc_id}/{filename}")
    def get_asset(doc_id: str, filename: str):
        safe = re.sub(r"[^a-zA-Z0-9._-]", "", filename)
        path = ai_editor.assets_dir(doc_id) / safe
        if not path.is_file():
            raise HTTPException(404, "图表资源不存在")
        return FileResponse(path, media_type="image/png", headers={"Cache-Control": "no-store"})

    @api.get("/docs/{doc_id}/export/{fmt}")
    async def export_doc(doc_id: str, fmt: str):
        if fmt == "md":
            content = ai_editor.export_markdown(doc_id)
            return Response(
                content,
                media_type="text/markdown; charset=utf-8",
                headers={"Content-Disposition": f'attachment; filename="{doc_id}.md"'},
            )
        if fmt == "docx":
            data = await run_in_threadpool(ai_editor.export_docx, doc_id)
            return Response(
                data,
                media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                headers={"Content-Disposition": f'attachment; filename="{doc_id}.docx"'},
            )
        if fmt == "pdf":
            data = await run_in_threadpool(ai_editor.export_pdf, doc_id)
            return Response(
                data,
                media_type="application/pdf",
                headers={"Content-Disposition": f'attachment; filename="{doc_id}.pdf"'},
            )
        raise HTTPException(404, "不支持的导出格式")

    return api
