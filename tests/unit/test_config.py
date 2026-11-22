from pathlib import Path

import pytest
import yaml

from agent.config import AgentSettings, MissingSettingError
from app.config import Settings
from common.yaml_config import PROJECT_ROOT, load_sections
from web.config import WebSettings

EXAMPLE = PROJECT_ROOT / "application.example.yml"

CONFIG = """
livekit:
  url: wss://demo.livekit.cloud
  api_key: YOUR_LIVEKIT_API_KEY
  api_secret: ""
groq:
  api_key: gsk_test
  model: qwen/qwen3-32b
agent:
  models_url: http://gpu-box:9000
web:
  port: 8181
  access_code: open-sesame
  public_domain: voice.example.org
model_server:
  device: cpu
  tts_voice: male
  tts_male_speed: 0.9
  asr_model_path: asr/custom.nemo
shared:
  tts_sr: 22050
  models_api_key: s3cret
"""


@pytest.fixture
def config_file(tmp_path, monkeypatch) -> Path:
    path = tmp_path / "application.yml"
    path.write_text(CONFIG, encoding="utf-8")
    monkeypatch.setenv("APP_CONFIG", str(path))
    return path


def test_agent_reads_its_sections(config_file):
    s = AgentSettings()
    assert s.livekit_url == "wss://demo.livekit.cloud"
    assert s.groq_api_key == "gsk_test"
    assert s.groq_model == "qwen/qwen3-32b"
    assert s.models_url == "http://gpu-box:9000"
    assert s.models_api_key == "s3cret"


def test_placeholders_and_blanks_count_as_unset(config_file):
    s = AgentSettings()
    assert s.livekit_api_key is None  # YOUR_... placeholder
    assert s.livekit_api_secret is None  # empty string
    with pytest.raises(MissingSettingError, match="livekit.api_key, livekit.api_secret"):
        s.require("groq_api_key", "livekit_api_key", "livekit_api_secret")


def test_model_server_reads_its_sections(config_file):
    s = Settings()
    assert s.device == "cpu"
    assert s.tts_voice == "male"
    assert s.tts_male_speed == 0.9
    assert s.tts_female_speed == 1.2  # default
    assert s.models_api_key == "s3cret"
    # Relative paths resolve against the project root, not the working directory.
    assert s.asr_model_path == PROJECT_ROOT / "asr" / "custom.nemo"


def test_sections_do_not_leak_between_processes(config_file):
    # The agent never sees model_server keys and the server never sees groq keys.
    assert "device" not in AgentSettings.model_fields
    assert not hasattr(Settings(), "groq_api_key")


def test_web_reads_its_sections(config_file, monkeypatch):
    s = WebSettings()
    assert s.livekit_url == "wss://demo.livekit.cloud"
    assert s.web_port == 8181
    assert s.web_access_code == "open-sesame"
    assert s.web_public_domain == "voice.example.org"
    assert s.web_room_prefix == "web-"  # default
    assert not s.livekit_configured  # api_key is a placeholder, api_secret is blank
    assert not hasattr(s, "groq_api_key")
    monkeypatch.setenv("WEB_ACCESS_CODE", "from-env")
    assert WebSettings().web_access_code == "from-env"


def test_environment_overrides_file(config_file, monkeypatch):
    monkeypatch.setenv("GROQ_MODEL", "llama-3.1-8b-instant")
    monkeypatch.setenv("DEVICE", "cuda")
    assert AgentSettings().groq_model == "llama-3.1-8b-instant"
    assert Settings().device == "cuda"


def test_missing_file_falls_back_to_defaults(tmp_path, monkeypatch):
    monkeypatch.setenv("APP_CONFIG", str(tmp_path / "absent.yml"))
    s = AgentSettings()
    assert s.groq_api_key is None and s.models_url == "http://localhost:9000"


def test_example_file_keys_all_map_to_settings():
    """A typo in application.example.yml would be silently ignored; catch it here."""
    data = yaml.safe_load(EXAMPLE.read_text(encoding="utf-8"))
    all_fields = AgentSettings.model_fields | Settings.model_fields | WebSettings.model_fields
    prefixes = {"livekit": "livekit_", "groq": "groq_", "web": "web_"}
    for section, values in data.items():
        for key in values:
            field = prefixes.get(section, "") + key
            known = field in all_fields
            assert known, f"{section}.{key} in application.example.yml matches no setting"


def test_example_file_has_placeholders_for_every_secret():
    flat = load_sections(EXAMPLE, {"livekit": "livekit_", "groq": "groq_"})
    # Secrets are placeholders (dropped as unset); only non-secret defaults remain.
    assert "groq_api_key" not in flat and "livekit_url" not in flat
    assert flat["groq_model"] == "llama-3.3-70b-versatile"


def test_every_setting_is_documented_in_example_file():
    """New settings must be added to application.example.yml too (see CLAUDE.md)."""
    data = yaml.safe_load(EXAMPLE.read_text(encoding="utf-8"))
    prefixes = {"livekit": "livekit_", "groq": "groq_", "web": "web_"}
    documented = {prefixes.get(sec, "") + key for sec, vals in data.items() for key in vals}
    fields = set(AgentSettings.model_fields) | set(Settings.model_fields)
    missing = (fields | set(WebSettings.model_fields)) - documented
    assert not missing, f"settings missing from application.example.yml: {sorted(missing)}"


@pytest.mark.parametrize(
    "argv,expected",
    [
        ([], []),
        (["--help"], []),
        (["download-files"], []),
        (["console"], ["groq_api_key"]),
        (
            ["dev"],
            ["groq_api_key", "livekit_url", "livekit_api_key", "livekit_api_secret"],
        ),
        # LiveKit's own CLI flags satisfy the LiveKit requirements.
        (
            ["start", "--url", "wss://x", "--api-key=K", "--api-secret", "S"],
            ["groq_api_key"],
        ),
        (["start", "--url", "wss://x"], ["groq_api_key", "livekit_api_key", "livekit_api_secret"]),
    ],
)
def test_required_settings_per_command(argv, expected):
    from agent.config import required_settings

    assert required_settings(argv) == expected
