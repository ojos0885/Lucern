"""Response fields serialized by the visualize API."""

from __future__ import annotations

from . import ResponsePayload


class ListVisualizersResponse(ResponsePayload):
    schema_version: str
