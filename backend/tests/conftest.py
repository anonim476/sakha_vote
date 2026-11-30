import os
import tempfile
from pathlib import Path

# Настройки читаются при импорте app, поэтому окружение задаётся до него.
_db = Path(tempfile.mkdtemp(prefix="golos-test-")) / "test.db"
os.environ.update(
    DATABASE_URL=f"sqlite:///{_db.as_posix()}",
    ADMIN_PHONES="+79990000000",
    DEBUG="true",
    DEMO_CODE="1234",
    STAFF_CODE="",
    DEMO_DATA="false",
    SUPPORT_THRESHOLD="2",
)

import pytest
from fastapi.testclient import TestClient

from app.database import Base, engine
from app.main import app
from app.routers.auth import _codes


@pytest.fixture
def client():
    Base.metadata.drop_all(bind=engine)
    _codes.clear()
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def login(client):
    def _login(phone, district_id=None, code="1234"):
        assert client.post("/api/auth/request-code", json={"phone": phone}).status_code == 200
        response = client.post("/api/auth/verify-code", json={"phone": phone, "code": code, "district_id": district_id})
        assert response.status_code == 200, response.text
        return {"Authorization": "Bearer " + response.json()["access_token"]}

    return _login
