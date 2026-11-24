"""Browser frontend: `uvicorn web.main:app --port 8080` (or `python -m web`).

Serves the static call page in `web/static/` and issues LiveKit access tokens for it. Each call
gets a fresh room; the agent worker registers without an agent name, so LiveKit dispatches it
into every new room automatically.
"""

import hmac
import secrets
from datetime import timedelta
from pathlib import Path
from typing import Annotated

import httpx
from fastapi import Depends, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from livekit import api
from pydantic import BaseModel, Field

from common.voices import VOICE_ATTRIBUTE, Voice
from web.config import WebSettings, get_web_settings

STATIC_DIR = Path(__file__).resolve().parent / "static"

Settings = Annotated[WebSettings, Depends(get_web_settings)]


class TokenRequest(BaseModel):
    access_code: str | None = Field(default=None, max_length=256)
    participant_name: str | None = Field(default=None, max_length=64)
    # The agent's TTS voice; omitted means the model server's default (model_server.tts_voice).
    voice: Voice | None = None


class TokenResponse(BaseModel):
    server_url: str
    participant_token: str
    room_name: str
    participant_identity: str


class ConfigResponse(BaseModel):
    access_code_required: bool
    livekit_configured: bool


def _error(status_code: int, code: str, detail: str) -> JSONResponse:
    return JSONResponse(status_code=status_code, content={"error": code, "detail": detail})


def build_token(
    settings: WebSettings, identity: str, name: str, room: str, voice: Voice | None = None
) -> str:
    grants = api.VideoGrants(
        room_join=True,
        room=room,
        can_publish=True,
        # The page only sends its microphone; no camera or screen share into the agent's room.
        can_publish_sources=["microphone"],
        can_subscribe=True,
        can_publish_data=True,
        # Lets the page change its `voice` attribute mid-call (the agent reads it per sentence).
        can_update_own_metadata=True,
    )
    token = (
        api.AccessToken(settings.livekit_api_key, settings.livekit_api_secret)
        .with_identity(identity)
        .with_name(name)
        .with_grants(grants)
        .with_ttl(timedelta(seconds=settings.web_token_ttl_s))
    )
    if voice:
        # Set at join time, so the agent's greeting is already in the chosen voice.
        token = token.with_attributes({VOICE_ATTRIBUTE: voice})
    return token.to_jwt()


def create_app() -> FastAPI:
    app = FastAPI(title="Nepali voice web", version="0.1.0", docs_url=None, redoc_url=None)

    @app.exception_handler(RequestValidationError)
    async def _bad_request(_: Request, exc: RequestValidationError) -> JSONResponse:
        # Same {"error", "detail"} shape as every other error from this app and the model server.
        first = exc.errors()[0] if exc.errors() else {}
        field = ".".join(str(part) for part in first.get("loc", ()) if part != "body")
        message = first.get("msg", "invalid request")
        return _error(422, "bad_request", f"{field}: {message}" if field else message)

    @app.get("/api/health")
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/api/ready", responses={503: {"description": "agent not registered yet"}})
    async def ready(settings: Settings) -> JSONResponse:
        url = settings.web_agent_health_url
        if url:
            try:
                async with httpx.AsyncClient(timeout=3) as client:
                    ok = (await client.get(url)).status_code == 200
            except httpx.HTTPError:
                ok = False
            if not ok:
                return _error(503, "agent_not_ready", "the agent is not registered with LiveKit")
        return JSONResponse({"ready": True}, headers={"Cache-Control": "no-store"})

    @app.get("/api/config")
    async def config(settings: Settings) -> ConfigResponse:
        return ConfigResponse(
            access_code_required=bool(settings.web_access_code),
            livekit_configured=settings.livekit_configured,
        )

    @app.post(
        "/api/token",
        response_model=TokenResponse,
        responses={401: {"description": "wrong access code"}, 503: {"description": "no LiveKit"}},
    )
    async def token(settings: Settings, body: TokenRequest | None = None) -> JSONResponse:
        body = body or TokenRequest()
        if not settings.livekit_configured:
            return _error(
                503,
                "livekit_not_configured",
                "livekit.url, livekit.api_key and livekit.api_secret must be set",
            )
        expected = settings.web_access_code
        given = body.access_code or ""
        if expected and not hmac.compare_digest(given.encode(), expected.encode()):
            return _error(401, "bad_access_code", "wrong access code")

        room = f"{settings.web_room_prefix}{secrets.token_hex(6)}"
        identity = f"caller-{secrets.token_hex(4)}"
        name = (body.participant_name or "").strip() or "Caller"
        response = TokenResponse(
            server_url=settings.livekit_url or "",
            participant_token=build_token(settings, identity, name, room, body.voice),
            room_name=room,
            participant_identity=identity,
        )
        # Tokens are credentials: never cache them.
        return JSONResponse(response.model_dump(), headers={"Cache-Control": "no-store"})

    # Last: the static mount at "/" would otherwise shadow the API routes.
    app.mount("/", StaticFiles(directory=STATIC_DIR, html=True), name="static")
    return app


app = create_app()
