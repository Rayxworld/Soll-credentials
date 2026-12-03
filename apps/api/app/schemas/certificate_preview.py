from pydantic import BaseModel, ConfigDict, Field, field_validator


class CertificatePreviewRequest(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    certificate_title: str = Field(default="Certificate of Participation", min_length=5, max_length=100)
    signatory_label: str = Field(default="Authorised Representative", min_length=3, max_length=80)
    accent_color: str = Field(default="#222222", pattern=r"^#[0-9a-fA-F]{6}$")

    @field_validator("certificate_title", "signatory_label")
    @classmethod
    def reject_blank_values(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("This field cannot be blank.")
        return value
