from unittest.mock import patch

from dotenv import dotenv_values
from fastapi.testclient import TestClient

from app.main import create_app
from app import settings, knowledge


def test_first_save_hot_reload_and_restart(tmp_path, monkeypatch):
    path = tmp_path / "persistent" / ".env"
    monkeypatch.setenv("AI_EDITOR_CONFIG_FILE", str(path))
    monkeypatch.setenv("AI_EDITOR_API_KEY", "")
    sentinel = "test-only-settings-credential"
    with TestClient(create_app()) as client:
        assert not client.get("/api/config").json()["configured"]
        assert not path.exists()
        response = client.put("/api/config", json={"api_key": sentinel, "base_url": "https://example.com/v1/", "model": "custom-model"})
        assert response.status_code == 200
        assert response.json() == {"configured": True, "base_url": "https://example.com/v1", "model": "custom-model"}
        assert sentinel not in response.text
        assert sentinel not in client.get("/api/config").text
        assert dotenv_values(path)["AI_EDITOR_API_KEY"] == sentinel
        with patch.object(knowledge, "ChatOpenAI") as model:
            knowledge.deepseek_client()
            assert model.call_args.kwargs["api_key"] == sentinel
            assert model.call_args.kwargs["model"] == "custom-model"
    # A new application must load the persisted file without process environment updates.
    with TestClient(create_app()) as client:
        assert client.get("/api/config").json()["configured"] is True


def test_blank_preserves_key_and_existing_environment_lines(tmp_path, monkeypatch):
    path = tmp_path / ".env"
    monkeypatch.setenv("AI_EDITOR_CONFIG_FILE", str(path))
    sentinel = "test-only-quoted-'-$-#-secret"
    path.write_text("AI_EDITOR_PORT=8001\n# user preference\nAI_EDITOR_DATA_DIR=data\n", encoding="utf-8")
    with TestClient(create_app()) as client:
        assert client.put("/api/config", json={"api_key": sentinel}).status_code == 200
        assert client.put("/api/config", json={"api_key": "", "model": "another-model"}).status_code == 200
        assert client.put("/api/config", json={"api_key": None}).status_code == 200
        saved = dotenv_values(path, interpolate=False)
        assert saved["AI_EDITOR_API_KEY"] == sentinel
        assert saved["AI_EDITOR_PORT"] == "8001"
        assert "# user preference" in path.read_text(encoding="utf-8")
        replacement = client.put("/api/config", json={"api_key": "test-only-replacement"})
        assert replacement.status_code == 200
        assert dotenv_values(path)["AI_EDITOR_API_KEY"] == "test-only-replacement"


def test_settings_reject_invalid_inputs_without_echoing_credentials(monkeypatch):
    monkeypatch.setenv("AI_EDITOR_API_KEY", "")
    sentinel = "test-only-validation-secret"
    with TestClient(create_app()) as client:
        assert client.put("/api/config", json={"api_key": ""}).status_code == 400
        invalid = [
            {"api_key": sentinel, "base_url": "file:///tmp/config"},
            {"api_key": sentinel, "base_url": "https://user:password@example.com"},
            {"api_key": sentinel, "base_url": "https://example.com?key=" + sentinel},
            {"api_key": sentinel + "\nINJECTED=1"},
            {"api_key": {"value": sentinel}},
            {"api_key": sentinel, "model": "\nBAD=1"},
        ]
        for payload in invalid:
            response = client.put("/api/config", json=payload)
            assert response.status_code == 422
            assert sentinel not in response.text
            assert '"input"' not in response.text
        assert not settings.config_file().exists()


def test_settings_block_cross_site_requests(monkeypatch):
    monkeypatch.setenv("AI_EDITOR_API_KEY", "")
    with TestClient(create_app()) as client:
        response = client.put("/api/config", json={"api_key": "test-only-cross-site"}, headers={"Origin": "https://unrelated.example"})
        assert response.status_code == 403
        assert not settings.config_file().exists()


def test_save_failure_preserves_previous_file(tmp_path, monkeypatch):
    path = tmp_path / ".env"
    monkeypatch.setenv("AI_EDITOR_CONFIG_FILE", str(path))
    path.write_text("AI_EDITOR_API_KEY='test-only-original'\n", encoding="utf-8")
    previous = path.read_bytes()
    with TestClient(create_app()) as client, patch.object(settings.os, "replace", side_effect=PermissionError("private detail")):
        response = client.put("/api/config", json={"api_key": "test-only-new"})
        assert response.status_code == 500
        assert "private detail" not in response.text
    assert path.read_bytes() == previous
    assert not list(tmp_path.glob(".ai-editor-config-*"))
