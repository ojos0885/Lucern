"""Response fields serialized by the notebook API."""

from __future__ import annotations

from . import ResponsePayload


class HealthCheckResponse(ResponsePayload):
    service: str
    status: str


class ListNotebooksResponse(ResponsePayload):
    total: int


class CreateNotebookResponseNotebook(ResponsePayload):
    name: str = None


class CreateNotebookResponse(ResponsePayload):
    notebook: CreateNotebookResponseNotebook = None
    success: bool


class GetNotebookResponseRecordsItem(ResponsePayload):
    title: str = None


class GetNotebookResponse(ResponsePayload):
    records: list[GetNotebookResponseRecordsItem] = None


class UpdateNotebookResponse(ResponsePayload):
    success: bool


class DeleteNotebookResponse(ResponsePayload):
    message: str
    success: bool


class AddRecordResponse(ResponsePayload):
    success: bool
    summary: str


RemoveRecordResponse = DeleteNotebookResponse


class LocateRecordResponse(ResponsePayload):
    record_id: str


class UpdateRecordResponseRecord(ResponsePayload):
    kb_name: str | None = None
    title: str = None


class UpdateRecordResponse(ResponsePayload):
    record: UpdateRecordResponseRecord = None
    success: bool


CopyRecordResponse = UpdateNotebookResponse


MoveRecordResponse = UpdateNotebookResponse
