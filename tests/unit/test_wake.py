import base64
import hashlib
import json

import pytest

from wake import lambda_function as wake

CODE = "correct-horse-42"


class FakeEC2:
    def __init__(self, state: str):
        self.state = state
        self.started: list[list[str]] = []

    def describe_instances(self, InstanceIds):  # noqa: N803 (boto3's argument name)
        return {"Reservations": [{"Instances": [{"State": {"Name": self.state}}]}]}

    def start_instances(self, InstanceIds):  # noqa: N803
        self.started.append(InstanceIds)


@pytest.fixture
def env(monkeypatch):
    monkeypatch.setenv("INSTANCE_ID", "i-123")
    monkeypatch.setenv("SITE_URL", "https://1-2-3-4.sslip.io/")
    monkeypatch.setenv("ACCESS_CODE_SHA256", hashlib.sha256(CODE.encode()).hexdigest())

    def _with(state: str, ready: bool = False) -> FakeEC2:
        fake = FakeEC2(state)
        monkeypatch.setattr(wake, "_ec2", fake)
        monkeypatch.setattr(wake, "site_ready", lambda: ready)
        return fake

    return _with


def call(method: str, path: str, body: dict | None = None, b64: bool = False) -> tuple[int, dict]:
    event = {"requestContext": {"http": {"method": method}}, "rawPath": path}
    if body is not None:
        raw = json.dumps(body)
        event["body"] = base64.b64encode(raw.encode()).decode() if b64 else raw
        event["isBase64Encoded"] = b64
    reply = wake.lambda_handler(event)
    return reply["statusCode"], json.loads(reply["body"])


@pytest.mark.parametrize("b64", [False, True])
def test_start_boots_a_stopped_instance(env, b64):
    fake = env("stopped")
    assert call("POST", "/start", {"access_code": CODE}, b64) == (200, {"state": "pending"})
    assert fake.started == [["i-123"]]


@pytest.mark.parametrize("body", [{"access_code": "nope"}, {}, {"access_code": 42}])
def test_start_needs_the_access_code(env, body):
    fake = env("stopped")
    status, data = call("POST", "/start", body)
    assert (status, data["error"]) == (401, "bad_access_code")
    assert fake.started == []


def test_no_configured_hash_means_nobody_can_start(env, monkeypatch):
    fake = env("stopped")
    monkeypatch.delenv("ACCESS_CODE_SHA256")
    assert call("POST", "/start", {"access_code": ""})[0] == 401
    assert fake.started == []


@pytest.mark.parametrize("state", ["running", "pending", "stopping"])
def test_start_leaves_other_states_alone(env, state):
    fake = env(state)
    assert call("POST", "/start", {"access_code": CODE}) == (200, {"state": state})
    assert fake.started == []


@pytest.mark.parametrize(
    ("state", "site", "ready"),
    [("running", True, True), ("running", False, False), ("stopped", True, False)],
)
def test_status_is_ready_only_when_running_and_the_site_answers(env, state, site, ready):
    env(state, ready=site)
    assert call("GET", "/status") == (200, {"state": state, "ready": ready})


def test_page_embeds_the_site_url(env):
    env("stopped")
    reply = wake.lambda_handler({"requestContext": {"http": {"method": "GET"}}, "rawPath": "/"})
    assert reply["statusCode"] == 200
    assert 'const SITE = "https://1-2-3-4.sslip.io";' in reply["body"]
    assert "__SITE_URL__" not in reply["body"]


def test_aws_errors_use_the_error_shape(env, monkeypatch):
    fake = env("stopped")

    def boom(**_):
        raise RuntimeError("UnauthorizedOperation")

    monkeypatch.setattr(fake, "describe_instances", boom)
    error = {"error": "aws_error", "detail": "UnauthorizedOperation"}
    assert call("GET", "/status") == (500, error)


def test_unknown_route(env):
    env("stopped")
    assert call("GET", "/nope")[0] == 404
