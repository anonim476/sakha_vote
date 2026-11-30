"""B.5–B.8: лента и подача идей, поддержка, голосование, результаты."""
from datetime import datetime, timezone

from app.database import SessionLocal
from app.models import Initiative, Survey, SurveyOption, Vote

RESIDENT = "+79141110001"
NEIGHBOUR = "+79141110002"
OUTSIDER = "+79141110003"
IDEA = {"title": "Фонари во дворе", "description": "Во дворе нет освещения зимой.", "district_id": 1}


def set_status(idea_id, status):
    # эндпоинты модератора появятся на этапе B.9, поэтому статус задаётся напрямую
    with SessionLocal() as db:
        db.get(Initiative, idea_id).status = status
        db.commit()


def make_survey(scope="district", status="active", start=2000, end=None):
    with SessionLocal() as db:
        survey = Survey(
            title="Ставим фонари?", scope=scope, district_id=1 if scope == "district" else None, status=status,
            starts_at=datetime(start, 1, 1, tzinfo=timezone.utc),
            ends_at=datetime(end, 1, 1, tzinfo=timezone.utc) if end else None, created_by=1,
        )
        survey.options = [SurveyOption(text="Да"), SurveyOption(text="Нет"), SurveyOption(text="Не знаю")]
        db.add(survey)
        db.commit()
        return survey.id, [option.id for option in survey.options]


def test_new_idea_is_visible_only_to_author(client, login):
    author = login(RESIDENT, district_id=1)
    created = client.post("/api/ideas", json=IDEA, headers=author)
    assert created.status_code == 201
    assert client.get("/api/ideas").json() == []
    assert client.get("/api/ideas", headers=login(NEIGHBOUR, district_id=1)).json() == []
    assert client.get("/api/ideas", headers=author).json()[0]["status"] == "moderation"


def test_idea_fields_are_validated(client, login):
    author = login(RESIDENT, district_id=1)
    assert client.post("/api/ideas", json=IDEA).status_code == 401
    assert client.post("/api/ideas", json={**IDEA, "title": "а"}, headers=author).status_code == 422
    assert client.post("/api/ideas", json={**IDEA, "description": "коротко"}, headers=author).status_code == 422
    assert client.post("/api/ideas", json={**IDEA, "district_id": 2}, headers=author).status_code == 403


def test_ideas_are_filtered_by_district_and_status(client, login):
    first = client.post("/api/ideas", json=IDEA, headers=login(RESIDENT, district_id=1)).json()["id"]
    second = client.post("/api/ideas", json={**IDEA, "district_id": 2}, headers=login(OUTSIDER, district_id=2)).json()["id"]
    set_status(first, "support")
    set_status(second, "voting")
    ids = lambda **params: [idea["id"] for idea in client.get("/api/ideas", params=params).json()]
    assert ids(district_id=1) == [first]
    assert ids(status="voting") == [second]
    assert ids(district_id=1, status="voting") == []


def test_support_rules(client, login):
    author = login(RESIDENT, district_id=1)
    neighbour = login(NEIGHBOUR, district_id=1)
    idea_id = client.post("/api/ideas", json=IDEA, headers=author).json()["id"]
    url = f"/api/ideas/{idea_id}/support"
    assert client.post(url, headers=author).status_code == 409  # ещё на модерации
    set_status(idea_id, "support")
    assert client.post(url, headers=login(OUTSIDER, district_id=2)).status_code == 403
    assert client.post(url, headers=author).json()["support_count"] == 1
    listed = client.get("/api/ideas", headers=author).json()[0]
    assert (listed["support_count"], listed["support_threshold"], listed["supported"]) == (1, 2, True)
    assert client.post(url, headers=author).status_code == 409
    assert client.post(url, headers=neighbour).json()["status"] == "ready_for_survey"


def test_vote_once_per_phone_even_from_second_device(client, login):
    first_device = login(RESIDENT, district_id=1)
    second_device = login("8 (914) 111-00-01")
    survey_id, options = make_survey()
    ballot = {"survey_id": survey_id, "option_id": options[0]}
    assert client.post("/api/vote", json=ballot, headers=login(OUTSIDER, district_id=2)).status_code == 403
    assert client.post("/api/vote", json=ballot, headers=first_device).status_code == 201
    assert client.post("/api/vote", json={**ballot, "option_id": options[1]}, headers=second_device).status_code == 409
    assert client.get(f"/api/surveys/{survey_id}", headers=second_device).json()["voted_option_id"] == options[0]
    assert client.get(f"/api/surveys/{survey_id}").json()["voted_option_id"] is None
    with SessionLocal() as db:
        assert db.query(Vote).filter(Vote.survey_id == survey_id).count() == 1


def test_inactive_survey_is_forbidden(client, login):
    headers = login(RESIDENT, district_id=1)
    for expected, params in ((403, {"start": 2999}), (403, {"end": 2001}), (403, {"status": "closed"}), (201, {})):
        survey_id, options = make_survey(**params)
        assert client.post("/api/vote", json={"survey_id": survey_id, "option_id": options[0]}, headers=headers).status_code == expected


def test_results_give_percent_per_option(client, login):
    users = [login(phone, district_id=1) for phone in (RESIDENT, NEIGHBOUR, OUTSIDER)]
    survey_id, options = make_survey()
    empty = client.get("/api/results", params={"survey_id": survey_id}).json()
    assert (empty["total"], [row["percent"] for row in empty["results"]]) == (0, [0, 0, 0])
    for headers, option in zip(users, (options[0], options[0], options[1])):
        client.post("/api/vote", json={"survey_id": survey_id, "option_id": option}, headers=headers)
    data = client.get("/api/results", params={"survey_id": survey_id}).json()
    assert (data["total"], [row["percent"] for row in data["results"]]) == (3, [67, 33, 0])
    assert [s["id"] for s in client.get("/api/surveys").json()] == [survey_id]
