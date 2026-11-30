import json
from pathlib import Path

from app.main import app, district_labels
from app.routers.auth import normalize_phone


ROOT = Path(__file__).resolve().parents[1]


def test_yakutsk_fixtures_have_expected_shape():
    districts = json.loads((ROOT / "fixtures" / "data_Yakutsk.json").read_text(encoding="utf-8"))
    initiative = json.loads((ROOT / "fixtures" / "example_init_Yakutsk.json").read_text(encoding="utf-8"))
    survey = json.loads((ROOT / "fixtures" / "example_survey_Yakutsk.json").read_text(encoding="utf-8"))

    assert len(districts["districts"]) == 15
    assert initiative["title"].startswith("Освещение во дворе")
    assert initiative["district_id"] == 1
    assert survey["idea_id"] == initiative["id"]
    assert len(survey["options"]) == 3


def test_district_seed_uses_fixture_labels():
    labels = district_labels()
    assert len(labels) == 15
    assert labels[0] == "Автодорожный округ"
    assert "Сайсарский округ" in labels


def test_phone_normalization():
    assert normalize_phone("8 (914) 111-00-01") == "+79141110001"
    assert normalize_phone("+79141110001") == "+79141110001"


def test_openapi_contains_auth_contract():
    paths = app.openapi()["paths"]
    for path in ("/api/auth/request-code", "/api/auth/verify-code", "/api/auth/me", "/api/auth/district", "/api/districts", "/api/ideas",
                 "/api/ideas/{idea_id}/support", "/api/surveys", "/api/vote", "/api/results"):
        assert path in paths
