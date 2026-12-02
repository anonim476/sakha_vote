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
    body = {"phone": RESIDENT, "code": "1234", "adult": True}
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
    bad = client.post("/api/auth/verify-code", json={"phone": RESIDENT, "code": "1234", "district_id": 999, "adult": True})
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
    assert client.post("/api/auth/verify-code", json={**body, "adult": True}).status_code == 200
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


def test_pages_are_revalidated_but_api_is_untouched(client):
    assert client.get("/js/api.js").headers["cache-control"] == "no-cache"
    assert "cache-control" not in client.get("/api/districts").headers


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
            r = client.post("/api/auth/verify-code", json={"phone": ADMIN, "code": f"{guesses:04d}", "adult": True})
            guesses += 1
            assert r.status_code in (401, 429)
    assert guesses <= 5  # после пяти ошибок номер заблокирован, подбор невозможен
    assert client.post("/api/auth/verify-code", json={"phone": ADMIN, "code": "0137", "adult": True}).status_code == 429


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
