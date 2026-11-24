import httpx
import pytest
from fastapi.testclient import TestClient
from livekit import api
from pydantic import ValidationError

from web.config import WebSettings, get_web_settings
from web.main import app

KEY, SECRET = "APItestkey", "test-secret-that-is-long-enough-for-hs256"


def make_settings(**overrides) -> WebSettings:
    # Constructor args beat env vars and application.yml, so the developer's setup never leaks in.
    values = {
        "livekit_url": "wss://demo.livekit.cloud",
        "livekit_api_key": KEY,
        "livekit_api_secret": SECRET,
        "web_access_code": None,
    } | overrides
    return WebSettings(**values)


@pytest.fixture
def client_with():
    def _make(**overrides) -> TestClient:
        settings = make_settings(**overrides)
        app.dependency_overrides[get_web_settings] = lambda: settings
        return TestClient(app)

    yield _make
    app.dependency_overrides.clear()


def test_token_has_join_grants_for_a_fresh_room(client_with):
    client = client_with(web_room_prefix="call-", web_token_ttl_s=120)
    r = client.post("/api/token", json={"participant_name": "राम"})
    assert r.status_code == 200
    assert r.headers["cache-control"] == "no-store"
    body = r.json()
    assert body["server_url"] == "wss://demo.livekit.cloud"
    assert body["room_name"].startswith("call-")

    claims = api.TokenVerifier(KEY, SECRET).verify(body["participant_token"])
    assert claims.identity == body["participant_identity"]
    assert claims.name == "राम"
    grants = claims.video
    assert grants.room == body["room_name"]
    assert grants.room_join and grants.can_publish and grants.can_subscribe
    assert grants.can_publish_data
    assert grants.can_publish_sources == ["microphone"]
    assert grants.can_update_own_metadata  # the page changes its voice attribute mid-call
    assert not grants.room_admin and not grants.room_create
    assert not claims.attributes  # no voice requested: the model server's default applies

    # Every call gets its own room and identity.
    again = client.post("/api/token").json()
    assert again["room_name"] != body["room_name"]
    assert again["participant_identity"] != body["participant_identity"]


def test_access_code_is_enforced(client_with):
    client = client_with(web_access_code="1234")
    assert client.get("/api/config").json()["access_code_required"] is True

    for payload in (None, {}, {"access_code": "0000"}):
        r = client.post("/api/token", json=payload)
        assert r.status_code == 401
        assert r.json()["error"] == "bad_access_code"

    assert client.post("/api/token", json={"access_code": "1234"}).status_code == 200


def test_no_access_code_needed_when_unset(client_with):
    client = client_with()
    assert client.get("/api/config").json() == {
        "access_code_required": False,
        "livekit_configured": True,
    }
    assert client.post("/api/token", json={"access_code": "anything"}).status_code == 200


@pytest.mark.parametrize("missing", ["livekit_url", "livekit_api_key", "livekit_api_secret"])
def test_503_when_livekit_credentials_missing(client_with, missing):
    client = client_with(**{missing: None})
    r = client.post("/api/token", json={})
    assert r.status_code == 503
    assert r.json()["error"] == "livekit_not_configured"
    assert client.get("/api/config").json()["livekit_configured"] is False


def test_participant_name_is_bounded(client_with):
    client = client_with()
    r = client.post("/api/token", json={"participant_name": "x" * 65})
    assert r.status_code == 422
    assert r.json()["error"] == "bad_request"
    assert r.json()["detail"].startswith("participant_name:")


def test_malformed_body_uses_the_error_shape(client_with):
    client = client_with()
    headers = {"Content-Type": "application/json"}
    r = client.post("/api/token", content=b"{not json", headers=headers)
    assert r.status_code == 422
    assert set(r.json()) == {"error", "detail"}


@pytest.mark.parametrize("raw", ["1234", "0123"])
def test_unquoted_numeric_access_code_is_refused(tmp_path, monkeypatch, raw):
    # YAML reads 1234 as an int and 0123 as octal 83; a silently different code would lock
    # everyone out, so the settings refuse it and say how to fix it.
    config = tmp_path / "application.yml"
    config.write_text(f"web:\n  access_code: {raw}\n", encoding="utf-8")
    monkeypatch.setenv("APP_CONFIG", str(config))
    with pytest.raises(ValidationError, match="quote it"):
        WebSettings()

    config.write_text(f'web:\n  access_code: "{raw}"\n', encoding="utf-8")
    assert WebSettings().web_access_code == raw


def test_health_and_static_page(client_with):
    client = client_with()
    assert client.get("/api/health").json() == {"status": "ok"}
    page = client.get("/")
    assert page.status_code == 200
    assert "livekit-client" in page.text
    assert client.get("/app.js").status_code == 200
    assert client.get("/styles.css").status_code == 200


def test_token_carries_the_chosen_voice(client_with):
    client = client_with()
    body = client.post("/api/token", json={"voice": "male"}).json()
    claims = api.TokenVerifier(KEY, SECRET).verify(body["participant_token"])
    assert claims.attributes == {"voice": "male"}


def test_unknown_voice_is_rejected(client_with):
    r = client_with().post("/api/token", json={"voice": "robot"})
    assert r.status_code == 422 and r.json()["error"] == "bad_request"


def test_ready_without_ready_urls(client_with):
    assert client_with().get("/api/ready").json() == {"ready": True}


AGENT, MODELS = "http://agent:8081/", "http://models:9000/v1/health"


@pytest.mark.parametrize(
    ("statuses", "expected"),
    [({AGENT: 200, MODELS: 200}, 200), ({AGENT: 200, MODELS: 503}, 503), ({AGENT: 503}, 503)],
)
def test_ready_needs_every_url(client_with, monkeypatch, statuses, expected):
    async def fake_get(self, url, **_):
        return httpx.Response(statuses.get(url, 200))

    monkeypatch.setattr(httpx.AsyncClient, "get", fake_get)
    client = client_with(web_ready_urls=f" {AGENT}, {MODELS} ,")
    response = client.get("/api/ready")
    assert response.status_code == expected
    if expected == 503:
        assert response.json()["error"] == "not_ready"


def test_ready_is_503_when_a_url_is_unreachable(client_with):
    # Port 9 (discard) is closed: the connection is refused at once.
    client = client_with(web_ready_urls="http://127.0.0.1:9/")
    assert client.get("/api/ready").status_code == 503
