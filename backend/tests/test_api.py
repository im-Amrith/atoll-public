from fastapi.testclient import TestClient

from atoll.api import create_app


def test_health_works_without_a_built_page(tmp_path, engine):
    response = TestClient(create_app(tmp_path, engine)).get("/api/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_missing_page_says_what_to_do(tmp_path):
    response = TestClient(create_app(tmp_path)).get("/")
    assert response.status_code == 503
    assert "npm --prefix frontend run build" in response.text


def test_built_page_does_not_hide_the_api(tmp_path, engine):
    (tmp_path / "index.html").write_text("<h1>Atoll</h1>", encoding="utf-8")
    client = TestClient(create_app(tmp_path, engine))
    assert "Atoll" in client.get("/").text
    assert client.get("/api/health").json() == {"status": "ok"}


def test_start_bat_keeps_windows_line_endings():
    # Without them, Windows cannot find the labels in the file and it stops without a word.
    from pathlib import Path
    data = (Path(__file__).resolve().parents[2] / "start.bat").read_bytes()
    assert data.count(b"\r\n") == data.count(b"\n") > 0 and b"\r\r" not in data
