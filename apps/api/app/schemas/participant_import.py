from pydantic import BaseModel, ConfigDict, Field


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
