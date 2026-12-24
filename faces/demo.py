"""DEMO face — owner chief of staff running on an isolated synthetic workspace."""

from __future__ import annotations

from faces.base import FaceSession
from faces.owner import build_owner_session
from tools.base import ToolContext


def build_demo_session(
    *,
    ctx: ToolContext,
    voice_provider: str = "google",
    voice_name: str = "en-US-Neural2-D",
) -> FaceSession:
    return build_owner_session(
        ctx=ctx,
        face="demo",
        voice_provider=voice_provider,
        voice_name=voice_name,
    )
