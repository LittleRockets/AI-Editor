"""Local model settings. Credentials are write-only through the API."""
import os
import tempfile
import threading
from pathlib import Path
from urllib.parse import urlsplit

from dotenv import dotenv_values, set_key
from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field, SecretStr, field_validator

ROOT = Path(__file__).resolve().parents[1]
LOCK = threading.Lock()
DEFAULT_URL = "https://api.deepseek.com"
DEFAULT_MODEL = "deepseek-chat"


def config_file() -> Path:
    # Docker points this into the persistent data volume; native runs use project .env.
    return Path(os.getenv("AI_EDITOR_CONFIG_FILE") or ROOT / ".env")


def model_settings() -> dict[str, str]:
    values = {
        "AI_EDITOR_API_KEY": os.getenv("AI_EDITOR_API_KEY", ""),
        "AI_EDITOR_BASE_URL": os.getenv("AI_EDITOR_BASE_URL", DEFAULT_URL),
        "AI_EDITOR_MODEL": os.getenv("AI_EDITOR_MODEL", DEFAULT_MODEL),
    }
    path = config_file()
    if path.is_file():
        saved = dotenv_values(path, encoding="utf-8", interpolate=False)
        for name in values:
            if saved.get(name) is not None:
                values[name] = saved[name]
    return values


def public_settings() -> dict:
    values = model_settings()
    return {
        "configured": bool(values["AI_EDITOR_API_KEY"].strip()),
        "base_url": values["AI_EDITOR_BASE_URL"] or DEFAULT_URL,
        "model": values["AI_EDITOR_MODEL"] or DEFAULT_MODEL,
    }


class ModelSettingsUpdate(BaseModel):
    api_key: SecretStr | None = Field(default=None, repr=False)
    base_url: str = Field(default=DEFAULT_URL, min_length=1, max_length=2048)
    model: str = Field(default=DEFAULT_MODEL, min_length=1, max_length=120)

    @field_validator("api_key")
    @classmethod
    def validate_key(cls, value):
        if value is not None:
            raw = value.get_secret_value()
            if len(raw) > 4096 or any(char in raw for char in "\r\n\0"):
                raise ValueError("API Key 格式无效，请输入单行密钥")
        return value

    @field_validator("base_url")
    @classmethod
    def validate_url(cls, value):
        value = value.strip().rstrip("/")
        try:
            parsed = urlsplit(value)
            valid = (parsed.scheme in {"http", "https"} and parsed.hostname
                     and not parsed.username and not parsed.password
                     and not parsed.query and not parsed.fragment)
            _ = parsed.port
        except ValueError:
            valid = False
        if not valid or any(char.isspace() for char in value) or "\0" in value:
            raise ValueError("请输入有效的 HTTP/HTTPS API 地址，不要在地址中填写密钥")
        return value

    @field_validator("model")
    @classmethod
    def validate_model(cls, value):
        if not value.strip() or any(char in value for char in "\r\n\0"):
            raise ValueError("请输入有效的模型名称")
        return value.strip()


def save_settings(payload: ModelSettingsUpdate) -> dict:
    with LOCK:
        values = model_settings()
        key = payload.api_key.get_secret_value().strip() if payload.api_key else ""
        if key:
            values["AI_EDITOR_API_KEY"] = key
        if not values["AI_EDITOR_API_KEY"].strip():
            raise HTTPException(400, "首次配置请填写自己的 API Key")
        values["AI_EDITOR_BASE_URL"] = payload.base_url
        values["AI_EDITOR_MODEL"] = payload.model
        path = config_file()
        temporary = None
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            descriptor, name = tempfile.mkstemp(prefix=".ai-editor-config-", dir=path.parent)
            temporary = Path(name)
            with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as stream:
                if path.is_file():
                    stream.write(path.read_text(encoding="utf-8"))
            for name, value in values.items():
                set_key(temporary, name, value, quote_mode="always", encoding="utf-8")
            temporary.chmod(0o600)
            os.replace(temporary, path)
        except OSError:
            raise HTTPException(500, "无法保存配置，请检查配置目录的写入权限") from None
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)
    return public_settings()


def router():
    api = APIRouter(prefix="/api/config", tags=["settings"])

    @api.get("")
    def get_config():
        return public_settings()

    @api.put("")
    def update_config(payload: ModelSettingsUpdate, request: Request):
        origin = request.headers.get("origin")
        host = urlsplit("http://" + request.headers.get("host", "")).hostname
        if origin:
            parsed = urlsplit(origin)
            local = {"localhost", "127.0.0.1", "::1"}
            if parsed.netloc != request.headers.get("host") and not (parsed.hostname in local and host in local):
                raise HTTPException(403, "请在应用页面中保存模型设置")
        if request.headers.get("sec-fetch-site") == "cross-site":
            raise HTTPException(403, "不允许跨站修改模型设置")
        return save_settings(payload)

    return api
