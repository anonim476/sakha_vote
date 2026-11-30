from sqlalchemy import inspect

from app.config import get_settings
from app.database import SessionLocal, engine
from app.seed import seed_demo

ADMIN = "+79990000000"
RESIDENT = "+79141110001"


def me(client, headers):
    return client.get("/api/auth/me", headers=headers).json()


def test_code_must_be_requested_and_is_single_use(client):
    body = {"phone": RESIDENT, "code": "1234"}
    assert client.post("/api/auth/verify-code", json=body).status_code == 401
    client.post("/api/auth/request-code", json={"phone": RESIDENT})
    assert client.post("/api/auth/verify-code", json=body).status_code == 200
    assert client.post("/api/auth/verify-code", json=body).status_code == 401


def test_code_is_dropped_after_too_many_attempts(client):
    client.post("/api/auth/request-code", json={"phone": RESIDENT})
    for _ in range(5):
        assert client.post("/api/auth/verify-code", json={"phone": RESIDENT, "code": "0000"}).status_code == 401
    assert client.post("/api/auth/verify-code", json={"phone": RESIDENT, "code": "1234"}).status_code == 401


def test_staff_code_protects_admin(client, login, monkeypatch):
    monkeypatch.setattr(get_settings(), "staff_code", "7351")
    assert "dev_code" not in client.post("/api/auth/request-code", json={"phone": ADMIN}).json()
    assert client.post("/api/auth/verify-code", json={"phone": ADMIN, "code": "1234"}).status_code == 401
    assert me(client, login(ADMIN, code="7351"))["role"] == "admin"
    assert me(client, login(RESIDENT))["role"] == "user"


def test_same_phone_in_any_format_is_one_user(client, login):
    first = me(client, login(RESIDENT, district_id=1))
    second = me(client, login("8 (914) 111-00-01"))
    assert first["id"] == second["id"]


def test_district_binding(client, login):
    client.post("/api/auth/request-code", json={"phone": RESIDENT})
    assert client.post("/api/auth/verify-code", json={"phone": RESIDENT, "code": "1234", "district_id": 999}).status_code == 404
    headers = login(RESIDENT, district_id=3)
    assert me(client, login(RESIDENT, district_id=1))["district_id"] == 3
    assert client.post("/api/auth/district", json={"district_id": 5}, headers=headers).json()["district_id"] == 5
    assert client.post("/api/auth/district", json={"district_id": 999}, headers=headers).status_code == 404


def test_districts_match_database_ids(client):
    districts = client.get("/api/districts").json()
    assert len(districts) == 15
    assert districts[3] == {"id": 4, "code": "oktyabrsky", "name": "Октябрьский округ", "group": "cities"}


def test_one_vote_and_one_support_are_enforced_by_database(client):
    uniques = {table: [tuple(c["column_names"]) for c in inspect(engine).get_unique_constraints(table)] for table in ("votes", "supports", "users")}
    assert ("user_id", "survey_id") in uniques["votes"]
    assert ("user_id", "idea_id") in uniques["supports"]
    assert any(index["column_names"] == ["phone"] and index["unique"] for index in inspect(engine).get_indexes("users"))


def test_seed_creates_example_initiative_and_active_survey(client):
    for _ in range(2):
        with SessionLocal() as db:
            seed_demo(db)
    ideas = client.get("/api/ideas").json()
    assert len(ideas) == 4
    assert "Освещение во дворе дома по ул. Автодорожная, 12" in [idea["title"] for idea in ideas]
    assert [row["votes"] for row in client.get("/api/results", params={"survey_id": 1}).json()["results"]] == [6, 2, 1]
    with SessionLocal() as db:
        from app.models import Survey
        survey = db.get(Survey, 1)
        assert survey.status == "active" and len(survey.options) == 3
