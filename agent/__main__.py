"""`python -m agent console|dev|start`"""

import sys

from livekit.agents import cli

from agent.config import MissingSettingError, get_agent_settings, required_settings
from agent.worker import server

if __name__ == "__main__":
    try:
        get_agent_settings().require(*required_settings(sys.argv[1:]))
    except MissingSettingError as e:
        sys.exit(f"error: {e}")
    cli.run_app(server)
