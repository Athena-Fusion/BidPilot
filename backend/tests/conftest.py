import pytest
from httpx import AsyncClient
from backend.services import workspace


@pytest.fixture(autouse=True)
def isolated_project_store(tmp_path, monkeypatch):
    monkeypatch.setattr("backend.services.project_store.OUTPUT_DIR", tmp_path)
    monkeypatch.setattr("backend.services.export_service.OUTPUT_DIR", tmp_path)


@pytest.fixture
def private_client():
    token = workspace.provision("文件负责人")

    class PrivateClient(AsyncClient):
        def __init__(self, **kwargs):
            super().__init__(headers={"Authorization": "Bearer " + token}, **kwargs)

    return PrivateClient
