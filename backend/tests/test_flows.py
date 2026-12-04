from datetime import datetime, timezone

from app.config import get_settings
from app.database import SessionLocal
from app.demo import seed_demo
from app.models import Initiative, Survey, Vote

ADMIN = "+79990000000"
RESIDENT = "+79141110001"
NEIGHBOUR = "+79141110002"
IDEA = {"title": "Фонари во дворе", "description": "Во дворе нет освещения зимой.", "district_id": 1}


def me(client, headers):
    return client.get("/api/auth/me", headers=headers).json()


def test_code_must_be_requested_and_is_single_use(client):
    body = {"phone": RESIDENT, "code": "1234", "adult": True, "consent": True}
    assert client.post("/api/auth/verify-code", json=body).status_code == 401
    client.post("/api/auth/request-code", json={"phone": RESIDENT})
    assert client.post("/api/auth/verify-code", json=body).status_code == 200
    assert client.post("/api/auth/verify-code", json=body).status_code == 401


def test_code_is_dropped_after_too_many_attempts(client):
    client.post("/api/auth/request-code", json={"phone": RESIDENT})
    for _ in range(5):
        assert client.post("/api/auth/verify-code", json={"phone": RESIDENT, "code": "0000"}).status_code == 401
    assert client.post("/api/auth/verify-code", json={"phone": RESIDENT, "code": "1234"}).status_code == 429


def test_staff_code_protects_admin(client, login, monkeypatch):
    monkeypatch.setattr(get_settings(), "staff_code", "7351")
    issued = client.post("/api/auth/request-code", json={"phone": ADMIN}).json()
    assert "dev_code" not in issued
    assert client.post("/api/auth/verify-code", json={"phone": ADMIN, "code": "1234"}).status_code == 401
    assert me(client, login(ADMIN, code="7351"))["role"] == "admin"
    assert me(client, login(RESIDENT))["role"] == "user"


def test_relogin_keeps_district_and_unknown_district_is_rejected(client, login):
    client.post("/api/auth/request-code", json={"phone": RESIDENT})
    bad = client.post("/api/auth/verify-code", json={"phone": RESIDENT, "code": "1234", "district_id": 999, "adult": True, "consent": True})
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
    assert len(ideas) == 21  # ещё одна ждёт проверки и в открытом списке не видна
    assert len({idea["district_id"] for idea in ideas}) == 15  # идеи есть во всех округах
    assert {idea["topic"] for idea in ideas} == {"urban", "roads_utilities", "education", "culture", "sport_social", "economy"}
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
    light = client.post("/api/ideas", json={**IDEA, "topic": "urban"}, headers=author).json()
    plain = client.post("/api/ideas", json=IDEA, headers=author).json()
    assert (light["topic"], plain["topic"]) == ("urban", "other")
    client.post(f"/api/admin/ideas/{light['id']}/moderate", json={"decision": "approve"}, headers=admin)
    client.post(f"/api/admin/ideas/{plain['id']}/moderate", json={"decision": "approve", "topic": "roads_utilities"}, headers=admin)
    ids = lambda topic: [i["id"] for i in client.get("/api/ideas", params={"topic": topic}).json()]
    assert (ids("urban"), ids("roads_utilities"), ids("culture")) == ([light["id"]], [plain["id"]], [])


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


def test_district_cannot_be_changed_for_30_days(client, login, monkeypatch):
    headers = login(RESIDENT)
    url = "/api/auth/district"
    first = client.post(url, json={"district_id": 1}, headers=headers).json()
    assert first["district_locked_until"] is not None
    assert client.post(url, json={"district_id": 2}, headers=headers).status_code == 409
    assert client.post(url, json={"district_id": 1}, headers=headers).status_code == 200
    assert client.get("/api/auth/me", headers=headers).json()["district_id"] == 1
    admin = login(ADMIN, district_id=1)
    assert client.post(url, json={"district_id": 2}, headers=admin).status_code == 200
    assert client.post(url, json={"district_id": 3}, headers=admin).status_code == 200
    monkeypatch.setattr(get_settings(), "district_lock_days", 0)
    assert client.post(url, json={"district_id": 2}, headers=headers).json()["district_id"] == 2


def test_vote_hopping_between_districts_is_blocked(client, login):
    admin = login(ADMIN, district_id=1)
    resident = login(RESIDENT, district_id=1)
    surveys = [client.post("/api/admin/surveys", headers=admin, json={"title": f"Опрос {n}", "district_id": n, "options": [{"text": "Да"}, {"text": "Нет"}]}).json() for n in (1, 2)]
    ballot = lambda s: {"survey_id": s["id"], "option_id": s["options"][0]["id"]}
    assert client.post("/api/vote", json=ballot(surveys[0]), headers=resident).status_code == 201
    assert client.post("/api/auth/district", json={"district_id": 2}, headers=resident).status_code == 409
    assert client.post("/api/vote", json=ballot(surveys[1]), headers=resident).status_code == 403


def test_idea_can_be_submitted_for_another_district(client, login):
    admin = login(ADMIN, district_id=1)
    author = login(RESIDENT, district_id=1)
    neighbour = login(NEIGHBOUR, district_id=6)
    idea_id = client.post("/api/ideas", json={**IDEA, "district_id": 6}, headers=author).json()["id"]
    assert client.post("/api/ideas", json={**IDEA, "district_id": 999}, headers=author).status_code == 404
    client.post(f"/api/admin/ideas/{idea_id}/moderate", json={"decision": "approve"}, headers=admin)
    assert client.post(f"/api/ideas/{idea_id}/support", headers=author).status_code == 403
    assert client.post(f"/api/ideas/{idea_id}/support", headers=neighbour).status_code == 200


def test_old_users_table_gets_district_changed_at(client):
    from sqlalchemy import inspect, text

    from app.database import engine, upgrade_schema

    with engine.begin() as connection:
        connection.execute(text("ALTER TABLE users DROP COLUMN district_changed_at"))
    upgrade_schema()
    assert "district_changed_at" in {c["name"] for c in inspect(engine).get_columns("users")}


def test_old_topics_are_renamed_on_upgrade(client, login):
    from sqlalchemy import text

    from app.database import engine, upgrade_schema

    author = login(RESIDENT, district_id=1)
    ids = [client.post("/api/ideas", json=IDEA, headers=author).json()["id"] for _ in range(3)]
    with engine.begin() as connection:
        for idea_id, old in zip(ids, ("light", "clean", "access")):
            connection.execute(text("UPDATE initiatives SET topic = :t WHERE id = :i"), {"t": old, "i": idea_id})
    upgrade_schema()
    assert [i["topic"] for i in client.get("/api/ideas", headers=author).json()][::-1] == ["urban", "roads_utilities", "sport_social"]


def test_new_user_must_confirm_age(client):
    client.post("/api/auth/request-code", json={"phone": RESIDENT})
    body = {"phone": RESIDENT, "code": "1234"}
    assert client.post("/api/auth/verify-code", json=body).status_code == 422
    assert client.post("/api/auth/verify-code", json={**body, "adult": True, "consent": True}).status_code == 200
    client.post("/api/auth/request-code", json={"phone": RESIDENT})
    assert client.post("/api/auth/verify-code", json=body).status_code == 200  # уже зарегистрирован


def test_author_can_edit_idea_before_moderator_sees_it(client, login, monkeypatch):
    monkeypatch.setattr(get_settings(), "edit_window_minutes", 30)
    admin = login(ADMIN, district_id=1)
    author = login(RESIDENT, district_id=1)
    idea = client.post("/api/ideas", json=IDEA, headers=author).json()
    assert idea["editable_until"] is not None
    assert client.get("/api/admin/moderation/queue", headers=admin).json() == []
    assert client.post(f"/api/admin/ideas/{idea['id']}/moderate", json={"decision": "approve"}, headers=admin).status_code == 409
    fixed = {**IDEA, "title": "Фонари во дворе дома 12", "district_id": 2, "topic": "urban"}
    edited = client.put(f"/api/ideas/{idea['id']}/edit", json=fixed, headers=author).json()
    assert (edited["title"], edited["district_id"]) == (fixed["title"], 2)
    assert client.put(f"/api/ideas/{idea['id']}/edit", json=fixed, headers=login(NEIGHBOUR, district_id=1)).status_code == 403
    sent = client.post(f"/api/ideas/{idea['id']}/send", headers=author).json()
    assert sent["editable_until"] is None
    assert [i["id"] for i in client.get("/api/admin/moderation/queue", headers=admin).json()] == [idea["id"]]
    assert client.put(f"/api/ideas/{idea['id']}/edit", json=fixed, headers=author).status_code == 409
    assert client.post(f"/api/ideas/{idea['id']}/send", headers=author).status_code == 409


def test_idea_reaches_moderator_after_edit_window(client, login, monkeypatch):
    from datetime import timedelta

    monkeypatch.setattr(get_settings(), "edit_window_minutes", 30)
    admin = login(ADMIN, district_id=1)
    author = login(RESIDENT, district_id=1)
    idea_id = client.post("/api/ideas", json=IDEA, headers=author).json()["id"]
    with SessionLocal() as db:
        row = db.get(Initiative, idea_id)
        row.created_at = row.created_at - timedelta(minutes=31)
        db.commit()
    assert [i["id"] for i in client.get("/api/admin/moderation/queue", headers=admin).json()] == [idea_id]
    assert client.put(f"/api/ideas/{idea_id}/edit", json=IDEA, headers=author).status_code == 409
    assert client.post(f"/api/admin/ideas/{idea_id}/moderate", json={"decision": "approve"}, headers=admin).status_code == 200


def test_comments_are_public_limited_and_moderated(client, login):
    admin = login(ADMIN, district_id=1)
    resident = login(RESIDENT, district_id=1)
    url = "/api/surveys/1/comments"
    survey = client.post("/api/admin/surveys", headers=admin, json={"title": "Опрос", "scope": "city", "options": [{"text": "Да"}, {"text": "Нет"}]}).json()
    url = f"/api/surveys/{survey['id']}/comments"
    assert client.post(url, json={"text": "Хорошая идея"}).status_code == 401
    assert client.post(url, json={"text": "ок"}, headers=resident).status_code == 422
    assert client.post(url, json={"text": "а" * 501}, headers=resident).status_code == 422
    created = client.post(url, json={"text": "  Поддерживаю   идею  "}, headers=resident).json()
    assert (created["text"], created["mine"], created["district_id"], created["author"]) == ("Поддерживаю идею", True, 1, "+7 914 ***-**-01")
    assert "author_phone" not in created and "phone" not in created
    assert client.get(url).json()[0]["mine"] is False
    assert client.get(url, headers=resident).json()[0]["mine"] is True
    assert client.get("/api/surveys/999/comments").status_code == 404
    for n in range(9):
        assert client.post(url, json={"text": f"Комментарий {n}"}, headers=resident).status_code == 201
    assert client.post(url, json={"text": "Одиннадцатый"}, headers=resident).status_code == 429
    assert client.patch(f"/api/admin/comments/{created['id']}", json={"hidden": True}, headers=resident).status_code == 403
    hidden = client.patch(f"/api/admin/comments/{created['id']}", json={"hidden": True}, headers=admin).json()
    assert (hidden["hidden"], hidden["author_phone"]) == (True, RESIDENT)
    assert created["id"] not in [c["id"] for c in client.get(url).json()]
    assert client.get("/api/admin/comments", headers=admin).json()[-1]["hidden"] is True
    assert client.get("/api/admin/actions", headers=admin).json()[0]["action"] == "hide_comment"
    client.patch(f"/api/admin/comments/{created['id']}", json={"hidden": False}, headers=admin)
    assert created["id"] in [c["id"] for c in client.get(url).json()]


def test_pages_are_revalidated_and_api_is_never_cached(client):
    assert client.get("/js/api.js").headers["cache-control"] == "no-cache"
    # ответы API браузер не хранит: после голоса и поддержки экран сразу показывает новые данные
    assert client.get("/api/districts").headers["cache-control"] == "no-store"


def test_error_pages_use_site_style_but_api_stays_json(client):
    page = client.get("/no-such-page")
    assert page.status_code == 404 and page.headers["content-type"].startswith("text/html")
    assert "Страница не найдена" in page.text and "Голос Горожанина" in page.text and "/css/styles.css" in page.text
    api = client.get("/api/no-such-route")
    assert api.status_code == 404 and api.json() == {"detail": "Not Found"}
    assert client.get("/api/ideas/999999/support").status_code in (404, 405)


def test_unexpected_error_shows_error_page():
    from fastapi.testclient import TestClient

    from app.main import app

    async def boom():
        raise RuntimeError("test")

    app.add_api_route("/boom-page", boom, include_in_schema=False)
    app.add_api_route("/api/boom", boom, include_in_schema=False)
    # маршруты после подключённых статических файлов недостижимы: ставим их в начало
    app.router.routes[:0] = [app.router.routes.pop(), app.router.routes.pop()]
    try:
        with TestClient(app, raise_server_exceptions=False) as quiet:
            page = quiet.get("/boom-page")
            assert page.status_code == 500 and "Что-то пошло не так" in page.text
            assert quiet.get("/api/boom").json() == {"detail": "Internal Server Error"}
    finally:
        app.router.routes[:] = [r for r in app.router.routes if getattr(r, "path", "") not in ("/boom-page", "/api/boom")]


def test_new_code_request_does_not_reset_wrong_attempts(client, monkeypatch):
    monkeypatch.setattr(get_settings(), "staff_code", "0137")
    guesses = 0
    for _ in range(40):
        issued = client.post("/api/auth/request-code", json={"phone": ADMIN})
        if issued.status_code == 429:
            break
        for _ in range(5):
            r = client.post("/api/auth/verify-code", json={"phone": ADMIN, "code": f"{guesses:04d}", "adult": True, "consent": True})
            guesses += 1
            assert r.status_code in (401, 429)
    assert guesses <= 5  # после пяти ошибок номер заблокирован, подбор невозможен
    assert client.post("/api/auth/verify-code", json={"phone": ADMIN, "code": "0137", "adult": True, "consent": True}).status_code == 429


def test_idea_fields_have_size_and_link_limits(client, login):
    author = login(RESIDENT, district_id=1)
    assert client.post("/api/ideas", json={**IDEA, "description": "а" * 5_000_000}, headers=author).status_code == 422
    assert client.post("/api/ideas", json={**IDEA, "photo_url": "javascript:alert(1)"}, headers=author).status_code == 422
    assert client.post("/api/ideas", json={**IDEA, "photo_url": "https://example.test/a.jpg"}, headers=author).status_code == 201


def test_comment_author_name_and_reports(client, login):
    admin = login(ADMIN, district_id=1)
    author = login(RESIDENT, district_id=1)
    reader = login(NEIGHBOUR, district_id=1)
    assert client.patch("/api/auth/me", json={"display_name": "<script>"}, headers=author).status_code == 422
    assert client.patch("/api/auth/me", json={"display_name": "  Айаал   Петров "}, headers=author).json()["display_name"] == "Айаал Петров"
    survey = client.post("/api/admin/surveys", headers=admin, json={"title": "Опрос", "scope": "city", "options": [{"text": "Да"}, {"text": "Нет"}]}).json()
    comment = client.post(f"/api/surveys/{survey['id']}/comments", json={"text": "Плохой комментарий"}, headers=author).json()
    assert comment["author"] == "Айаал Петров"
    report = f"/api/comments/{comment['id']}/report"
    assert client.post(report, json={"reason": "spam"}).status_code == 401
    assert client.post(report, json={"reason": "spam"}, headers=author).status_code == 400
    assert client.post(report, json={"reason": "unknown"}, headers=reader).status_code == 422
    assert client.post(report, json={"reason": "insult"}, headers=reader).status_code == 201
    assert client.post(report, json={"reason": "spam"}, headers=reader).status_code == 409
    assert client.get(f"/api/surveys/{survey['id']}/comments", headers=reader).json()[0]["reported"] is True
    listed = client.get("/api/admin/comments", headers=admin).json()[0]
    assert (listed["id"], listed["reports"], listed["reasons"], listed["author_name"]) == (comment["id"], 1, {"insult": 1}, "Айаал Петров")
    dismissed = client.post(f"/api/admin/comments/{comment['id']}/dismiss", headers=admin).json()
    assert dismissed["reports"] == 0
    assert client.get("/api/admin/actions", headers=admin).json()[0]["action"] == "dismiss_reports"
    assert client.post(f"/api/admin/comments/{comment['id']}/dismiss", headers=reader).status_code == 403


PNG = bytes.fromhex("89504e470d0a1a0a0000000d4948445200000001000000010806000000" "1f15c4890000000d49444154789c6360000002000154a24f5d0000000049454e44ae426082")
JPEG_WITH_EXIF = b"\xff\xd8" + b"\xff\xe1\x00\x10Exif\x00\x00GPS-DATA" + b"\xff\xdb\x00\x04\x00\x00" + b"\xff\xda\x00\x02IMAGE\xff\xd9"


def test_photo_upload_from_device(client, login):
    headers = login(RESIDENT, district_id=1)
    assert client.post("/api/uploads", content=PNG).status_code == 401
    assert client.post("/api/uploads", content=b"<svg></svg>", headers=headers).status_code == 415
    too_big = b"\xff\xd8\xff" + b"0" * (5 * 1024 * 1024)
    assert client.post("/api/uploads", content=too_big, headers=headers).status_code == 413
    url = client.post("/api/uploads", content=PNG, headers=headers).json()["url"]
    assert url.startswith("/uploads/") and url.endswith(".png")
    assert client.get(url).content == PNG
    jpeg = client.post("/api/uploads", content=JPEG_WITH_EXIF, headers=headers).json()["url"]
    saved = client.get(jpeg).content
    assert b"GPS-DATA" not in saved and saved.endswith(b"IMAGE\xff\xd9")
    idea = client.post("/api/ideas", json={**IDEA, "photo_url": url}, headers=headers)
    assert idea.status_code == 201 and idea.json()["photo_url"] == url
    assert client.post("/api/ideas", json={**IDEA, "photo_url": "/uploads/x.png\"><script>"}, headers=headers).status_code == 422



# ---------- шаг 1: модель данных ----------
def test_several_photos_and_legacy_field(client, login):
    author = login(RESIDENT, district_id=1)
    urls = ["/uploads/a.jpg", "/uploads/b.jpg"]
    idea = client.post("/api/ideas", json={**IDEA, "photos": urls}, headers=author).json()
    assert ([p["url"] for p in idea["photos"]], idea["photo_url"]) == (urls, urls[0])
    legacy = client.post("/api/ideas", json={**IDEA, "title": "Скамейки у подъезда", "photo_url": "/uploads/c.jpg"}, headers=author).json()
    assert [p["url"] for p in legacy["photos"]] == ["/uploads/c.jpg"]
    assert client.post("/api/ideas", json={**IDEA, "photos": ["/uploads/x.jpg"] * 6}, headers=author).status_code == 422
    assert client.post("/api/ideas", json={**IDEA, "photos": ["javascript:alert(1)"]}, headers=author).status_code == 422


def test_old_single_photos_move_to_photo_table(client, login):
    from sqlalchemy import text

    from app.database import engine, upgrade_schema

    author = login(RESIDENT, district_id=1)
    idea_id = client.post("/api/ideas", json=IDEA, headers=author).json()["id"]
    with engine.begin() as connection:
        connection.execute(text("UPDATE initiatives SET photo_url = '/uploads/old.jpg', result_photo_url = '/uploads/done.jpg' WHERE id = :i"), {"i": idea_id})
    with engine.begin() as connection:
        connection.execute(text("DELETE FROM idea_events WHERE idea_id = :i"), {"i": idea_id})
    upgrade_schema()
    upgrade_schema()
    assert [e["kind"] for e in client.get(f"/api/ideas/{idea_id}", headers=author).json()["events"]] == ["created"]
    photos = client.get(f"/api/ideas/{idea_id}", headers=author).json()["photos"]
    assert sorted((p["kind"], p["url"]) for p in photos) == [("problem", "/uploads/old.jpg"), ("result", "/uploads/done.jpg")]


def test_idea_history_from_creation_to_completion(client, login):
    admin = login(ADMIN, district_id=1)
    author = login(RESIDENT, district_id=1)
    neighbour = login(NEIGHBOUR, district_id=1)
    idea_id = client.post("/api/ideas", json=IDEA, headers=author).json()["id"]
    assert client.get(f"/api/ideas/{idea_id}").status_code == 404  # на проверке видит только автор
    assert client.get(f"/api/ideas/{idea_id}", headers=author).status_code == 200
    client.post(f"/api/admin/ideas/{idea_id}/moderate", json={"decision": "approve"}, headers=admin)
    client.post(f"/api/ideas/{idea_id}/support", headers=author)
    client.post(f"/api/ideas/{idea_id}/support", headers=neighbour)
    survey = client.post("/api/admin/surveys", headers=admin, json={"idea_id": idea_id, "title": "Ставим фонари?", "options": [{"text": "Да"}, {"text": "Нет"}]}).json()
    client.post("/api/vote", json={"survey_id": survey["id"], "option_id": survey["options"][0]["id"]}, headers=author)
    client.post(f"/api/admin/surveys/{survey['id']}/close", headers=admin)
    client.patch(f"/api/admin/ideas/{idea_id}/status", json={"status": "in_progress", "assignee": "Управа"}, headers=admin)
    done = client.patch(f"/api/admin/ideas/{idea_id}/status", json={"status": "completed", "result_photos": ["/uploads/r1.jpg", "/uploads/r2.jpg"]}, headers=admin)
    assert done.status_code == 200
    detail = client.get(f"/api/ideas/{idea_id}").json()
    assert [e["kind"] for e in detail["events"]] == ["created", "approved", "support_reached", "voting_started", "voting_closed", "in_progress", "progress_updated", "completed"]
    assert detail["events"][4]["comment"] == "Да"
    assert [p["url"] for p in detail["photos"] if p["kind"] == "result"] == ["/uploads/r1.jpg", "/uploads/r2.jpg"]
    assert detail["author_name"] == "+7 914 ***-**-01" and detail["survey_id"] == survey["id"]


def test_rejection_reason_is_hidden_from_public_history(client, login):
    admin = login(ADMIN, district_id=1)
    author = login(RESIDENT, district_id=1)
    idea_id = client.post("/api/ideas", json=IDEA, headers=author).json()["id"]
    client.post(f"/api/admin/ideas/{idea_id}/moderate", json={"decision": "reject", "reason": "Нет адреса"}, headers=admin)
    assert [e["kind"] for e in client.get(f"/api/ideas/{idea_id}", headers=author).json()["events"]] == ["created", "rejected"]
    assert client.get(f"/api/ideas/{idea_id}").status_code == 404


def test_submission_limits_protect_moderation_queue(client, login, monkeypatch):
    author = login(RESIDENT, district_id=1)
    monkeypatch.setattr(get_settings(), "max_ideas_pending", 2)
    for n in range(2):
        assert client.post("/api/ideas", json={**IDEA, "title": f"Идея номер {n}"}, headers=author).status_code == 201
    assert client.post("/api/ideas", json={**IDEA, "title": "Третья идея"}, headers=author).status_code == 429
    monkeypatch.setattr(get_settings(), "max_ideas_pending", 100)
    monkeypatch.setattr(get_settings(), "max_ideas_per_day", 3)
    assert client.post("/api/ideas", json={**IDEA, "title": "Третья идея"}, headers=author).status_code == 201
    assert client.post("/api/ideas", json={**IDEA, "title": "Четвёртая идея"}, headers=author).status_code == 429
    assert client.post("/api/ideas", json={**IDEA, "title": "Чужая идея"}, headers=login(NEIGHBOUR, district_id=1)).status_code == 201


def test_possible_duplicates_are_marked(client, login):
    author = login(RESIDENT, district_id=1)
    other = login(NEIGHBOUR, district_id=1)
    first = client.post("/api/ideas", json={**IDEA, "title": "Фонари во дворе дома 12"}, headers=author).json()
    twin = client.post("/api/ideas", json={**IDEA, "title": "Установить фонари во дворе дома 12"}, headers=other).json()
    elsewhere = client.post("/api/ideas", json={**IDEA, "title": "Фонари во дворе дома 12", "district_id": 2}, headers=other).json()
    unrelated = client.post("/api/ideas", json={**IDEA, "title": "Детская площадка у школы"}, headers=other).json()
    assert (first["possible_duplicate_of"], twin["possible_duplicate_of"]) == (None, first["id"])
    assert (elsewhere["possible_duplicate_of"], unrelated["possible_duplicate_of"]) == (None, None)


def test_support_can_be_withdrawn_while_collecting(client, login):
    admin = login(ADMIN, district_id=1)
    author = login(RESIDENT, district_id=1)
    neighbour = login(NEIGHBOUR, district_id=1)
    idea_id = client.post("/api/ideas", json=IDEA, headers=author).json()["id"]
    client.post(f"/api/admin/ideas/{idea_id}/moderate", json={"decision": "approve"}, headers=admin)
    url = f"/api/ideas/{idea_id}/support"
    assert client.delete(url, headers=author).status_code == 404
    client.post(url, headers=author)
    assert client.delete(url, headers=author).json()["support_count"] == 0
    assert client.post(url, headers=author).json()["support_count"] == 1
    assert client.post(url, headers=neighbour).json()["status"] == "ready_for_survey"
    assert client.delete(url, headers=neighbour).status_code == 409


def test_vote_can_be_withdrawn_and_cast_again_with_audit(client, login):
    from app.models import BallotEvent

    admin = login(ADMIN, district_id=1)
    voter = login(RESIDENT, district_id=1)
    survey = city_survey(client, admin).json()
    yes, no = (o["id"] for o in survey["options"])
    url = f"/api/vote/{survey['id']}"
    assert client.delete(url, headers=voter).status_code == 404
    client.post("/api/vote", json={"survey_id": survey["id"], "option_id": yes}, headers=voter)
    assert client.delete(url, headers=voter).status_code == 200
    assert client.get("/api/results", params={"survey_id": survey["id"]}).json()["total"] == 0
    assert client.post("/api/vote", json={"survey_id": survey["id"], "option_id": no}, headers=voter).status_code == 201
    assert [r["votes"] for r in client.get("/api/results", params={"survey_id": survey["id"]}).json()["results"]] == [0, 1]
    with SessionLocal() as db:
        actions = [e.action for e in db.query(BallotEvent).filter(BallotEvent.survey_id == survey["id"]).order_by(BallotEvent.id)]
    assert actions == ["vote", "unvote", "vote"]
    client.post(f"/api/admin/surveys/{survey['id']}/close", headers=admin)
    assert client.delete(url, headers=voter).status_code == 403


def test_demo_ideas_have_history(client):
    for _ in range(2):
        with SessionLocal() as db:
            seed_demo(db)
    done = [i for i in client.get("/api/ideas").json() if i["status"] == "completed"][0]
    kinds = [e["kind"] for e in client.get(f"/api/ideas/{done['id']}").json()["events"]]
    assert kinds[0] == "created" and kinds[-1] == "completed"



# ---------- шаг 2: возможности автора ----------
def approved_idea(client, login, **extra):
    admin = login(ADMIN, district_id=1)
    author = login(RESIDENT, district_id=1)
    idea_id = client.post("/api/ideas", json={**IDEA, **extra}, headers=author).json()["id"]
    client.post(f"/api/admin/ideas/{idea_id}/moderate", json={"decision": "approve"}, headers=admin)
    return admin, author, idea_id


def test_draft_is_private_and_can_be_submitted(client, login, monkeypatch):
    author = login(RESIDENT, district_id=1)
    admin = login(ADMIN, district_id=1)
    draft = client.post("/api/ideas", json={**IDEA, "draft": True}, headers=author).json()
    assert draft["status"] == "draft"
    assert client.get(f"/api/ideas/{draft['id']}").status_code == 404
    assert client.get("/api/admin/moderation/queue", headers=admin).json() == []
    edited = client.put(f"/api/ideas/{draft['id']}/edit", json={**IDEA, "title": "Фонари у дома 12", "draft": True}, headers=author).json()
    assert (edited["title"], edited["status"]) == ("Фонари у дома 12", "draft")
    mine = client.get("/api/ideas", params={"mine": True}, headers=author).json()
    assert [i["id"] for i in mine] == [draft["id"]]
    assert client.get("/api/ideas", params={"mine": True}).status_code == 401
    monkeypatch.setattr(get_settings(), "max_ideas_pending", 0)
    assert client.post(f"/api/ideas/{draft['id']}/submit", headers=author).status_code == 429
    monkeypatch.setattr(get_settings(), "max_ideas_pending", 100)
    sent = client.post(f"/api/ideas/{draft['id']}/submit", headers=author).json()
    assert sent["status"] == "moderation"
    assert [i["id"] for i in client.get("/api/admin/moderation/queue", headers=admin).json()] == [draft["id"]]
    assert client.post(f"/api/ideas/{draft['id']}/submit", headers=author).status_code == 409


def test_text_change_during_support_resets_support_and_returns_to_moderation(client, login):
    admin, author, idea_id = approved_idea(client, login)
    client.post(f"/api/ideas/{idea_id}/support", headers=author)
    photos = client.put(f"/api/ideas/{idea_id}/edit", json={**IDEA, "photos": ["/uploads/p.jpg"]}, headers=author).json()
    assert (photos["status"], len(photos["photos"])) == ("support", 1)
    assert client.get("/api/ideas", headers=author).json()[0]["support_count"] == 1
    changed = client.put(f"/api/ideas/{idea_id}/edit", json={**IDEA, "description": "Во дворе дома 12 совсем нет света зимой."}, headers=author).json()
    assert changed["status"] == "moderation"
    assert client.get(f"/api/ideas/{idea_id}", headers=author).json()["support_count"] == 0
    assert [i["id"] for i in client.get("/api/admin/moderation/queue", headers=admin).json()] == [idea_id]
    assert client.put(f"/api/ideas/{idea_id}/edit", json=IDEA, headers=login(NEIGHBOUR, district_id=1)).status_code == 403


def test_after_voting_starts_only_photos_can_change(client, login):
    admin, author, idea_id = approved_idea(client, login)
    client.post(f"/api/ideas/{idea_id}/support", headers=author)
    client.post(f"/api/ideas/{idea_id}/support", headers=login(NEIGHBOUR, district_id=1))
    client.post("/api/admin/surveys", headers=admin, json={"idea_id": idea_id, "title": "Ставим?", "options": [{"text": "Да"}, {"text": "Нет"}]})
    assert client.put(f"/api/ideas/{idea_id}/edit", json={**IDEA, "title": "Новый заголовок идеи"}, headers=author).status_code == 409
    ok = client.put(f"/api/ideas/{idea_id}/edit", json={**IDEA, "photos": ["/uploads/a.jpg", "/uploads/b.jpg"]}, headers=author)
    assert ok.status_code == 200 and ok.json()["status"] == "voting" and len(ok.json()["photos"]) == 2


def test_delete_before_publication_and_request_after(client, login):
    author = login(RESIDENT, district_id=1)
    draft_id = client.post("/api/ideas", json={**IDEA, "draft": True}, headers=author).json()["id"]
    assert client.delete(f"/api/ideas/{draft_id}", headers=login(NEIGHBOUR, district_id=1)).status_code == 403
    assert client.delete(f"/api/ideas/{draft_id}", headers=author).status_code == 204
    assert client.get("/api/ideas", params={"mine": True}, headers=author).json() == []
    assert client.get(f"/api/ideas/{draft_id}", headers=author).status_code == 404
    admin, author, idea_id = approved_idea(client, login, title="Скамейки во дворе дома")
    assert client.delete(f"/api/ideas/{idea_id}", headers=author).status_code == 409
    url = f"/api/ideas/{idea_id}/deletion-request"
    assert client.post(url, json={"reason": "a"}, headers=author).status_code == 422
    requested = client.post(url, json={"reason": "Вопрос уже решили  жильцы"}, headers=author).json()
    assert requested["deletion_requested_at"] is not None
    assert client.post(url, json={"reason": "Ещё раз"}, headers=author).status_code == 409
    assert client.post(f"/api/ideas/{draft_id}/deletion-request", json={"reason": "Удалите"}, headers=author).status_code == 409
    events = client.get(f"/api/ideas/{idea_id}", headers=author).json()["events"]
    assert (events[-1]["kind"], events[-1]["comment"]) == ("deletion_requested", "Вопрос уже решили жильцы")
    assert "deletion_requested" not in [e["kind"] for e in client.get(f"/api/ideas/{idea_id}").json()["events"]]



def test_survey_list_shows_number_of_voters(client, login):
    admin = login(ADMIN, district_id=1)
    survey = city_survey(client, admin).json()
    client.post("/api/vote", json={"survey_id": survey["id"], "option_id": survey["options"][0]["id"]}, headers=admin)
    listed = [s for s in client.get("/api/surveys").json() if s["id"] == survey["id"]][0]
    assert listed["votes_total"] == 1


# ---------- шаг 4: панель модератора ----------
def test_moderator_sees_all_ideas_with_filters_and_author_activity(client, login):
    admin, author, idea_id = approved_idea(client, login)
    client.post("/api/ideas", json={**IDEA, "title": "Фонари во дворе дома"}, headers=author)
    client.post("/api/ideas", json={**IDEA, "title": "Черновик", "draft": True}, headers=author)
    assert client.get("/api/admin/ideas", headers=author).status_code == 403
    ideas = client.get("/api/admin/ideas", headers=admin).json()
    assert len(ideas) == 2 and all(i["author_today"] == 2 for i in ideas)
    support = client.get("/api/admin/ideas", params={"status": "support"}, headers=admin).json()
    assert [i["id"] for i in support] == [idea_id] and support[0]["author_phone"] == RESIDENT
    assert len(client.get("/api/admin/ideas", params={"status": "support,moderation"}, headers=admin).json()) == 2
    assert client.get("/api/admin/ideas", params={"q": "ДОМА"}, headers=admin).json()[0]["title"] == "Фонари во дворе дома"
    queued = client.get("/api/admin/moderation/queue", headers=admin).json()[0]
    assert (queued["possible_duplicate_of"], queued["duplicate_title"]) == (idea_id, IDEA["title"])


def test_return_for_revision_at_any_stage_cancels_voting(client, login):
    admin, author, idea_id = approved_idea(client, login)
    neighbour = login(NEIGHBOUR, district_id=1)
    client.post(f"/api/ideas/{idea_id}/support", headers=author)
    client.post(f"/api/ideas/{idea_id}/support", headers=neighbour)
    survey = client.post("/api/admin/surveys", headers=admin, json={"idea_id": idea_id, "title": "Ставим?", "options": [{"text": "Да"}, {"text": "Нет"}]}).json()
    client.post("/api/vote", json={"survey_id": survey["id"], "option_id": survey["options"][0]["id"]}, headers=neighbour)
    url = f"/api/admin/ideas/{idea_id}/revision"
    assert client.post(url, json={"reason": "Уточните адрес"}, headers=author).status_code == 403
    assert client.post(url, json={"reason": ""}, headers=admin).status_code == 422
    back = client.post(url, json={"reason": "Уточните  адрес"}, headers=admin).json()
    assert (back["status"], back["reject_reason"], back["support_count"]) == ("revision", "Уточните адрес", 0)
    assert client.get(f"/api/surveys/{survey['id']}").json()["status"] == "cancelled"
    assert survey["id"] not in [s["id"] for s in client.get("/api/surveys", params={"status": "all"}).json()]
    with SessionLocal() as db:
        assert db.query(Vote).filter(Vote.survey_id == survey["id"]).count() == 1  # голос сохранён для проверки
    assert client.post(url, json={"reason": "Ещё раз"}, headers=admin).status_code == 409
    events = client.get(f"/api/ideas/{idea_id}", headers=author).json()["events"]
    assert (events[-1]["kind"], events[-1]["comment"]) == ("revision", "Уточните адрес")
    assert client.post(f"/api/ideas/{idea_id}/submit", headers=author).json()["status"] == "moderation"


def test_moderator_decides_deletion_requests(client, login):
    admin, author, idea_id = approved_idea(client, login)
    url = f"/api/admin/ideas/{idea_id}/deletion"
    assert client.post(url, json={"approve": True}, headers=admin).status_code == 409
    client.post(f"/api/ideas/{idea_id}/deletion-request", json={"reason": "Уже сделали"}, headers=author)
    asked = client.get("/api/admin/ideas", params={"deletion": True}, headers=admin).json()
    assert [(i["id"], i["deletion_reason"]) for i in asked] == [(idea_id, "Уже сделали")]
    assert client.post(url, json={"approve": False}, headers=admin).status_code == 422
    kept = client.post(url, json={"approve": False, "reason": "Идея собирает поддержку соседей"}, headers=admin).json()
    assert (kept["status"], kept["deletion_requested_at"]) == ("support", None)
    assert client.get(f"/api/ideas/{idea_id}", headers=author).json()["events"][-1]["kind"] == "deletion_declined"
    client.post(f"/api/ideas/{idea_id}/deletion-request", json={"reason": "Всё же удалите"}, headers=author)
    assert client.post(url, json={"approve": True}, headers=admin).json()["status"] == "deleted"
    assert client.get(f"/api/ideas/{idea_id}").status_code == 404
    assert client.get("/api/admin/ideas", headers=admin).json() == []


def test_ballots_by_account_are_masked_and_viewing_is_logged(client, login):
    admin = login(ADMIN, district_id=1)
    voter = login(RESIDENT, district_id=1)
    survey = city_survey(client, admin).json()
    first, second = (o["id"] for o in survey["options"])
    client.post("/api/vote", json={"survey_id": survey["id"], "option_id": first}, headers=voter)
    client.delete(f"/api/vote/{survey['id']}", headers=voter)
    client.post("/api/vote", json={"survey_id": survey["id"], "option_id": second}, headers=voter)
    url = f"/api/admin/surveys/{survey['id']}/ballots"
    assert client.get(url, headers=voter).status_code == 403
    ballots = client.get(url, headers=admin).json()
    assert [(b["voter"], b["option"]) for b in ballots["active"]] == [("+7 914 ***-**-01", survey["options"][1]["text"])]
    assert ballots["active"][0]["district"]
    assert [b["option"] for b in ballots["cancelled"]] == [survey["options"][0]["text"]]
    assert "79141110001" not in str(ballots)
    assert client.get("/api/admin/actions", headers=admin).json()[0]["action"] == "view_ballots"


# ---------- шаг 5: персональные данные ----------
def test_registration_requires_consent_and_records_its_date(client):
    client.post("/api/auth/request-code", json={"phone": RESIDENT})
    body = {"phone": RESIDENT, "code": "1234", "adult": True}
    refused = client.post("/api/auth/verify-code", json=body)
    assert refused.status_code == 422 and "Consent" in refused.json()["detail"]
    client.post("/api/auth/request-code", json={"phone": RESIDENT})
    user = client.post("/api/auth/verify-code", json={**body, "consent": True}).json()["user"]
    assert user["consent_at"] is not None


def test_user_can_export_own_data(client, login):
    admin, author, idea_id = approved_idea(client, login)
    data = client.get("/api/auth/me/export", headers=author).json()
    assert data["account"]["phone"] == RESIDENT and data["account"]["consent_at"]
    assert [i["id"] for i in data["ideas"]] == [idea_id]
    assert client.get("/api/auth/me/export").status_code == 401


def test_deleted_account_is_anonymised_but_votes_and_ideas_stay(client, login):
    admin, author, idea_id = approved_idea(client, login)
    draft_id = client.post("/api/ideas", json={**IDEA, "title": "Мой черновик", "draft": True}, headers=author).json()["id"]
    survey = city_survey(client, admin).json()
    client.post("/api/vote", json={"survey_id": survey["id"], "option_id": survey["options"][0]["id"]}, headers=author)
    client.post(f"/api/surveys/{survey['id']}/comments", json={"text": "Поддерживаю идею"}, headers=author)
    assert client.delete("/api/auth/me", headers=author).status_code == 204
    assert client.get("/api/auth/me", headers=author).status_code == 401
    assert client.get(f"/api/ideas/{idea_id}").json()["author_name"] == "Житель удалил аккаунт"
    assert client.get(f"/api/surveys/{survey['id']}/comments").json()[0]["author"] == "Житель удалил аккаунт"
    assert client.get(f"/api/results?survey_id={survey['id']}").json()["total"] == 1
    assert client.get(f"/api/ideas/{draft_id}", headers=admin).status_code == 404
    assert client.get("/api/admin/users", params={"q": RESIDENT}, headers=admin).json()["total"] == 0
    # тот же номер может зарегистрироваться заново — это будет новый аккаунт
    again = login(RESIDENT, district_id=1)
    assert client.get("/api/ideas", params={"mine": True}, headers=again).json() == []


# ---------- шаг 6: уведомления и приложение ----------
def test_author_is_notified_about_moderator_decisions(client, login):
    admin, author, idea_id = approved_idea(client, login)
    client.post(f"/api/ideas/{idea_id}/support", headers=author)
    client.post(f"/api/ideas/{idea_id}/support", headers=login(NEIGHBOUR, district_id=1))
    client.post(f"/api/admin/ideas/{idea_id}/revision", json={"reason": "Уточните адрес"}, headers=admin)
    data = client.get("/api/notifications", headers=author).json()
    assert data["unread"] == 3
    assert [n["kind"] for n in data["items"]] == ["revision", "support_reached", "approved"]
    assert data["items"][0]["comment"] == "Уточните адрес" and data["items"][0]["idea_title"] == IDEA["title"]
    assert client.get("/api/notifications", headers=admin).json()["unread"] == 0
    assert client.post("/api/notifications/read", headers=author).json()["unread"] == 0
    after = client.get("/api/notifications", headers=author).json()
    assert after["unread"] == 0 and not any(n["unread"] for n in after["items"])
    # свои действия автора (правка, отправка) уведомлениями не считаются
    client.put(f"/api/ideas/{idea_id}/edit", json={**IDEA, "title": "Фонари у дома 7"}, headers=author)
    client.post(f"/api/ideas/{idea_id}/submit", headers=author)
    assert client.get("/api/notifications", params={"limit": 0}, headers=author).json() == {"unread": 0, "items": []}
    assert client.get("/api/notifications").status_code == 401


def test_app_manifest_and_service_worker_are_served(client):
    manifest = client.get("/manifest.webmanifest")
    assert manifest.status_code == 200 and "manifest+json" in manifest.headers["content-type"]
    assert manifest.json()["start_url"] and manifest.json()["icons"]
    worker = client.get("/sw.js")
    assert worker.status_code == 200 and worker.headers["cache-control"] == "no-cache"
    assert "api|uploads" in worker.text  # запросы к API и загруженные фото не кэшируются


# ---------- машинный перевод идей (Яндекс Переводчик) ----------
class FakeYandex:
    """Подменяет запрос к Яндексу: считает вызовы и «переводит», добавляя метку языка."""

    def __init__(self, fail=False):
        self.calls, self.fail = [], fail

    def __call__(self, url, json, headers, timeout):
        import httpx

        self.calls.append({"url": url, "json": json, "headers": headers})
        if self.fail:
            return httpx.Response(401, json={"message": "bad key"})
        return httpx.Response(200, json={"translations": [{"text": f"[{json['targetLanguageCode']}] {t}"} for t in json["texts"]]})


def enable_translation(monkeypatch, fake):
    from app.config import get_settings
    from app.routers import translations

    monkeypatch.setattr(get_settings(), "yandex_cloud_api_key", "test-key")
    monkeypatch.setattr(get_settings(), "yandex_cloud_folder", "test-folder")
    monkeypatch.setattr(translations.httpx, "post", fake)


def test_translation_is_off_without_key(client, login):
    _, _, idea_id = approved_idea(client, login)
    assert client.get("/api/translations/status").json()["enabled"] is False
    assert client.post("/api/translations", json={"ids": [idea_id], "lang": "sah"}).status_code == 404


def test_public_ideas_are_translated_once_and_cached(client, login, monkeypatch):
    fake = FakeYandex()
    enable_translation(monkeypatch, fake)
    admin, author, idea_id = approved_idea(client, login)
    draft_id = client.post("/api/ideas", json={**IDEA, "draft": True}, headers=author).json()["id"]
    assert client.get("/api/translations/status").json()["enabled"] is True

    res = client.post("/api/translations", json={"ids": [idea_id, draft_id], "lang": "sah"})
    assert res.status_code == 200
    items = res.json()["items"]
    # черновик не переводится и не отдаётся
    assert [i["id"] for i in items] == [idea_id]
    assert items[0]["translated"] is True and items[0]["title"] == "[sah] " + IDEA["title"]
    call = fake.calls[0]
    assert call["headers"]["Authorization"] == "Api-Key test-key" and call["json"]["folderId"] == "test-folder"
    assert call["json"]["texts"] == [IDEA["title"], IDEA["description"]]

    # повторный запрос — из кэша, без обращения к Яндексу
    assert client.post("/api/translations", json={"ids": [idea_id], "lang": "sah"}).json()["items"][0]["title"].startswith("[sah]")
    assert len(fake.calls) == 1

    # русский текст на русский не отправляется
    ru = client.post("/api/translations", json={"ids": [idea_id], "lang": "ru"}).json()["items"][0]
    assert ru["translated"] is False and ru["title"] == IDEA["title"] and len(fake.calls) == 1

    # автор изменил текст — перевод делается заново
    client.put(f"/api/ideas/{idea_id}/edit", json={**IDEA, "title": "Фонари у школы №5"}, headers=author)
    client.post(f"/api/admin/ideas/{idea_id}/moderate", json={"decision": "approve"}, headers=admin)
    again = client.post("/api/translations", json={"ids": [idea_id], "lang": "sah"}).json()["items"][0]
    assert again["title"] == "[sah] Фонари у школы №5" and len(fake.calls) == 2


def test_sakha_text_is_not_sent_for_sakha_and_is_translated_to_russian(client, login, monkeypatch):
    fake = FakeYandex()
    enable_translation(monkeypatch, fake)
    sakha = {"title": "Оскуола аттыгар үс тэрилтэ", "description": "Оҕолор оонньуур сирдэрин тупсарыы, һыыһа суох."}
    _, _, idea_id = approved_idea(client, login, **sakha)
    same = client.post("/api/translations", json={"ids": [idea_id], "lang": "sah"}).json()["items"][0]
    assert same["translated"] is False and fake.calls == []
    ru = client.post("/api/translations", json={"ids": [idea_id], "lang": "ru"}).json()["items"][0]
    assert ru["translated"] is True and ru["title"] == "[ru] " + sakha["title"]


def test_translation_failure_shows_original_and_retries_later(client, login, monkeypatch):
    fake = FakeYandex(fail=True)
    enable_translation(monkeypatch, fake)
    _, _, idea_id = approved_idea(client, login)
    item = client.post("/api/translations", json={"ids": [idea_id], "lang": "sah"}).json()["items"][0]
    assert item["translated"] is False and item["title"] == IDEA["title"]
    fake.fail = False
    item = client.post("/api/translations", json={"ids": [idea_id], "lang": "sah"}).json()["items"][0]
    assert item["translated"] is True and len(fake.calls) == 2


def test_concurrent_translation_of_same_idea_does_not_fail(client, login, monkeypatch):
    """Два запроса одновременно переводят одну идею: второй не падает с 500, а обновляет запись кэша."""
    from app.database import SessionLocal
    from app.models import IdeaTranslation
    from app.routers import translations

    fake = FakeYandex()
    enable_translation(monkeypatch, fake)
    _, _, idea_id = approved_idea(client, login)
    real = translations.yandex_translate

    def racing(texts, lang):
        # пока «Яндекс думает», другой запрос успевает записать перевод этой идеи
        with SessionLocal() as other:
            other.add(IdeaTranslation(idea_id=idea_id, lang=lang, source_hash="old", title="x", description="y", translated=True))
            other.commit()
        return real(texts, lang)

    monkeypatch.setattr(translations, "yandex_translate", racing)
    res = client.post("/api/translations", json={"ids": [idea_id], "lang": "sah"})
    assert res.status_code == 200 and res.json()["items"][0]["title"] == "[sah] " + IDEA["title"]
    with SessionLocal() as db:
        rows = db.query(IdeaTranslation).filter_by(idea_id=idea_id, lang="sah").all()
        assert len(rows) == 1 and rows[0].title == "[sah] " + IDEA["title"]


def test_survey_shows_first_idea_photo_and_topic(client, login):
    admin = login(ADMIN, district_id=1)
    author = login(RESIDENT, district_id=1)
    photos = ["/uploads/first.jpg", "/uploads/second.jpg"]
    idea_id = client.post("/api/ideas", json={**IDEA, "topic": "urban", "photos": photos}, headers=author).json()["id"]
    client.post(f"/api/admin/ideas/{idea_id}/moderate", json={"decision": "approve"}, headers=admin)
    client.post(f"/api/ideas/{idea_id}/support", headers=author)
    client.post(f"/api/ideas/{idea_id}/support", headers=login(NEIGHBOUR, district_id=1))
    survey = client.post("/api/admin/surveys", headers=admin, json={
        "idea_id": idea_id, "title": "Ставим фонари?", "options": [{"text": "Да"}, {"text": "Нет"}],
        "starts_at": "2020-01-01T00:00:00+09:00", "ends_at": "2999-01-01T00:00:00+09:00",
    }).json()
    one = client.get(f"/api/surveys/{survey['id']}").json()
    assert (one["photo_url"], one["topic"]) == ("/uploads/first.jpg", "urban")
    listed = [s for s in client.get("/api/surveys").json() if s["id"] == survey["id"]][0]
    assert listed["photo_url"] == "/uploads/first.jpg"

    # голосование без идеи — без обложки, сайт покажет иллюстрацию
    plain = client.post("/api/admin/surveys", headers=admin, json={
        "title": "Общий опрос", "scope": "city", "options": [{"text": "Да"}, {"text": "Нет"}],
        "starts_at": "2020-01-01T00:00:00+09:00", "ends_at": "2999-01-01T00:00:00+09:00",
    })
    if plain.status_code in (200, 201):
        got = client.get(f"/api/surveys/{plain.json()['id']}").json()
        assert got["photo_url"] is None and got["topic"] is None


def test_surveys_are_translated_and_cached_per_text(client, login, monkeypatch):
    fake = FakeYandex()
    enable_translation(monkeypatch, fake)
    admin = login(ADMIN, district_id=1)
    survey = client.post("/api/admin/surveys", headers=admin, json={
        "title": "Ставить ли фонари?", "scope": "city", "options": [{"text": "Да"}, {"text": "Нет"}],
        "starts_at": "2020-01-01T00:00:00+09:00", "ends_at": "2999-01-01T00:00:00+09:00",
    })
    assert survey.status_code in (200, 201), survey.text
    sid = survey.json()["id"]
    res = client.post("/api/translations/surveys", json={"ids": [sid], "lang": "sah"}).json()["items"][0]
    assert res["translated"] is True and res["title"] == "[sah] Ставить ли фонари?"
    assert [o["text"] for o in res["options"]] == ["[sah] Да", "[sah] Нет"]
    calls = len(fake.calls)
    again = client.post("/api/translations/surveys", json={"ids": [sid], "lang": "sah"}).json()["items"][0]
    assert again == res and len(fake.calls) == calls


def test_result_comment_of_done_idea_is_translated(client, login, monkeypatch):
    fake = FakeYandex()
    enable_translation(monkeypatch, fake)
    admin, _, idea_id = approved_idea(client, login)
    from app.database import SessionLocal
    from app.models import Initiative
    with SessionLocal() as db:
        idea = db.get(Initiative, idea_id)
        idea.result_comment = "Фонари поставили"
        db.commit()
    item = client.post("/api/translations", json={"ids": [idea_id], "lang": "sah"}).json()["items"][0]
    assert item["result_comment"] == "[sah] Фонари поставили"


def test_idea_place_is_saved_and_can_be_moved_until_work_starts(client, login):
    admin, author, idea_id = approved_idea(client, login)
    body = {**IDEA, "district_id": 1}
    # без места — по-прежнему можно; одна координата без другой — нельзя
    assert client.get(f"/api/ideas/{idea_id}").json()["lat"] is None
    assert client.put(f"/api/ideas/{idea_id}/edit", json={**body, "lat": 62.03}, headers=author).status_code == 422
    # точка за пределами Якутска не принимается
    assert client.put(f"/api/ideas/{idea_id}/edit", json={**body, "lat": 55.75, "lon": 37.62}, headers=author).status_code == 422
    # сбор поддержки: место меняется без повторной проверки, в истории — отметка
    res = client.put(f"/api/ideas/{idea_id}/edit", json={**body, "lat": 62.0281, "lon": 129.7326}, headers=author)
    assert res.status_code == 200, res.text
    one = client.get(f"/api/ideas/{idea_id}").json()
    assert (one["lat"], one["lon"], one["status"]) == (62.0281, 129.7326, "support")
    assert one["events"][-1]["kind"] == "location_updated"
    assert [i for i in client.get("/api/ideas").json() if i["id"] == idea_id][0]["lat"] == 62.0281
    # чужой автор место не меняет
    other = login(NEIGHBOUR)
    assert client.put(f"/api/ideas/{idea_id}/edit", json={**body, "lat": 62.0, "lon": 129.7}, headers=other).status_code == 403
    # после начала работ место закреплено
    from app.database import SessionLocal
    from app.models import Initiative
    with SessionLocal() as db:
        db.get(Initiative, idea_id).status = "in_progress"
        db.commit()
    moved = client.put(f"/api/ideas/{idea_id}/edit", json={**body, "lat": 62.01, "lon": 129.70}, headers=author)
    assert moved.status_code == 409
    # фото после начала работ по-прежнему можно добавить, если место не трогать
    same = client.put(f"/api/ideas/{idea_id}/edit", json={**body, "lat": 62.0281, "lon": 129.7326, "photos": ["/uploads/a.jpg"]}, headers=author)
    assert same.status_code == 200, same.text


def test_place_can_be_fixed_while_idea_waits_for_moderator(client, login):
    author = login(RESIDENT, district_id=1)
    idea_id = client.post("/api/ideas", json={**IDEA, "lat": 62.02, "lon": 129.70}, headers=author).json()["id"]
    client.post(f"/api/ideas/{idea_id}/send", headers=author)
    # окно правки закрыто: текст менять нельзя, а место — можно
    assert client.put(f"/api/ideas/{idea_id}/edit", json={**IDEA, "title": "Другое название"}, headers=author).status_code == 409
    res = client.put(f"/api/ideas/{idea_id}/edit", json={**IDEA, "lat": 62.03, "lon": 129.71}, headers=author)
    assert res.status_code == 200 and res.json()["lat"] == 62.03


def test_new_idea_with_place(client, login):
    author = login(RESIDENT, district_id=1)
    res = client.post("/api/ideas", json={**IDEA, "district_id": 1, "lat": 62.0281, "lon": 129.7326}, headers=author)
    assert res.status_code == 201 and (res.json()["lat"], res.json()["lon"]) == (62.0281, 129.7326)


def test_data_export_includes_idea_place(client, login):
    author = login(RESIDENT, district_id=1)
    client.post("/api/ideas", json={**IDEA, "lat": 62.0281, "lon": 129.7326}, headers=author)
    data = client.get("/api/auth/me/export", headers=author).json()
    assert (data["ideas"][0]["lat"], data["ideas"][0]["lon"]) == (62.0281, 129.7326)


# — уведомления на телефон (Web Push) —
def push_on(monkeypatch):
    from app.config import get_settings
    from app import push

    monkeypatch.setattr(get_settings(), "vapid_private_key", push.new_private_key())
    monkeypatch.setattr(get_settings(), "vapid_subject", "https://kuorat-kuolaha.ru")
    sent = []
    monkeypatch.setattr(push, "run_async", lambda job: job())  # в тестах — сразу, без потока
    monkeypatch.setattr(push.httpx, "post", lambda url, content, headers, timeout: sent.append((url, content, headers)) or _Resp(201))
    return sent


class _Resp:
    def __init__(self, code):
        self.status_code = code


def browser_keys():
    from cryptography.hazmat.primitives.asymmetric import ec
    from app.push import _point, b64u
    import os as _os
    key = ec.generate_private_key(ec.SECP256R1())
    return key, b64u(_point(key.public_key())), b64u(_os.urandom(16))


def decrypt(body, ua_key, auth):
    """Расшифровка aes128gcm на стороне браузера (RFC 8291) — проверка, что сервер шифрует по стандарту."""
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    from app.push import _hkdf, _point, unb64u
    salt, idlen = body[:16], body[20]
    as_public = body[21:21 + idlen]
    shared = ua_key.exchange(ec.ECDH(), ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), as_public))
    ikm = _hkdf(unb64u(auth), shared, b"WebPush: info\x00" + _point(ua_key.public_key()) + as_public, 32)
    cek = _hkdf(salt, ikm, b"Content-Encoding: aes128gcm\x00", 16)
    nonce = _hkdf(salt, ikm, b"Content-Encoding: nonce\x00", 12)
    plain = AESGCM(cek).decrypt(nonce, body[21 + idlen:], None)
    assert plain.endswith(b"\x02")
    return plain[:-1]


def test_push_is_off_without_key(client, login):
    assert client.get("/api/notifications/push").json() == {"enabled": False, "public_key": None}
    author = login(RESIDENT, district_id=1)
    _, p256dh, auth = browser_keys()
    body = {"endpoint": "https://fcm.googleapis.com/fcm/send/abc123", "keys": {"p256dh": p256dh, "auth": auth}}
    assert client.post("/api/notifications/push", json=body, headers=author).status_code == 404


def test_push_subscription_rules(client, login, monkeypatch):
    push_on(monkeypatch)
    status = client.get("/api/notifications/push").json()
    assert status["enabled"] is True and len(status["public_key"]) == 87
    author = login(RESIDENT, district_id=1)
    _, p256dh, auth = browser_keys()
    keys = {"p256dh": p256dh, "auth": auth}
    # только службы уведомлений браузеров: внутренние адреса и http не принимаются
    for bad in ("http://fcm.googleapis.com/fcm/send/x1234567890", "https://127.0.0.1/fcm/send/x1234567890", "https://evil.example/fcm/send/x12345"):
        assert client.post("/api/notifications/push", json={"endpoint": bad, "keys": keys}, headers=author).status_code == 422
    # адрес подписки Chrome (служба Google) принимается; похожий чужой домен — нет
    assert client.post("/api/notifications/push", json={"endpoint": "https://jmt17.google.com/fcm/send/chrome123", "keys": keys}, headers=author).status_code == 200
    assert client.post("/api/notifications/push", json={"endpoint": "https://google.com.evil.example/fcm/x1234", "keys": keys}, headers=author).status_code == 422
    client.post("/api/notifications/push/off", json={"endpoint": "https://jmt17.google.com/fcm/send/chrome123"}, headers=author)
    ok = {"endpoint": "https://fcm.googleapis.com/fcm/send/abc1234567", "keys": keys, "lang": "sah"}
    assert client.post("/api/notifications/push", json=ok).status_code == 401
    assert client.post("/api/notifications/push", json=ok, headers=author).status_code == 200
    assert client.post("/api/notifications/push", json=ok, headers=author).status_code == 200  # повтор — та же запись
    from app.database import SessionLocal
    from app.models import PushSubscription
    with SessionLocal() as db:
        assert db.query(PushSubscription).count() == 1 and db.query(PushSubscription).first().lang == "sah"
    assert client.post("/api/notifications/push/off", json={"endpoint": ok["endpoint"]}, headers=author).status_code == 204
    with SessionLocal() as db:
        assert db.query(PushSubscription).count() == 0


def test_push_is_encrypted_signed_and_sent_on_moderator_decision(client, login, monkeypatch):
    import json
    sent = push_on(monkeypatch)
    from app import push
    admin = login(ADMIN, district_id=1)
    author = login(RESIDENT, district_id=1)
    ua_key, p256dh, auth = browser_keys()
    endpoint = "https://fcm.googleapis.com/fcm/send/device-1234567"
    client.post("/api/notifications/push", json={"endpoint": endpoint, "keys": {"p256dh": p256dh, "auth": auth}}, headers=author)
    idea_id = client.post("/api/ideas", json=IDEA, headers=author).json()["id"]
    assert sent == []  # своё действие автора — без уведомления
    client.post(f"/api/admin/ideas/{idea_id}/moderate", json={"decision": "approve"}, headers=admin)
    assert len(sent) == 1
    url, body, headers = sent[0]
    assert url == endpoint and headers["Content-Encoding"] == "aes128gcm" and headers["TTL"] == "86400"
    message = json.loads(decrypt(body, ua_key, auth))
    assert message["url"] == f"/#/idea/{idea_id}" and IDEA["title"] in message["body"] and "проверку" in message["body"]
    # подпись VAPID проверяется открытым ключом сервера
    import base64 as _b64
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.hazmat.primitives.asymmetric.utils import encode_dss_signature
    token = headers["Authorization"].split("t=")[1].split(",")[0]
    k = headers["Authorization"].split("k=")[1]
    assert k == push.public_key()
    head, claims, sig = token.split(".")
    raw = push.unb64u(sig)
    pub = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), push.unb64u(k))
    pub.verify(encode_dss_signature(int.from_bytes(raw[:32], "big"), int.from_bytes(raw[32:], "big")), f"{head}.{claims}".encode(), ec.ECDSA(hashes.SHA256()))
    data = json.loads(push.unb64u(claims))
    assert data["aud"] == "https://fcm.googleapis.com" and data["sub"] == "https://kuorat-kuolaha.ru"


def test_push_subscription_removed_when_service_says_gone_and_on_account_delete(client, login, monkeypatch):
    push_on(monkeypatch)
    from app import push
    from app.database import SessionLocal
    from app.models import PushSubscription
    monkeypatch.setattr(push.httpx, "post", lambda url, content, headers, timeout: _Resp(410))
    admin = login(ADMIN, district_id=1)
    author = login(RESIDENT, district_id=1)
    _, p256dh, auth = browser_keys()
    client.post("/api/notifications/push", json={"endpoint": "https://updates.push.services.mozilla.com/wpush/v2/gone1", "keys": {"p256dh": p256dh, "auth": auth}}, headers=author)
    idea_id = client.post("/api/ideas", json=IDEA, headers=author).json()["id"]
    client.post(f"/api/admin/ideas/{idea_id}/moderate", json={"decision": "approve"}, headers=admin)
    with SessionLocal() as db:
        assert db.query(PushSubscription).count() == 0
    client.post("/api/notifications/push", json={"endpoint": "https://fcm.googleapis.com/fcm/send/device-77777777", "keys": {"p256dh": p256dh, "auth": auth}}, headers=author)
    assert client.delete("/api/auth/me", headers=author).status_code == 204
    with SessionLocal() as db:
        assert db.query(PushSubscription).count() == 0


# — комментарии к идеям и удаление идеи модератором —
def test_comments_on_idea_collecting_support_and_done(client, login):
    admin, author, idea_id = approved_idea(client, login)
    neighbour = login(NEIGHBOUR)
    assert client.get(f"/api/ideas/{idea_id}/comments").json() == []
    assert client.post(f"/api/ideas/{idea_id}/comments", json={"text": "Поддерживаю, очень нужно"}).status_code == 401
    res = client.post(f"/api/ideas/{idea_id}/comments", json={"text": "Поддерживаю, очень нужно"}, headers=neighbour)
    assert res.status_code == 201 and res.json()["mine"] is True
    listed = client.get(f"/api/ideas/{idea_id}/comments").json()
    assert [c["text"] for c in listed] == ["Поддерживаю, очень нужно"]
    assert [i for i in client.get("/api/ideas").json() if i["id"] == idea_id][0]["comment_count"] == 1
    # жалоба и модерация — те же, что у комментариев к голосованиям
    cid = listed[0]["id"]
    assert client.post(f"/api/comments/{cid}/report", json={"reason": "spam"}, headers=author).status_code == 201
    mod = [c for c in client.get("/api/admin/comments", headers=admin).json() if c["id"] == cid][0]
    assert mod["idea_id"] == idea_id and mod["survey_id"] is None and mod["survey_title"] == IDEA["title"] and mod["reports"] == 1
    # на проверке у модератора комментариев нет
    fresh = client.post("/api/ideas", json=IDEA, headers=author).json()["id"]
    assert client.get(f"/api/ideas/{fresh}/comments").status_code == 404
    assert client.post(f"/api/ideas/{fresh}/comments", json={"text": "Рано обсуждать"}, headers=neighbour).status_code == 404
    # «Было — Стало»: реализованная идея тоже обсуждается
    from app.database import SessionLocal
    from app.models import Initiative
    with SessionLocal() as db:
        db.get(Initiative, idea_id).status = "completed"
        db.commit()
    assert client.post(f"/api/ideas/{idea_id}/comments", json={"text": "Сделали отлично"}, headers=neighbour).status_code == 201


def test_old_comments_table_is_rebuilt_keeping_rows(tmp_path):
    from sqlalchemy import create_engine, text, inspect as sa_inspect
    from app import database
    db_file = tmp_path / "old.db"
    eng = create_engine(f"sqlite:///{db_file.as_posix()}")
    with eng.begin() as c:
        c.execute(text("CREATE TABLE comments (id INTEGER PRIMARY KEY, survey_id INTEGER NOT NULL, user_id INTEGER NOT NULL, "
                       "text VARCHAR(500) NOT NULL, hidden BOOLEAN NOT NULL, created_at DATETIME NOT NULL)"))
        c.execute(text("CREATE INDEX ix_comments_survey_id ON comments (survey_id)"))
        c.execute(text("INSERT INTO comments VALUES (7, 1, 2, 'старый комментарий', 0, '2026-12-01 10:00:00')"))
        c.execute(text("CREATE TABLE comment_reports (id INTEGER PRIMARY KEY, comment_id INTEGER NOT NULL REFERENCES comments (id), "
                       "user_id INTEGER NOT NULL, reason VARCHAR(20) NOT NULL)"))
        c.execute(text("INSERT INTO comment_reports VALUES (1, 7, 3, 'spam')"))
    old_engine = database.engine
    database.engine = eng
    try:
        database.migrate_comment_targets()
        database.migrate_comment_targets()  # повторный запуск ничего не меняет
    finally:
        database.engine = old_engine
    cols = {col["name"]: col for col in sa_inspect(eng).get_columns("comments")}
    assert cols["survey_id"]["nullable"] and "idea_id" in cols
    with eng.begin() as c:
        assert c.execute(text("SELECT id, text FROM comments")).all() == [(7, "старый комментарий")]
        c.execute(text("INSERT INTO comments (idea_id, user_id, text, hidden, created_at) VALUES (3, 2, 'к идее', 0, '2026-12-04 10:00:00')"))
        # жалобы по-прежнему ссылаются на comments, а не на временную таблицу
        ddl = c.execute(text("SELECT sql FROM sqlite_master WHERE name = 'comment_reports'")).scalar()
        assert "comments__old" not in ddl and "REFERENCES comments" in ddl
        assert c.execute(text("SELECT r.reason FROM comment_reports r JOIN comments m ON m.id = r.comment_id")).all() == [("spam",)]


def test_moderator_removes_idea_collecting_support(client, login):
    admin, author, idea_id = approved_idea(client, login)
    resident = login(NEIGHBOUR)
    assert client.post(f"/api/admin/ideas/{idea_id}/remove", json={"reason": "Нарушает правила"}, headers=resident).status_code == 403
    assert client.post(f"/api/admin/ideas/{idea_id}/remove", json={"reason": "x"}, headers=admin).status_code == 422
    res = client.post(f"/api/admin/ideas/{idea_id}/remove", json={"reason": "Такая идея уже реализована"}, headers=admin)
    assert res.status_code == 200 and res.json()["status"] == "deleted"
    assert client.get(f"/api/ideas/{idea_id}").status_code == 404
    assert idea_id not in [i["id"] for i in client.get("/api/ideas").json()]
    notes = client.get("/api/notifications?limit=10", headers=author).json()["items"]
    assert notes[0]["kind"] == "removed" and notes[0]["comment"] == "Такая идея уже реализована"
    # удалить можно только на сборе поддержки
    fresh = client.post("/api/ideas", json=IDEA, headers=author).json()["id"]
    assert client.post(f"/api/admin/ideas/{fresh}/remove", json={"reason": "Нарушает правила"}, headers=admin).status_code == 409
