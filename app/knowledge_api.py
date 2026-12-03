"""Independent local knowledge bases; no bundled user data."""
import os
import re
import sqlite3
from pathlib import Path
from uuid import uuid4
from contextlib import contextmanager

from fastapi import APIRouter, HTTPException, UploadFile
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field
from app.knowledge import KnowledgeStore, MAX_UPLOAD_BYTES, deepseek_client

def root():
    path = Path(os.getenv("AI_EDITOR_DATA_DIR", "data")) / "knowledge"
    path.mkdir(parents=True, exist_ok=True)
    return path

@contextmanager
def connect():
    conn = sqlite3.connect(root() / "catalog.sqlite3")
    conn.row_factory = sqlite3.Row
    conn.execute("CREATE TABLE IF NOT EXISTS bases (id TEXT PRIMARY KEY, name TEXT NOT NULL)")
    conn.execute("INSERT OR IGNORE INTO bases VALUES ('default', '默认知识库')")
    conn.commit()
    try:
        with conn:
            yield conn
    finally:
        conn.close()

def store(identifier):
    if not re.fullmatch(r"[a-zA-Z0-9_-]{1,80}", identifier):
        raise HTTPException(400, "非法知识库编号")
    with connect() as conn:
        if not conn.execute("SELECT id FROM bases WHERE id=?", (identifier,)).fetchone():
            raise HTTPException(404, "知识库不存在")
    return KnowledgeStore(root() / (identifier + ".sqlite3"))

def retrieve(identifier, question, limit=5):
    return [{**hit, "text": hit["source_text"]} for hit in store(identifier).retrieve(question, limit=limit)]

class BaseCreate(BaseModel):
    name: str = Field(min_length=1, max_length=100)

class Search(BaseModel):
    question: str = Field(min_length=1, max_length=4000)

def router():
    api = APIRouter(prefix="/api/knowledge-bases", tags=["knowledge"])

    @api.get("")
    def list_bases():
        with connect() as conn:
            return [dict(row) for row in conn.execute("SELECT * FROM bases ORDER BY rowid")]

    @api.post("")
    def create(payload: BaseCreate):
        identifier = "kb_" + uuid4().hex[:12]
        with connect() as conn:
            conn.execute("INSERT INTO bases VALUES (?, ?)", (identifier, payload.name))
        return {"id": identifier, "name": payload.name}

    @api.delete("/{identifier}")
    def delete(identifier: str):
        store(identifier)
        if identifier == "default":
            raise HTTPException(400, "默认知识库不能删除")
        with connect() as conn:
            conn.execute("DELETE FROM bases WHERE id=?", (identifier,))
        (root() / (identifier + ".sqlite3")).unlink(missing_ok=True)
        return {"deleted": identifier}

    @api.get("/{identifier}/files")
    def files(identifier: str):
        return store(identifier).list_files()

    @api.post("/{identifier}/files")
    async def upload(identifier: str, file: UploadFile):
        content = await file.read(MAX_UPLOAD_BYTES + 1)
        try:
            return await run_in_threadpool(store(identifier).add_file, file.filename or "upload.txt", content, deepseek_client())
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        except Exception as exc:
            raise HTTPException(502, "知识处理失败，请检查本地模型配置后重试") from exc

    @api.get("/{identifier}/files/{file_id}/chunks")
    def chunks(identifier: str, file_id: str):
        return store(identifier).list_knowledge(file_id)

    @api.delete("/{identifier}/files/{file_id}")
    def remove_file(identifier: str, file_id: str):
        if not store(identifier).delete_file(file_id):
            raise HTTPException(404, "文件不存在")
        return {"deleted": file_id}

    @api.post("/{identifier}/search")
    def search(identifier: str, payload: Search):
        return retrieve(identifier, payload.question)

    return api
