"""REST API endpoints for AI-Editor Draw.io Diagram Studio."""

from __future__ import annotations

from urllib.parse import quote

from fastapi import APIRouter, HTTPException, Response

from app import diagram_studio


def router() -> APIRouter:
    api = APIRouter(prefix="/api/diagrams", tags=["diagrams"])

    @api.get("")
    def list_all():
        return diagram_studio.list_diagrams()

    @api.post("/generate")
    def generate(payload: diagram_studio.DiagramGenerateRequest):
        try:
            return diagram_studio.generate_diagram(payload)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc

    @api.get("/{identifier}")
    def detail(identifier: str):
        try:
            return diagram_studio.get_diagram(identifier)
        except LookupError as exc:
            raise HTTPException(404, str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc

    @api.post("/{identifier}/refine")
    def refine(identifier: str, payload: diagram_studio.DiagramRefineRequest):
        try:
            return diagram_studio.refine_diagram(identifier, payload)
        except diagram_studio.DiagramConflict as exc:
            raise HTTPException(409, str(exc)) from exc
        except LookupError as exc:
            raise HTTPException(404, str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc

    @api.put("/{identifier}")
    def update(identifier: str, payload: diagram_studio.DiagramUpdateRequest):
        try:
            return diagram_studio.update_diagram(identifier, payload)
        except diagram_studio.DiagramConflict as exc:
            raise HTTPException(409, str(exc)) from exc
        except LookupError as exc:
            raise HTTPException(404, str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc

    @api.delete("/{identifier}")
    def remove(identifier: str):
        try:
            return diagram_studio.delete_diagram(identifier)
        except LookupError as exc:
            raise HTTPException(404, str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc

    @api.get("/{identifier}/export/{fmt}")
    def export(identifier: str, fmt: str):
        try:
            rec = diagram_studio.get_diagram(identifier)
        except LookupError as exc:
            raise HTTPException(404, str(exc)) from exc
        safe_title = quote(f"{rec.get('title') or identifier}")
        if fmt == "drawio":
            return Response(
                rec["xml"].encode("utf-8"),
                media_type="application/xml",
                headers={
                    "Content-Disposition": f"attachment; filename*=UTF-8''{safe_title}.drawio"
                },
            )
        if fmt == "svg":
            return Response(
                rec["svg"].encode("utf-8"),
                media_type="image/svg+xml",
                headers={
                    "Content-Disposition": f"inline; filename*=UTF-8''{safe_title}.svg",
                    "Cache-Control": "no-store",
                    "Content-Security-Policy": "sandbox; default-src 'none'; style-src 'unsafe-inline'; img-src data:",
                    "X-Content-Type-Options": "nosniff",
                },
            )
        raise HTTPException(400, "支持导出格式：drawio、svg")

    return api
