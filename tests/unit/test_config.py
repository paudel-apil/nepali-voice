from pathlib import Path

import pytest
import yaml

from agent.config import AgentSettings, MissingSettingError
from app.config import Settings
from common.yaml_config import PROJECT_ROOT, load_sections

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
model_server:
  device: cpu
  tts_speaker_id: 1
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
    assert s.tts_speaker_id == 1
    assert s.models_api_key == "s3cret"
    # Relative paths resolve against the project root, not the working directory.
    assert s.asr_model_path == PROJECT_ROOT / "asr" / "custom.nemo"


def test_sections_do_not_leak_between_processes(config_file):
    # The agent never sees model_server keys and the server never sees groq keys.
    assert "device" not in AgentSettings.model_fields
    assert not hasattr(Settings(), "groq_api_key")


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
    agent_fields = AgentSettings.model_fields
    server_fields = Settings.model_fields
    prefixes = {"livekit": "livekit_", "groq": "groq_"}
    for section, values in data.items():
        for key in values:
            field = prefixes.get(section, "") + key
            known = field in agent_fields or field in server_fields
            assert known, f"{section}.{key} in application.example.yml matches no setting"


def test_example_file_has_placeholders_for_every_secret():
    flat = load_sections(EXAMPLE, {"livekit": "livekit_", "groq": "groq_"})
    # Secrets are placeholders (dropped as unset); only non-secret defaults remain.
    assert "groq_api_key" not in flat and "livekit_url" not in flat
    assert flat["groq_model"] == "llama-3.3-70b-versatile"
