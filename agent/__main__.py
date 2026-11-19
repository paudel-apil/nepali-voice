"""`python -m agent console|dev|start`"""

import sys

from livekit.agents import cli

from agent.config import MissingSettingError, get_agent_settings
from agent.worker import server

# Modes that connect to a LiveKit server (console runs locally without one).
_LIVEKIT_MODES = {"dev", "start", "connect"}


def _check_settings() -> None:
    settings = get_agent_settings()
    required = ["groq_api_key"]
    if _LIVEKIT_MODES.intersection(sys.argv[1:2]):
        required += ["livekit_url", "livekit_api_key", "livekit_api_secret"]
    try:
        settings.require(*required)
    except MissingSettingError as e:
        sys.exit(f"error: {e}")


if __name__ == "__main__":
    if any(cmd in sys.argv[1:2] for cmd in ("console", *_LIVEKIT_MODES)):
        _check_settings()
    cli.run_app(server)
