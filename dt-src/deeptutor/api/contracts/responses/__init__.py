"""Shared response base keeps existing additional wire fields during contract adoption."""

from pydantic import BaseModel, ConfigDict


class ResponsePayload(BaseModel):
    model_config = ConfigDict(extra="allow", populate_by_name=True, defer_build=True)
