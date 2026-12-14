import json
import shutil

from src.case_engine.loader import DEFAULT_DATA_ROOT


def test_motive_options_expose_only_choices(client):
    response = client.get("/api/v1/cases/case_001/motive-options")
    assert response.status_code == 200
    data = response.json()["data"]
    resolution = json.loads((DEFAULT_DATA_ROOT / "case_001" / "resolution.json").read_text(encoding="utf-8"))
    assert data["items"] == resolution["motive_options"]
    assert data["count"] == len(data["items"])
    assert all(set(option) == {"motive_id", "text"} for option in data["items"])
    assert "accepted_motive_ids" not in str(data)


def test_motive_options_unknown_case(client):
    assert client.get("/api/v1/cases/no_such_case/motive-options").status_code == 404


def test_broken_resolution_returns_server_error(make_client, tmp_path):
    shutil.copytree(DEFAULT_DATA_ROOT / "case_001", tmp_path / "case_001")
    (tmp_path / "case_001" / "resolution.json").write_text("{broken", encoding="utf-8")
    client = make_client(case_ids=("case_001",), case_data_root=tmp_path)
    response = client.get("/api/v1/cases/case_001/motive-options")
    assert response.status_code == 500
    assert response.json()["error"]["code"] == "RESOLUTION_UNAVAILABLE"
