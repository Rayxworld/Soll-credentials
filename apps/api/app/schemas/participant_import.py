from pydantic import BaseModel, ConfigDict, Field
from uuid import UUID


class ParticipantImportPreviewRow(BaseModel):
    model_config = ConfigDict(frozen=True)
    source_row: int = Field(ge=2)
    full_name: str = Field(min_length=1, max_length=200)
    email: str = Field(min_length=3, max_length=320)
    course_selected: str | None = None


class ParticipantImportPreview(BaseModel):
    model_config = ConfigDict(frozen=True)
    source_rows: int = Field(ge=0)
    eligible_count: int = Field(ge=0)
    not_joined_count: int = Field(ge=0)
    not_approved_count: int = Field(ge=0)
    invalid_count: int = Field(ge=0)
    duplicate_count: int = Field(ge=0)
    participants: list[ParticipantImportPreviewRow]
    issues: list[str]


class ParticipantImportResult(BaseModel):
    model_config = ConfigDict(frozen=True)
    batch_id: UUID
    program_id: UUID
    source_sha256: str
    source_rows: int
    eligible_count: int
    created_count: int
    already_present_count: int
    not_joined_count: int
    not_approved_count: int
    invalid_count: int
    duplicate_count: int
    idempotent_replay: bool


from datetime import datetime


class RecipientListItem(BaseModel):
    model_config = ConfigDict(frozen=True)
    id: UUID
    full_name: str
    email: str | None
    course_selected: str | None
    program_id: UUID | None
    program_name: str | None
    created_at: datetime
