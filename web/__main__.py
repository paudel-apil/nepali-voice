"""`python -m web`: serve the browser frontend on web.host:web.port from application.yml."""

import uvicorn

from web.config import get_web_settings

if __name__ == "__main__":
    settings = get_web_settings()
    uvicorn.run("web.main:app", host=settings.web_host, port=settings.web_port)
