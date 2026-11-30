from datetime import datetime, timezone

from app.config import get_settings
from app.database import SessionLocal
from app.demo import seed_demo
from app.models import Survey, Vote

ADMIN = "+79990000000"
RESIDENT = "+79141110001"
NEIGHBOUR = "+79141110002"
IDEA = {"title": "Фонари во дворе", "description": "Во дворе нет освещения зимой.", "district_id": 1}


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
    issued = client.post("/api/auth/request-code", json={"phone": ADMIN}).json()
    assert "dev_code" not in issued
    assert client.post("/api/auth/verify-code", json={"phone": ADMIN, "code": "1234"}).status_code == 401
    assert me(client, login(ADMIN, code="7351"))["role"] == "admin"
    assert me(client, login(RESIDENT))["role"] == "user"


def test_relogin_keeps_district_and_unknown_district_is_rejected(client, login):
    client.post("/api/auth/request-code", json={"phone": RESIDENT})
    bad = client.post("/api/auth/verify-code", json={"phone": RESIDENT, "code": "1234", "district_id": 999})
    assert bad.status_code == 404
    login(RESIDENT, district_id=3)
    assert me(client, login(RESIDENT, district_id=1))["district_id"] == 3


def test_districts_match_database_ids(client):
    districts = client.get("/api/districts").json()
    assert len(districts) == 15
    assert districts[3] == {"id": 4, "code": "oktyabrsky", "name": "Октябрьский округ", "group": "cities"}
    assert {item["group"] for item in districts} == {"cities", "micro", "villages", "nasleg"}


def test_full_initiative_cycle(client, login):
    admin = login(ADMIN, district_id=1)
    author = login(RESIDENT, district_id=1)
    neighbour = login(NEIGHBOUR, district_id=1)
    outsider = login("+79141110003", district_id=2)
    idea_id = client.post("/api/ideas", json=IDEA, headers=author).json()["id"]
    status_url = f"/api/admin/ideas/{idea_id}/status"

    assert client.get("/api/ideas").json() == []
    assert client.get("/api/ideas", headers=neighbour).json() == []
    assert client.get("/api/ideas", headers=author).json()[0]["status"] == "moderation"
    assert client.patch(status_url, json={"status": "in_progress"}, headers=admin).status_code == 409

    client.post(f"/api/admin/ideas/{idea_id}/moderate", json={"decision": "approve"}, headers=admin)
    assert client.post(f"/api/ideas/{idea_id}/support", headers=outsider).status_code == 403
    assert client.post(f"/api/ideas/{idea_id}/support", headers=author).json()["support_count"] == 1
    listed = client.get("/api/ideas", headers=author).json()[0]
    assert (listed["support_count"], listed["support_threshold"], listed["supported"]) == (1, 2, True)
    assert client.post(f"/api/ideas/{idea_id}/support", headers=author).status_code == 409
    assert client.post(f"/api/ideas/{idea_id}/support", headers=neighbour).json()["status"] == "ready_for_survey"

    survey = client.post("/api/admin/surveys", headers=admin, json={
        "idea_id": idea_id, "title": "Ставим фонари?", "options": [{"text": "Да"}, {"text": "Нет"}],
        "starts_at": "2020-01-01T00:00:00+09:00", "ends_at": "2999-01-01T00:00:00+09:00",
    }).json()
    assert survey["starts_at"].startswith("2019-12-31T15:00:00")
    assert client.get("/api/ideas").json()[0]["survey_id"] == survey["id"]

    ballot = {"survey_id": survey["id"], "option_id": survey["options"][0]["id"]}
    assert client.post("/api/vote", json=ballot, headers=outsider).status_code == 403
    assert client.post("/api/vote", json=ballot, headers=author).status_code == 201
    assert client.post("/api/vote", json=ballot, headers=author).status_code == 409
    assert client.get(f"/api/surveys/{survey['id']}", headers=author).json()["voted_option_id"] == ballot["option_id"]
    assert client.get(f"/api/surveys/{survey['id']}").json()["voted_option_id"] is None
    assert client.get("/api/results", params={"survey_id": survey["id"]}).json()["results"][0]["votes"] == 1

    closed = client.post(f"/api/admin/surveys/{survey['id']}/close", headers=admin).json()
    assert closed["winning_option_id"] == ballot["option_id"]
    assert client.get("/api/surveys").json() == []
    assert len(client.get("/api/surveys", params={"status": "all"}).json()) == 1
    client.patch(status_url, json={"status": "in_progress", "assignee": "Управа"}, headers=admin)
    done = client.patch(status_url, json={"status": "completed", "result_photo_url": "https://example.test/a.jpg"}, headers=admin)
    assert done.status_code == 200
    assert done.json()["assignee"] == "Управа"


def city_survey(client, admin, **extra):
    return client.post("/api/admin/surveys", headers=admin, json={
        "title": "Опрос", "scope": "city", "options": [{"text": "Да"}, {"text": "Нет"}], **extra,
    })


def test_voting_window_is_enforced(client, login):
    admin = login(ADMIN, district_id=1)
    for expected, start, end in ((403, 2999, None), (403, 2000, 2001), (201, 2000, None)):
        survey = city_survey(client, admin).json()
        with SessionLocal() as db:
            row = db.get(Survey, survey["id"])
            row.starts_at = datetime(start, 1, 1, tzinfo=timezone.utc)
            row.ends_at = datetime(end, 1, 1, tzinfo=timezone.utc) if end else None
            db.commit()
        ballot = {"survey_id": survey["id"], "option_id": survey["options"][0]["id"]}
        assert client.post("/api/vote", json=ballot, headers=admin).status_code == expected


def test_survey_end_date_must_be_valid(client, login):
    admin = login(ADMIN, district_id=1)
    assert city_survey(client, admin, ends_at="2020-01-01T00:00:00Z").status_code == 422
    assert city_survey(client, admin, starts_at="2999-02-01T00:00:00Z", ends_at="2999-01-01T00:00:00").status_code == 422
    assert city_survey(client, admin, ends_at="2999-01-01T23:59:59+09:00").status_code == 201


def test_rejected_initiative_can_be_resubmitted(client, login):
    admin = login(ADMIN, district_id=1)
    author = login(RESIDENT, district_id=1)
    idea_id = client.post("/api/ideas", json=IDEA, headers=author).json()["id"]
    client.post(f"/api/admin/ideas/{idea_id}/moderate", json={"decision": "reject", "reason": "Уточните адрес"}, headers=admin)
    assert client.get("/api/ideas", headers=author).json()[0]["reject_reason"] == "Уточните адрес"
    fixed = {**IDEA, "description": "Во дворе дома 12 нет освещения зимой."}
    url = f"/api/ideas/{idea_id}/resubmit"
    assert client.put(url, json=fixed, headers=login(NEIGHBOUR, district_id=1)).status_code == 403
    again = client.put(url, json=fixed, headers=author).json()
    assert (again["status"], again["reject_reason"], again["description"]) == ("moderation", None, fixed["description"])
    assert [i["id"] for i in client.get("/api/admin/moderation/queue", headers=admin).json()] == [idea_id]
    assert client.put(url, json=fixed, headers=author).status_code == 409


def test_result_photo_must_be_a_link(client, login):
    admin = login(ADMIN, district_id=1)
    response = client.patch("/api/admin/ideas/1/status", json={"status": "completed", "result_photo_url": "javascript:alert(1)"}, headers=admin)
    assert response.status_code == 422


def test_demo_seed_fills_empty_database_once(client):
    for _ in range(2):
        with SessionLocal() as db:
            seed_demo(db)
    ideas = client.get("/api/ideas").json()
    assert len(ideas) == 7  # восьмая ждёт проверки и в открытом списке не видна
    assert {idea["topic"] for idea in ideas} >= {"light", "roads", "transport", "yard", "clean", "access"}
    poll = client.get("/api/surveys").json()[0]
    assert poll["id"] == 1  # обязательный по ТЗ активный опрос
    assert len(client.get("/api/surveys", params={"status": "closed"}).json()) == 1
    votes = client.get("/api/results", params={"survey_id": poll["id"]}).json()["results"]
    assert [row["votes"] for row in votes] == [6, 2, 1]


def test_second_device_with_same_phone_is_refused_and_db_keeps_one_vote(client, login):
    admin = login(ADMIN, district_id=1)
    survey = city_survey(client, admin).json()
    ballot = {"survey_id": survey["id"], "option_id": survey["options"][0]["id"]}
    first_device = login(RESIDENT, district_id=1)
    second_device = login("8 (914) 111-00-01")
    assert client.post("/api/vote", json=ballot, headers=first_device).status_code == 201
    ballot["option_id"] = survey["options"][1]["id"]
    assert client.post("/api/vote", json=ballot, headers=second_device).status_code == 409
    with SessionLocal() as db:
        assert db.query(Vote).filter(Vote.survey_id == survey["id"]).count() == 1


def test_backend_serves_the_web_app(client):
    assert "Голос Горожанина" in client.get("/").text
    assert client.get("/js/api.js").status_code == 200
    assert client.get("/api/unknown").status_code == 404


def test_user_list_is_searchable_and_paged(client, login):
    admin = login(ADMIN, district_id=1)
    for n in range(25):
        login(f"+7914555{n:04d}")
    page = client.get("/api/admin/users", params={"limit": 10}, headers=admin).json()
    assert (len(page["items"]), page["total"]) == (10, 26)
    found = client.get("/api/admin/users", params={"q": "8 914 555-00-07"}, headers=admin).json()
    assert [u["phone"] for u in found["items"]] == ["+79145550007"]
    staff = client.get("/api/admin/users", params={"role": "staff"}, headers=admin).json()
    assert [u["phone"] for u in staff["items"]] == [ADMIN]
    assert client.get("/api/admin/users", headers=login(RESIDENT)).status_code == 403


def test_ideas_have_topics_and_can_be_filtered(client, login):
    admin = login(ADMIN, district_id=1)
    author = login(RESIDENT, district_id=1)
    assert client.post("/api/ideas", json={**IDEA, "topic": "space"}, headers=author).status_code == 422
    light = client.post("/api/ideas", json={**IDEA, "topic": "light"}, headers=author).json()
    plain = client.post("/api/ideas", json=IDEA, headers=author).json()
    assert (light["topic"], plain["topic"]) == ("light", "other")
    client.post(f"/api/admin/ideas/{light['id']}/moderate", json={"decision": "approve"}, headers=admin)
    client.post(f"/api/admin/ideas/{plain['id']}/moderate", json={"decision": "approve", "topic": "roads"}, headers=admin)
    ids = lambda topic: [i["id"] for i in client.get("/api/ideas", params={"topic": topic}).json()]
    assert (ids("light"), ids("roads"), ids("yard")) == ([light["id"]], [plain["id"]], [])


def test_moderation_journal(client, login):
    admin = login(ADMIN, district_id=1)
    author = login(RESIDENT, district_id=1)
    idea_id = client.post("/api/ideas", json=IDEA, headers=author).json()["id"]
    client.post(f"/api/admin/ideas/{idea_id}/moderate", json={"decision": "reject", "reason": "Нет адреса"}, headers=admin)
    entry = client.get("/api/admin/actions", headers=admin).json()[0]
    assert (entry["action"], entry["title"], entry["comment"], entry["moderator_phone"]) == ("reject", IDEA["title"], "Нет адреса", ADMIN)
    assert client.get("/api/admin/actions", headers=author).status_code == 403


def test_results_have_percentages(client, login):
    admin = login(ADMIN, district_id=1)
    survey = city_survey(client, admin).json()
    client.post("/api/vote", json={"survey_id": survey["id"], "option_id": survey["options"][0]["id"]}, headers=admin)
    data = client.get("/api/results", params={"survey_id": survey["id"]}).json()
    assert (data["total"], [row["percent"] for row in data["results"]]) == (1, [100, 0])


def test_old_database_gets_topic_column(client):
    from sqlalchemy import inspect, text

    from app.database import engine, upgrade_schema

    with engine.begin() as connection:
        connection.execute(text("DROP INDEX ix_initiatives_topic"))
        connection.execute(text("ALTER TABLE initiatives DROP COLUMN topic"))
    upgrade_schema()
    upgrade_schema()
    assert "topic" in {c["name"] for c in inspect(engine).get_columns("initiatives")}
