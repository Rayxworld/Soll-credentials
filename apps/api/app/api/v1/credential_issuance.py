import io
import json
import re
import zipfile
from datetime import date, datetime, time, timezone
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Path, Query, status
from fastapi.responses import Response, StreamingResponse
from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.v1.dependencies import AuthContext, get_current_auth, require_csrf
from app.db.dependencies import get_db
from app.models import (CertificateTemplate, CertificateTemplateVersion, Credential,
                        Organization, Program, Recipient)
from app.services.authorization import require_permission
from app.services.certificate_issuance import (create_credential_material,
    render_certificate_pdf, verify_credential_material)

router = APIRouter(tags=["Credentials"])

T3_PROGRAMME_TITLE = "Training-the-trainer (T3)"
T3_DISPLAY_ISSUE_DATE = date(2026, 5, 4)


def _render_existing_credential_pdf(credential: Credential, recipient: Recipient,
                                    program: Program | None) -> bytes:
    """Render a download from its existing credential payload without changing stored records."""
    try:
        signed_data = json.loads(credential.credential_data.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        signed_data = {}

    is_t3 = program is not None and program.code == "T3"
    return render_certificate_pdf(
        organization_name="SOLL Network" if is_t3 else signed_data.get("issuer", "SOLL Network"),
        recipient_name=signed_data.get("recipient_name", recipient.full_name),
        program_name=T3_PROGRAMME_TITLE if is_t3 else signed_data.get(
            "program", program.name if program else "Programme"
        ),
        course=signed_data.get("course", recipient.course_selected),
        issue_date=T3_DISPLAY_ISSUE_DATE if is_t3 else date.fromisoformat(
            signed_data.get("issue_date", credential.issued_at.date().isoformat())
        ),
        credential_id=credential.credential_id.hex(),
    )



def _template_version(db: Session, organization_id: UUID) -> CertificateTemplateVersion:
    template = db.scalar(select(CertificateTemplate).where(
        CertificateTemplate.organization_id == organization_id,
        CertificateTemplate.name == "SOLL Certificate of Participation"))
    if template is None:
        template = CertificateTemplate(organization_id=organization_id,
                                       name="SOLL Certificate of Participation",
                                       description="Versioned SOLL Network participation certificate.")
        db.add(template)
        db.flush()
    version = db.scalar(select(CertificateTemplateVersion).where(
        CertificateTemplateVersion.template_id == template.id)
        .order_by(CertificateTemplateVersion.version_number.desc()))
    if version is None:
        version = CertificateTemplateVersion(
            template_id=template.id, version_number=1,
            configuration={"title":"Certificate of Participation","issuer":"SOLL Network",
                           "format":"A4-landscape","revision":"1"})
        db.add(version)
        db.flush()
    return version


@router.post(
    "/organizations/{organization_id}/programs/{program_id}/recipients/{recipient_id}/preview-pdf",
    response_class=Response,
)
def preview_recipient_certificate_pdf(
    organization_id: UUID, program_id: UUID, recipient_id: UUID,
    issue_date: date = Query(..., description="Preview issue date, YYYY-MM-DD"),
    auth: AuthContext = Depends(require_csrf), db: Session = Depends(get_db),
) -> Response:
    """Render one recipient's actual PDF without creating a credential or audit record."""
    require_permission(db, organization_id, auth.user.id, "credentials:read")
    organization = db.get(Organization, organization_id)
    program = db.scalar(select(Program).where(
        Program.id == program_id, Program.organization_id == organization_id,
        Program.is_active.is_(True)))
    recipient = db.scalar(select(Recipient).where(
        Recipient.id == recipient_id,
        Recipient.organization_id == organization_id,
        Recipient.program_id == program_id,
        Recipient.is_active.is_(True)))
    if organization is None or not organization.is_active or program is None or recipient is None:
        raise HTTPException(status_code=404, detail="Organisation, programme or recipient not found.")
    # T3 preview uses the approved display values, independent of stale programme metadata
    # or a date left in the browser's preview form. No Credential row is created.
    is_t3 = program.code == "T3"
    pdf = render_certificate_pdf(
        organization_name="SOLL Network" if is_t3 else organization.name,
        recipient_name=recipient.full_name,
        program_name=T3_PROGRAMME_TITLE if is_t3 else program.name,
        course=recipient.course_selected,
        issue_date=T3_DISPLAY_ISSUE_DATE if is_t3 else issue_date,
        credential_id="PREVIEW-NOT-ISSUED",
    )
    return Response(
        content=pdf,
        media_type="application/pdf",
        headers={
            "Content-Disposition": 'inline; filename="SOLL-certificate-preview.pdf"',
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
            "X-Credential-Preview": "true",
        },
    )


@router.post("/organizations/{organization_id}/programs/{program_id}/issue",
             status_code=status.HTTP_201_CREATED)
def issue_program_certificates(
    organization_id: UUID, program_id: UUID,
    issue_date: date = Query(..., description="Certificate issue date, YYYY-MM-DD"),
    auth: AuthContext = Depends(require_csrf), db: Session = Depends(get_db),
) -> dict:
    """Issue one platform-verifiable participation certificate per active programme recipient."""
    require_permission(db, organization_id, auth.user.id, "credentials:issue")
    organization = db.get(Organization, organization_id)
    program = db.scalar(select(Program).where(
        Program.id == program_id, Program.organization_id == organization_id,
        Program.is_active.is_(True)))
    if organization is None or not organization.is_active or program is None:
        raise HTTPException(status_code=404, detail="Organization or programme not found.")
    version = _template_version(db, organization_id)
    recipients = db.scalars(select(Recipient).where(
        Recipient.organization_id == organization_id,
        Recipient.program_id == program_id, Recipient.is_active.is_(True))
        .order_by(Recipient.id).with_for_update()).all()
    issued, skipped, results = 0, 0, []
    try:
        for recipient in recipients:
            existing = db.scalar(select(Credential).where(
                Credential.organization_id == organization_id,
                Credential.recipient_id == recipient.id,
                Credential.program_id == program_id,
                Credential.template_version_id == version.id))
            if existing is not None:
                skipped += 1
                results.append({"recipient_id":str(recipient.id),"status":"already_issued",
                                "credential_id":existing.credential_id.hex()})
                continue
            payload = {"schema":"soll-participation-credential-v1","issuer":organization.name,
                       "recipient_name":recipient.full_name,"program":program.name,
                       "course":recipient.course_selected,"issue_date":issue_date.isoformat()}
            credential_id, commitment, encrypted_blinding = create_credential_material(payload)
            pdf = render_certificate_pdf(organization_name=organization.name,
                recipient_name=recipient.full_name, program_name=program.name,
                course=recipient.course_selected, issue_date=issue_date,
                credential_id=credential_id.hex())
            record = Credential(
                credential_id=credential_id, organization_id=organization_id,
                recipient_id=recipient.id, program_id=program_id,
                template_version_id=version.id, issued_by_user_id=auth.user.id,
                commitment=commitment, credential_data=json.dumps(payload, sort_keys=True,
                    separators=(",",":"), ensure_ascii=False).encode("utf-8"),
                blinding_value_encrypted=encrypted_blinding,
                pdf_storage_key=f"postgres://credentials/{credential_id.hex()}",
                pdf_content=pdf,
                issued_at=datetime.combine(issue_date, time.min, tzinfo=timezone.utc))
            db.add(record)
            db.flush()
            issued += 1
            results.append({"recipient_id":str(recipient.id),"status":"issued",
                            "credential_id":credential_id.hex(),
                            "verification_url":f"/api/v1/public/verify/{credential_id.hex()}"})
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="A certificate was issued concurrently. Refresh and retry; existing certificates are protected from duplicates.") from exc
    except Exception:
        db.rollback()
        raise
    return {"organization_id":str(organization_id),"program_id":str(program_id),
            "issue_date":issue_date.isoformat(),"issued_count":issued,
            "already_issued_count":skipped,"total_recipients":len(recipients),
            "blockchain":"not_used","results":results}




@router.post(
    "/organizations/{organization_id}/programs/{program_id}/issue-new-t3-batch",
    status_code=status.HTTP_201_CREATED,
)
def issue_new_t3_certificate_batch(
    organization_id: UUID,
    program_id: UUID,
    issue_date: date = Query(date(2026, 5, 4), description="Displayed certificate issue date"),
    auth: AuthContext = Depends(require_csrf),
    db: Session = Depends(get_db),
) -> dict:
    """Issue the separately versioned T3 certificate batch without changing prior credentials."""
    require_permission(db, organization_id, auth.user.id, "credentials:issue")
    organization = db.get(Organization, organization_id)
    program = db.scalar(select(Program).where(
        Program.id == program_id,
        Program.organization_id == organization_id,
        Program.is_active.is_(True),
    ))
    if organization is None or not organization.is_active or program is None:
        raise HTTPException(status_code=404, detail="Organization or programme not found.")
    if program.code != "T3":
        raise HTTPException(status_code=409, detail="This reissue endpoint is restricted to the T3 programme.")
    if issue_date != date(2026, 5, 4):
        raise HTTPException(status_code=422, detail="The T3 reissue date is fixed at 2026-05-04.")

    template = db.scalar(select(CertificateTemplate).where(
        CertificateTemplate.organization_id == organization_id,
        CertificateTemplate.name == "SOLL Certificate of Participation",
    ))
    if template is None:
        template = CertificateTemplate(
            organization_id=organization_id,
            name="SOLL Certificate of Participation",
            description="Versioned SOLL Network participation certificate.",
        )
        db.add(template)
        db.flush()

    # Fixed, named version makes this operation safely repeatable. It never
    # increments the template version on a retry.
    version = db.scalar(select(CertificateTemplateVersion).where(
        CertificateTemplateVersion.template_id == template.id,
        CertificateTemplateVersion.version_number == 2,
    ))
    if version is None:
        version = CertificateTemplateVersion(
            template_id=template.id,
            version_number=2,
            configuration={
                "title": "Certificate of Participation",
                "issuer": "SOLL Network",
                "programme": "Training-the-trainer (T3)",
                "display_issue_date": "4th May, 2026",
                "format": "A4-landscape",
                "revision": "t3-certificate-reissue-2026-05-04",
            },
        )
        db.add(version)
        db.flush()
    elif version.configuration.get("revision") != "t3-certificate-reissue-2026-05-04":
        raise HTTPException(status_code=409, detail="Template version 2 is already assigned to another certificate revision.")

    recipients = db.scalars(select(Recipient).where(
        Recipient.organization_id == organization_id,
        Recipient.program_id == program_id,
        Recipient.is_active.is_(True),
    ).order_by(Recipient.id).with_for_update()).all()
    if len(recipients) != 42:
        raise HTTPException(
            status_code=409,
            detail=f"Expected exactly 42 eligible T3 recipients; found {len(recipients)}. No credentials were issued.",
        )

    issued, skipped, results = 0, 0, []
    try:
        for recipient in recipients:
            existing = db.scalar(select(Credential).where(
                Credential.organization_id == organization_id,
                Credential.recipient_id == recipient.id,
                Credential.program_id == program_id,
                Credential.template_version_id == version.id,
            ))
            if existing is not None:
                skipped += 1
                results.append({
                    "recipient_id": str(recipient.id),
                    "status": "already_issued",
                    "credential_id": existing.credential_id.hex(),
                })
                continue

            programme_title = "Training-the-trainer (T3)"
            payload = {
                "schema": "soll-participation-credential-v1",
                "issuer": "SOLL Network",
                "recipient_name": recipient.full_name,
                "program": programme_title,
                "course": recipient.course_selected,
                "issue_date": issue_date.isoformat(),
            }
            credential_id, commitment, encrypted_blinding = create_credential_material(payload)
            pdf = render_certificate_pdf(
                organization_name="SOLL Network",
                recipient_name=recipient.full_name,
                program_name=programme_title,
                course=recipient.course_selected,
                issue_date=issue_date,
                credential_id=credential_id.hex(),
            )
            record = Credential(
                credential_id=credential_id,
                organization_id=organization_id,
                recipient_id=recipient.id,
                program_id=program_id,
                template_version_id=version.id,
                issued_by_user_id=auth.user.id,
                commitment=commitment,
                credential_data=json.dumps(
                    payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False
                ).encode("utf-8"),
                blinding_value_encrypted=encrypted_blinding,
                pdf_storage_key=f"postgres://credentials/{credential_id.hex()}",
                pdf_content=pdf,
                # Let the database record the real issuance time. The requested
                # programme date is stored in the signed payload and PDF only.
            )
            db.add(record)
            db.flush()
            issued += 1
            results.append({
                "recipient_id": str(recipient.id),
                "status": "issued",
                "credential_id": credential_id.hex(),
                "verification_url": f"/api/v1/public/verify/{credential_id.hex()}",
                "download_url": f"/api/v1/public/credentials/{credential_id.hex()}/pdf",
            })
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="A certificate was issued concurrently. Refresh and retry; prior certificates are protected.",
        ) from exc
    except Exception:
        db.rollback()
        raise

    return {
        "organization_id": str(organization_id),
        "program_id": str(program_id),
        "programme": "Training-the-trainer (T3)",
        "issuer": "SOLL Network",
        "issue_date": issue_date.isoformat(),
        "template_version": 2,
        "issued_count": issued,
        "already_issued_count": skipped,
        "total_recipients": len(recipients),
        "blockchain": "not_used",
        "results": results,
    }


@router.get("/organizations/{organization_id}/credentials")
def list_issued_credentials(
    organization_id: UUID, limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0), auth: AuthContext = Depends(get_current_auth),
    db: Session = Depends(get_db),
) -> list[dict]:
    require_permission(db, organization_id, auth.user.id, "credentials:read")
    rows = db.execute(select(Credential, Recipient, Program).join(
        Recipient, Recipient.id == Credential.recipient_id).outerjoin(
        Program, Program.id == Credential.program_id).outerjoin(
        CertificateTemplateVersion,
        CertificateTemplateVersion.id == Credential.template_version_id,
    ).where(
        Credential.organization_id == organization_id,
        # Keep the corrected T3 reissue (template v2) as the active certificate
        # set. Older T3 issuance rows remain in the database for audit/verification,
        # but are excluded from the operational list and batch export.
        or_(Program.code != "T3", CertificateTemplateVersion.version_number == 2),
    ).order_by(Credential.issued_at.desc()).limit(limit).offset(offset)).all()
    return [{"credential_id":c.credential_id.hex(),"recipient_name":r.full_name,
             "program":json.loads(c.credential_data.decode("utf-8")).get("program", p.name if p else None),
             "certificate_issue_date":json.loads(c.credential_data.decode("utf-8")).get("issue_date"),
             "issued_at":c.issued_at.isoformat(),
             "revoked":c.revoked_at is not None,
             "download_url":f"/api/v1/public/credentials/{c.credential_id.hex()}/pdf",
             "verification_url":f"/api/v1/public/verify/{c.credential_id.hex()}"}
            for c,r,p in rows]


@router.get("/organizations/{organization_id}/credentials/batch-download")
def download_organization_certificates_zip(
    organization_id: UUID,
    auth: AuthContext = Depends(get_current_auth),
    db: Session = Depends(get_db),
) -> StreamingResponse:
    """Download all active, issued PDFs for an organisation as one ZIP archive."""
    require_permission(db, organization_id, auth.user.id, "credentials:read")
    rows = db.execute(
        select(Credential, Recipient, Program)
        .join(Recipient, Recipient.id == Credential.recipient_id)
        .outerjoin(Program, Program.id == Credential.program_id)
        .outerjoin(
            CertificateTemplateVersion,
            CertificateTemplateVersion.id == Credential.template_version_id,
        )
        .where(
            Credential.organization_id == organization_id,
            Credential.revoked_at.is_(None),
            # Export only the corrected T3 reissue batch (template v2). Keep
            # previous T3 rows stored for audit, but out of the active ZIP.
            or_(Program.code != "T3", CertificateTemplateVersion.version_number == 2),
        )
        .order_by(Credential.issued_at.asc(), Recipient.full_name.asc())
    ).all()
    available = [(credential, recipient, program) for credential, recipient, program in rows
                 if credential.pdf_content]
    if not available:
        raise HTTPException(status_code=404, detail="There are no active issued certificate PDFs to download.")

    archive = io.BytesIO()
    used_names: set[str] = set()
    with zipfile.ZipFile(archive, mode="w", compression=zipfile.ZIP_DEFLATED) as bundle:
        for credential, recipient, program in available:
            safe_name = re.sub(r"[^A-Za-z0-9._-]+", "-", recipient.full_name).strip("-._") or "recipient"
            signed_data = json.loads(credential.credential_data.decode("utf-8"))
            program_label = signed_data.get("program", program.name if program else "programme")
            safe_program = re.sub(r"[^A-Za-z0-9._-]+", "-", program_label).strip("-._") or "programme"
            filename = f"{safe_name}-{safe_program}-{credential.credential_id.hex()[:10]}.pdf"
            base, suffix, counter = filename.rpartition(".")
            candidate = filename
            index = 2
            while candidate.casefold() in used_names:
                candidate = f"{base}-{index}.{suffix}"
                index += 1
            used_names.add(candidate.casefold())
            # Re-render T3 PDFs at download time so older stored PDF bytes cannot
            # keep showing the previous programme/date. Credential records and
            # their signed payloads remain untouched.
            pdf_bytes = _render_existing_credential_pdf(credential, recipient, program)
            bundle.writestr(candidate, pdf_bytes)

    archive.seek(0)
    return StreamingResponse(
        archive,
        media_type="application/zip",
        headers={
            "Content-Disposition": 'attachment; filename="SOLL-issued-certificates.zip"',
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
            "X-Certificate-Count": str(len(available)),
        },
    )


@router.get("/public/verify/{credential_id}")
def verify_platform_credential(
    credential_id: str = Path(pattern=r"^[0-9a-fA-F]{64}$"),
    db: Session = Depends(get_db),
) -> dict:
    record = db.scalar(select(Credential).where(Credential.credential_id == bytes.fromhex(credential_id)))
    if record is None:
        raise HTTPException(status_code=404, detail="Credential not found.")
    try:
        data = json.loads(record.credential_data.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise HTTPException(status_code=500, detail="Credential record is invalid.") from exc
    integrity_valid = verify_credential_material(data, record.commitment, record.blinding_value_encrypted)
    is_active = record.revoked_at is None
    return {"valid":bool(integrity_valid and is_active),
            "status":"active" if is_active and integrity_valid else ("revoked" if not is_active else "invalid"),
            "credential_id":credential_id.lower(),"issuer":data.get("issuer"),
            "recipient_name":data.get("recipient_name"),"programme":data.get("program"),
            "course":data.get("course"),"issue_date":data.get("issue_date"),
            "verification_method":"SOLL Credential platform database + cryptographic commitment",
            "blockchain":"not_used"}


@router.get("/public/credentials/{credential_id}/pdf")
def download_platform_certificate(
    credential_id: str = Path(pattern=r"^[0-9a-fA-F]{64}$"),
    db: Session = Depends(get_db),
) -> Response:
    row = db.execute(
        select(Credential, Recipient, Program)
        .join(Recipient, Recipient.id == Credential.recipient_id)
        .outerjoin(Program, Program.id == Credential.program_id)
        .where(Credential.credential_id == bytes.fromhex(credential_id))
    ).first()
    if row is None:
        raise HTTPException(status_code=404, detail="Active certificate not found.")
    record, recipient, program = row
    if record.revoked_at is not None:
        raise HTTPException(status_code=404, detail="Active certificate not found.")
    pdf_bytes = _render_existing_credential_pdf(record, recipient, program)
    return Response(content=pdf_bytes, media_type="application/pdf",
                    headers={"Content-Disposition":f'attachment; filename="SOLL-{credential_id[:12]}.pdf"',
                             "Cache-Control":"no-store","X-Content-Type-Options":"nosniff"})
