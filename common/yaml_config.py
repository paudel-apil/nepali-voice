"""Load settings from application.yml (shared by the model server and the agent worker).

The file is split into sections; each process reads only the sections it needs and flattens
them into its settings fields, e.g. `groq: {api_key: ...}` -> `groq_api_key`. Precedence:
explicit constructor args > environment variables > application.yml > field defaults.
"""

import os
from pathlib import Path
from typing import Any

import yaml
from pydantic.fields import FieldInfo
from pydantic_settings import BaseSettings, PydanticBaseSettingsSource

PROJECT_ROOT = Path(__file__).resolve().parent.parent
CONFIG_ENV_VAR = "APP_CONFIG"
DEFAULT_CONFIG_PATH = PROJECT_ROOT / "application.yml"

# Values left over from application.example.yml are treated as "not set".
PLACEHOLDER_PREFIX = "YOUR_"


def config_path() -> Path:
    return Path(os.environ.get(CONFIG_ENV_VAR) or DEFAULT_CONFIG_PATH)


def is_placeholder(value: Any) -> bool:
    return isinstance(value, str) and value.strip().upper().startswith(PLACEHOLDER_PREFIX)


def load_sections(path: Path, sections: dict[str, str]) -> dict[str, Any]:
    """Read `path` and flatten the given sections: {section_name: field_prefix}."""
    if not path.is_file():
        return {}
    with path.open(encoding="utf-8") as f:
        data = yaml.safe_load(f) or {}
    if not isinstance(data, dict):
        raise ValueError(f"{path}: expected a mapping at the top level")
    flat: dict[str, Any] = {}
    for section, prefix in sections.items():
        values = data.get(section) or {}
        if not isinstance(values, dict):
            raise ValueError(f"{path}: section '{section}' must be a mapping")
        for key, value in values.items():
            if value is None or value == "" or is_placeholder(value):
                continue  # unset: fall back to env var / default
            flat[f"{prefix}{key}"] = value
    return flat


class YamlSectionsSource(PydanticBaseSettingsSource):
    def __init__(self, settings_cls: type[BaseSettings], sections: dict[str, str]):
        super().__init__(settings_cls)
        self._data = load_sections(config_path(), sections)

    def get_field_value(self, field: FieldInfo, field_name: str) -> tuple[Any, str, bool]:
        return self._data.get(field_name), field_name, False

    def __call__(self) -> dict[str, Any]:
        return {k: v for k, v in self._data.items() if k in self.settings_cls.model_fields}
