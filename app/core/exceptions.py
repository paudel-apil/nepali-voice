from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse


class AppError(Exception):
    status_code = 500
    code = "internal_error"

    def __init__(self, message: str):
        super().__init__(message)
        self.message = message


class ModelNotReadyError(AppError):
    status_code = 503
    code = "model_not_ready"


class BadAudioError(AppError):
    status_code = 400
    code = "bad_audio"


class BadTextError(AppError):
    status_code = 400
    code = "bad_text"


class PayloadTooLargeError(AppError):
    status_code = 413
    code = "payload_too_large"


def register_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(AppError)
    async def _handle_app_error(_: Request, exc: AppError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code, content={"error": exc.code, "detail": exc.message}
        )
