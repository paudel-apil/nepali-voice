"""Anthropic LLM with a fixed effort level for low-latency voice turns."""

from typing import Any

from livekit.agents.types import NOT_GIVEN, NotGivenOr
from livekit.agents.utils import is_given
from livekit.plugins import anthropic


class VoiceClaudeLLM(anthropic.LLM):
    """`anthropic.LLM` that sends `output_config.effort` on every request.

    The session calls `chat()` without extra kwargs, so the effort is injected here. Current
    Claude models always think; a low effort keeps the time to first spoken word down.
    """

    def __init__(self, *, effort: str = "low", **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self._effort = effort

    def chat(self, *, extra_kwargs: NotGivenOr[dict[str, Any]] = NOT_GIVEN, **kwargs: Any):
        extra = dict(extra_kwargs) if is_given(extra_kwargs) else {}
        output_config = dict(extra.get("output_config") or {})
        output_config.setdefault("effort", self._effort)
        extra["output_config"] = output_config
        return super().chat(extra_kwargs=extra, **kwargs)
