"""`python -m agent console|dev|start`"""

from livekit.agents import cli

from agent.worker import server

if __name__ == "__main__":
    cli.run_app(server)
