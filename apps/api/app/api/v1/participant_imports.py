import csv
import io
from collections import Counter
from uuid import UUID

from email_validator import EmailNotValidError, validate_email
from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.v1.dependencies import AuthContext, require_csrf
from app.db.dependencies import get_db
from app.models import Organization, OrganizationMembership
from app.schemas.participant_import import (
    ParticipantImportPreview,
    ParticipantImportPreviewRow,
)

router = APIRouter(prefix="/organizations", tags=["Participant imports"])

MAX_CSV_BYTES = 1_000_000
MAX_CSV_ROWS = 5_000
REQUIRED_COLUMNS = {
    "name",
    "email",
    "has_joined_event",
    "approval_status",
    "choose one of the available courses",
}


@router.post(
    "/{organization_id}/participants/import-preview",
    response_model=ParticipantImportPreview,
)
async def preview_participant_import(
    organization_id: UUID,
    file: UploadFile = File(...),
    auth: AuthContext = Depends(require_csrf),
    db: Session = Depends(get_db),
) -> ParticipantImportPreview:
    """Validate a participant CSV without writing recipients or credentials."""
    organization = db.scalar(
        select(Organization)
        .join(
            OrganizationMembership,
            OrganizationMembership.organization_id == Organization.id,
        )
        .where(
            Organization.id == organization_id,
            OrganizationMembership.user_id == auth.user.id,
            OrganizationMembership.is_active.is_(True),
        )
    )
    if organization is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Organization not found.",
        )
    if not organization.is_active:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Organization is inactive.",
        )

    if not file.filename or not file.filename.lower().endswith(".csv"):
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail="Upload a CSV file.",
        )

    raw = await file.read(MAX_CSV_BYTES + 1)
    await file.close()
    if len(raw) > MAX_CSV_BYTES:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail="CSV file exceeds the 1 MB limit.",
        )

    try:
        decoded = raw.decode("utf-8-sig")
        reader = csv.DictReader(io.StringIO(decoded, newline=""))
        if not reader.fieldnames:
            raise ValueError("The CSV file is empty or has no header row.")

        # Normalize column names but preserve the source column terminology.
        normalized_headers = {
            str(header or "").strip().casefold(): header
            for header in reader.fieldnames
        }
        missing = sorted(REQUIRED_COLUMNS - set(normalized_headers))
        if missing:
            raise ValueError(
                "Missing required CSV columns: " + ", ".join(missing)
            )

        source_rows = []
        for row_number, row in enumerate(reader, start=2):
            if row_number - 1 > MAX_CSV_ROWS:
                raise ValueError(f"CSV exceeds the {MAX_CSV_ROWS} row limit.")
            if None in row:
                source_rows.append((row_number, None))
                continue
            normalized = {
                str(key or "").strip().casefold(): (value or "").strip()
                for key, value in row.items()
            }
            source_rows.append((row_number, normalized))
    except (UnicodeDecodeError, csv.Error, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc) or "The CSV file could not be parsed.",
        ) from exc

    eligible_candidates: list[ParticipantImportPreviewRow] = []
    not_joined_count = 0
    not_approved_count = 0
    invalid_count = 0
    issues: list[str] = []

    for row_number, row in source_rows:
        if row is None:
            invalid_count += 1
            issues.append(f"Row {row_number}: unexpected extra CSV column.")
            continue

        full_name = row.get("name", "").strip()
        email = row.get("email", "").strip()
        joined = row.get("has_joined_event", "").strip().casefold()
        approval = row.get("approval_status", "").strip().casefold()
        course = row.get("choose one of the available courses", "").strip()

        if approval != "approved":
            not_approved_count += 1
            continue
        if joined != "yes":
            not_joined_count += 1
            continue

        if not full_name or len(full_name) > 200:
            invalid_count += 1
            issues.append(f"Row {row_number}: missing or invalid participant name.")
            continue
        if not email or len(email) > 320:
            invalid_count += 1
            issues.append(f"Row {row_number}: missing or invalid email address.")
            continue
        try:
            normalized_email = validate_email(
                email,
                check_deliverability=False,
            ).normalized.casefold()
        except EmailNotValidError:
            invalid_count += 1
            issues.append(f"Row {row_number}: invalid email address.")
            continue

        eligible_candidates.append(
            ParticipantImportPreviewRow(
                source_row=row_number,
                full_name=full_name,
                email=normalized_email,
                course_selected=course or None,
            )
        )

    email_counts = Counter(row.email for row in eligible_candidates)
    duplicate_emails = {
        email for email, count in email_counts.items() if count > 1
    }
    duplicate_count = sum(
        1 for row in eligible_candidates if row.email in duplicate_emails
    )
    if duplicate_emails:
        for row in eligible_candidates:
            if row.email in duplicate_emails:
                issues.append(
                    f"Row {row.source_row}: duplicate email in eligible records."
                )

    participants = [
        row for row in eligible_candidates if row.email not in duplicate_emails
    ]

    return ParticipantImportPreview(
        source_rows=len(source_rows),
        eligible_count=len(participants),
        not_joined_count=not_joined_count,
        not_approved_count=not_approved_count,
        invalid_count=invalid_count,
        duplicate_count=duplicate_count,
        participants=participants,
        issues=issues,
    )
