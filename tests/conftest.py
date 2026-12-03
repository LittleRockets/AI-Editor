import pytest


@pytest.fixture(autouse=True)
def isolated_model_config(tmp_path, monkeypatch):
    # Tests never read or write an actual user's model configuration.
    monkeypatch.setenv("AI_EDITOR_CONFIG_FILE", str(tmp_path / ".env"))
