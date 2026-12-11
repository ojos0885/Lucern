"""Response fields serialized by the health API."""

from __future__ import annotations

from . import ResponsePayload


class WarmupStateResponse(ResponsePayload):
    error: str
    failure_count: int
    frontend_ready: bool
    progress: int
    status: str
    warmed_count: int


WarmupStartResponse = WarmupStateResponse


class RootResponse(ResponsePayload):
    message: str


class HealthLiveResponse(ResponsePayload):
    status: str


class HealthReadyResponse(ResponsePayload):
    reason: str = None
    status: str
