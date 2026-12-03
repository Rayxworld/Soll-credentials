import csv
import hashlib
import io
from collections import Counter
from uuid import UUID

from email_validator import EmailNotValidError, validate_email
from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.v1.dependencies import AuthContext, get_current_auth, require_csrf
from app.db.dependencies import get_db
from app.models import Organization, OrganizationMembership, Program, Recipient, RecipientImportBatch
from app.schemas.participant_import import ParticipantImportPreview, ParticipantImportPreviewRow, ParticipantImportResult, RecipientListItem
from app.services.authorization import require_permission

router = APIRouter(prefix="/organizations", tags=["Participant imports"])
MAX_CSV_BYTES = 1_000_000
MAX_CSV_ROWS = 5_000
REQUIRED_COLUMNS = {"name", "email", "has_joined_event", "approval_status", "choose one of the available courses"}


def _result_from_batch(batch: RecipientImportBatch, *, replay: bool) -> ParticipantImportResult:
    return ParticipantImportResult(
        batch_id=batch.id, program_id=batch.program_id, source_sha256=batch.source_sha256,
        source_rows=batch.source_row_count, eligible_count=batch.eligible_count,
        created_count=batch.created_count, already_present_count=batch.already_present_count,
        not_joined_count=batch.not_joined_count, not_approved_count=batch.not_approved_count,
        invalid_count=batch.invalid_count, duplicate_count=batch.duplicate_count,
        idempotent_replay=replay,
    )


def _parse_participant_csv(raw: bytes) -> list[tuple[int, dict[str, str] | None]]:
    try:
        reader = csv.DictReader(io.StringIO(raw.decode("utf-8-sig"), newline=""))
        if not reader.fieldnames:
            raise ValueError("The CSV file is empty or has no header row.")
        headers = {str(h or "").strip().casefold() for h in reader.fieldnames}
        missing = sorted(REQUIRED_COLUMNS - headers)
        if missing:
            raise ValueError("Missing required CSV columns: " + ", ".join(missing))
        rows = []
        for row_number, row in enumerate(reader, start=2):
            if row_number - 1 > MAX_CSV_ROWS:
                raise ValueError(f"CSV exceeds the {MAX_CSV_ROWS} row limit.")
            if None in row:
                rows.append((row_number, None))
            else:
                rows.append((row_number, {str(k or "").strip().casefold(): (v or "").strip() for k, v in row.items()}))
        return rows
    except (UnicodeDecodeError, csv.Error, ValueError) as exc:
        raise HTTPException(status_code=422, detail=str(exc) or "The CSV file could not be parsed.") from exc


def _build_preview(source_rows: list[tuple[int, dict[str, str] | None]]) -> ParticipantImportPreview:
    candidates = []
    not_joined = not_approved = invalid = 0
    issues = []
    for row_number, row in source_rows:
        if row is None:
            invalid += 1
            issues.append(f"Row {row_number}: unexpected extra CSV column.")
            continue
        name = row.get("name", "").strip()
        email = row.get("email", "").strip()
        joined = row.get("has_joined_event", "").casefold()
        approval = row.get("approval_status", "").casefold()
        course = row.get("choose one of the available courses", "").strip()
        if approval != "approved":
            not_approved += 1
            continue
        if joined != "yes":
            not_joined += 1
            continue
        if not name or len(name) > 200:
            invalid += 1
            issues.append(f"Row {row_number}: missing or invalid participant name.")
            continue
        if len(course) > 200:
            invalid += 1
            issues.append(f"Row {row_number}: course selection exceeds 200 characters.")
            continue
        if not email or len(email) > 320:
            invalid += 1
            issues.append(f"Row {row_number}: missing or invalid email address.")
            continue
        try:
            normalized = validate_email(email, check_deliverability=False).normalized.casefold()
        except EmailNotValidError:
            invalid += 1
            issues.append(f"Row {row_number}: invalid email address.")
            continue
        candidates.append(ParticipantImportPreviewRow(source_row=row_number, full_name=name, email=normalized, course_selected=course or None))
    counts = Counter(row.email for row in candidates)
    duplicate_emails = {email for email, count in counts.items() if count > 1}
    duplicate_count = sum(1 for row in candidates if row.email in duplicate_emails)
    for row in candidates:
        if row.email in duplicate_emails:
            issues.append(f"Row {row.source_row}: duplicate email in eligible records.")
    participants = [row for row in candidates if row.email not in duplicate_emails]
    return ParticipantImportPreview(
        source_rows=len(source_rows), eligible_count=len(participants),
        not_joined_count=not_joined, not_approved_count=not_approved,
        invalid_count=invalid, duplicate_count=duplicate_count,
        participants=participants, issues=issues,
    )


def _authorized_organization(organization_id: UUID, auth: AuthContext, db: Session, *, permission: str) -> Organization:
    organization = db.scalar(
        select(Organization).join(OrganizationMembership, OrganizationMembership.organization_id == Organization.id)
        .where(Organization.id == organization_id, OrganizationMembership.user_id == auth.user.id, OrganizationMembership.is_active.is_(True))
    )
    if organization is None:
        raise HTTPException(status_code=404, detail="Organization not found.")
    if not organization.is_active:
        raise HTTPException(status_code=409, detail="Organization is inactive.")
    require_permission(db, organization_id, auth.user.id, permission)
    return organization


async def _read_csv(file: UploadFile) -> bytes:
    if not file.filename or not file.filename.lower().endswith(".csv"):
        raise HTTPException(status_code=415, detail="Upload a CSV file.")
    raw = await file.read(MAX_CSV_BYTES + 1)
    await file.close()
    if len(raw) > MAX_CSV_BYTES:
        raise HTTPException(status_code=413, detail="CSV file exceeds the 1 MB limit.")
    return raw


@router.post("/{organization_id}/participants/import-preview", response_model=ParticipantImportPreview)
async def preview_participant_import(
    organization_id: UUID, file: UploadFile = File(...),
    auth: AuthContext = Depends(require_csrf), db: Session = Depends(get_db),
) -> ParticipantImportPreview:
    """Validate a participant CSV without writing recipients or credentials."""
    _authorized_organization(organization_id, auth, db, permission="recipients:read")
    raw = await _read_csv(file)
    return _build_preview(_parse_participant_csv(raw))


@router.post("/{organization_id}/participants/import", response_model=ParticipantImportResult, status_code=status.HTTP_201_CREATED)
async def import_participants(
    organization_id: UUID, file: UploadFile = File(...),
    auth: AuthContext = Depends(require_csrf), db: Session = Depends(get_db),
) -> ParticipantImportResult:
    """Persist eligible T3 recipients once, with an auditable import batch."""
    organization = _authorized_organization(organization_id, auth, db, permission="recipients:manage")
    raw = await _read_csv(file)
    source_hash = hashlib.sha256(raw).hexdigest()
    existing_batch = db.scalar(select(RecipientImportBatch).where(
        RecipientImportBatch.organization_id == organization.id,
        RecipientImportBatch.source_sha256 == source_hash,
    ))
    if existing_batch is not None:
        return _result_from_batch(existing_batch, replay=True)

    source_rows = _parse_participant_csv(raw)
    preview = _build_preview(source_rows)
    program = db.scalar(select(Program).where(Program.organization_id == organization.id, Program.code == "T3"))
    if program is None:
        program = Program(organization_id=organization.id, name="T3", code="T3", description="SOLL Network T3 programme participants.")
        db.add(program)
        db.flush()

    emails = [row.email for row in preview.participants]
    existing_emails = set()
    if emails:
        existing_emails = set(db.scalars(select(func.lower(Recipient.email)).where(
            Recipient.organization_id == organization.id,
            Recipient.email.is_not(None),
            func.lower(Recipient.email).in_(emails),
        )).all())
    to_create = [row for row in preview.participants if row.email not in existing_emails]
    batch = RecipientImportBatch(
        organization_id=organization.id, program_id=program.id, imported_by_user_id=auth.user.id,
        source_sha256=source_hash, source_row_count=len(source_rows),
        eligible_count=preview.eligible_count, created_count=len(to_create),
        already_present_count=len(preview.participants) - len(to_create),
        invalid_count=preview.invalid_count, duplicate_count=preview.duplicate_count,
        not_joined_count=preview.not_joined_count, not_approved_count=preview.not_approved_count,
    )
    try:
        db.add(batch)
        db.flush()
        for row in to_create:
            db.add(Recipient(
                organization_id=organization.id, full_name=row.full_name, email=row.email,
                course_selected=row.course_selected, program_id=program.id,
                import_batch_id=batch.id, source_row=row.source_row, is_active=True,
            ))
        db.commit()
        db.refresh(batch)
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="A conflicting import was processed concurrently. Run the preview again and retry.") from exc
    except Exception:
        db.rollback()
        raise
    return _result_from_batch(batch, replay=False)


@router.get("/{organization_id}/recipients", response_model=list[RecipientListItem])
def list_recipients(
    organization_id: UUID,
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    auth: AuthContext = Depends(get_current_auth),
    db: Session = Depends(get_db),
) -> list[RecipientListItem]:
    """List recipient records within an organisation for certificate preview selection."""
    _authorized_organization(organization_id, auth, db, permission="recipients:read")
    rows = db.execute(
        select(Recipient, Program)
        .outerjoin(
            Program,
            (Program.id == Recipient.program_id)
            & (Program.organization_id == Recipient.organization_id),
        )
        .where(
            Recipient.organization_id == organization_id,
            Recipient.is_active.is_(True),
        )
        .order_by(Recipient.full_name.asc(), Recipient.id.asc())
        .limit(limit)
        .offset(offset)
    ).all()
    return [
        RecipientListItem(
            id=recipient.id,
            full_name=recipient.full_name,
            email=recipient.email,
            course_selected=recipient.course_selected,
            program_id=program.id if program else None,
            program_name=program.name if program else None,
            created_at=recipient.created_at,
        )
        for recipient, program in rows
    ]
