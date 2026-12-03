"""AI-Editor local application."""
import os
from pathlib import Path
from dotenv import load_dotenv
from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

ROOT = Path(__file__).resolve().parent.parent
# Load only this project's environment file, never a parent directory's file.
load_dotenv(ROOT / ".env", override=False)

def create_app():
    from app.ai_editor_api import router as editor_router
    from app.diagram_api import router as diagram_router
    from app.knowledge_api import router as knowledge_router
    application = FastAPI(title="AI-Editor", version="0.1.0")
    application.include_router(editor_router(database=True))
    application.include_router(diagram_router())
    application.include_router(knowledge_router())

    @application.exception_handler(LookupError)
    async def missing(request: Request, exc: LookupError):
        return JSONResponse(status_code=404, content={"detail": str(exc)})

    @application.exception_handler(ValueError)
    async def invalid(request: Request, exc: ValueError):
        return JSONResponse(status_code=400, content={"detail": str(exc)})

    @application.get("/health")
    def health():
        return {"status": "ok"}

    @application.get("/api/config")
    def config():
        return {"configured": bool(os.getenv("AI_EDITOR_API_KEY", "").strip()),
                "model": os.getenv("AI_EDITOR_MODEL", "deepseek-chat")}

    static = ROOT / "app/static/studio"
    if static.is_dir():
        application.mount("/static/studio", StaticFiles(directory=static), name="studio")

    @application.get("/")
    def index():
        if not (static / "index.html").is_file():
            return JSONResponse(status_code=503, content={"detail": "请先运行 npm ci 和 npm run build"})
        return FileResponse(static / "index.html")

    return application

app = create_app()
