from fastapi.testclient import TestClient
from app.main import create_app
from app import ai_editor


def test_knowledge_isolation_search_and_ghost_context(tmp_path, monkeypatch):
    monkeypatch.setenv('AI_EDITOR_DATA_DIR', str(tmp_path))
    monkeypatch.setenv('AI_EDITOR_API_KEY', '')
    with TestClient(create_app()) as client:
        kb = client.post('/api/knowledge-bases', json={'name': '项目资料'}).json()['id']
        uploaded = client.post(f'/api/knowledge-bases/{kb}/files', files={
            'file': ('source.txt', '蓝鲸项目使用太阳能供电，验收周期为三十天。'.encode(), 'text/plain')
        })
        assert uploaded.status_code == 200
        file_id = uploaded.json()['id']
        assert client.get('/api/knowledge-bases/default/files').json() == []
        results = client.post(f'/api/knowledge-bases/{kb}/search', json={'question': '蓝鲸项目供电方式'}).json()
        assert results[0]['name'] == 'source.txt'
        assert '太阳能' in results[0]['source_text']
        assert client.get(f'/api/knowledge-bases/{kb}/files/{file_id}/chunks').json()

        class FakeModel:
            def stream(self, messages):
                assert '太阳能' in messages[1][1]
                return iter([])

        events = list(ai_editor.stream_ghost_text(ai_editor.GhostStreamRequest(
            doc_id='doc_welcome', block_id='p', kb_id=kb, heading='蓝鲸项目'
        ), database=True, client=FakeModel()))
        assert 'done' in events[-1]
        assert client.delete(f'/api/knowledge-bases/{kb}/files/{file_id}').status_code == 200
        assert client.delete(f'/api/knowledge-bases/{kb}').status_code == 200
        assert client.get(f'/api/knowledge-bases/{kb}/files').status_code == 404


def test_configuration_never_returns_api_key(tmp_path, monkeypatch):
    monkeypatch.setenv('AI_EDITOR_DATA_DIR', str(tmp_path))
    sentinel = 'test-only-credential-never-return'
    monkeypatch.setenv('AI_EDITOR_API_KEY', sentinel)
    with TestClient(create_app()) as client:
        response = client.get('/api/config')
        assert response.json()['configured'] is True
        assert sentinel not in response.text
        assert 'api_key' not in response.text.lower()


def test_upload_limits_and_invalid_identifiers(tmp_path, monkeypatch):
    monkeypatch.setenv('AI_EDITOR_DATA_DIR', str(tmp_path))
    monkeypatch.setenv('AI_EDITOR_API_KEY', '')
    with TestClient(create_app()) as client:
        assert client.post('/api/knowledge-bases/default/files', files={'file': ('a.exe', b'content')}).status_code == 400
        assert client.post('/api/knowledge-bases/default/files', files={'file': ('a.txt', b'')}).status_code == 400
        assert client.get('/api/knowledge-bases/bad.id/files').status_code == 400
        assert client.get('/api/editor/docs/missing').status_code == 404
