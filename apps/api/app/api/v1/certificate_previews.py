from datetime import datetime, timezone
from html import escape
from pathlib import Path
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import HTMLResponse
from sqlalchemy.orm import Session

from app.api.v1.dependencies import AuthContext, require_csrf
from app.db.dependencies import get_db
from app.models import Organization, Program, Recipient
from app.schemas.certificate_preview import CertificatePreviewRequest
from app.services.authorization import require_permission

router = APIRouter(prefix="/organizations", tags=["Certificate previews"])

# Inline the official SOLL Network asset so the preview does not request it
# from the frontend origin (the HTML is returned by the API through a proxy).
SOLL_NETWORK_LOGO = (
    Path(__file__).resolve().parents[2] / "assets" / "soll-network-logo.svg"
).read_text(encoding="utf-8")


def _certificate_preview_html(
    *,
    organization_name: str,
    recipient_name: str,
    program_name: str,
    course_selected: str | None,
    certificate_title: str,
    accent_color: str,
    generated_date: str,
) -> str:
    # All user-controlled text is escaped before entering the HTML document.
    organisation = escape(organization_name)
    participant = escape(recipient_name)
    programme = escape(program_name)
    course = escape(course_selected) if course_selected else ""
    title = escape(certificate_title)
    color = escape(accent_color)
    course_markup = (
        f'<p class="course">Selected track: <strong>{course}</strong></p>'
        if course else ""
    )
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="robots" content="noindex,nofollow">
<title>{title} — {participant}</title>
<style>
  * {{ box-sizing: border-box; }}
  body {{ margin: 0; padding: 28px; background: #f2f2f2; color: #171717; font-family: Georgia, 'Times New Roman', serif; }}
  .notice {{ max-width: 1100px; margin: 0 auto 14px; padding: 10px 14px; border: 1px solid #d6d6d6; background: #fff; color: #444; font: 600 12px/1.5 Arial, sans-serif; letter-spacing: .04em; text-align: center; }}
  .certificate {{ position: relative; display: flex; min-height: 690px; max-width: 1100px; margin: 0 auto; padding: 58px 72px; flex-direction: column; align-items: center; justify-content: center; overflow: hidden; border: 8px double {color}; background: #fff; text-align: center; }}
  .brand-logo {{ display: block; width: min(310px, 48%); height: 82px; margin: 0 auto 28px; }}
  .brand-logo svg {{ display: block; width: 100%; height: 100%; }}
  .eyebrow {{ margin: 0 0 12px; color: #555; font: 600 11px/1.5 Arial, sans-serif; letter-spacing: .22em; text-transform: uppercase; }}
  h1 {{ max-width: 780px; margin: 0; color: {color}; font-size: clamp(30px, 5vw, 54px); font-weight: 500; line-height: 1.12; }}
  .intro {{ margin: 34px 0 12px; color: #555; font: 16px/1.6 Arial, sans-serif; }}
  .recipient {{ max-width: 850px; margin: 0; padding: 0 0 12px; border-bottom: 1px solid #999; color: #111; font-size: clamp(28px, 4vw, 42px); font-weight: 600; overflow-wrap: anywhere; }}
  .body-copy {{ max-width: 720px; margin: 25px 0 0; color: #333; font-size: 19px; line-height: 1.65; }}
  .course {{ margin: 12px 0 0; color: #555; font: 13px/1.5 Arial, sans-serif; }}
  .preview-mark {{ position: absolute; right: 20px; bottom: 18px; color: #777; font: 700 10px Arial, sans-serif; letter-spacing: .16em; }}
  @media print {{ @page {{ size: A4 landscape; margin: 0; }} body {{ padding: 0; background: #fff; }} .notice {{ display: none; }} .certificate {{ width: 297mm; height: 210mm; min-height: 0; max-width: none; border-width: 8px; }} }}
</style>
</head>
<body>
<div class="notice">PREVIEW ONLY · NOT AN ISSUED CERTIFICATE · NO BLOCKCHAIN RECORD EXISTS FOR THIS PREVIEW</div>
<main class="certificate">
  <div class="brand-logo">{SOLL_NETWORK_LOGO}</div>
  <p class="eyebrow">Proudly presents</p>
  <h1>{title}</h1>
  <p class="intro">This certificate is prepared for</p>
  <p class="recipient">{participant}</p>
  <p class="body-copy">in recognition of their participation in the <strong>{programme}</strong>.</p>
  {course_markup}
  <span class="preview-mark">DRAFT PREVIEW · {escape(generated_date)}</span>
</main>
</body>
</html>"""


@router.post(
    "/{organization_id}/recipients/{recipient_id}/certificate-preview",
    response_class=HTMLResponse,
    summary="Render a non-issued certificate preview",
)
def preview_recipient_certificate(
    organization_id: UUID,
    recipient_id: UUID,
    payload: CertificatePreviewRequest,
    auth: AuthContext = Depends(require_csrf),
    db: Session = Depends(get_db),
) -> HTMLResponse:
    """Render a read-only preview from an organisation's existing recipient record."""
    require_permission(db, organization_id, auth.user.id, "templates:read")

    recipient = db.get(Recipient, recipient_id)
    if recipient is None or recipient.organization_id != organization_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Recipient not found.")

    if not recipient.is_active:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Inactive recipients cannot be previewed.")

    if recipient.program_id is None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Recipient is not associated with a programme.")

    program = db.get(Program, recipient.program_id)
    if program is None or program.organization_id != organization_id:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Recipient programme is unavailable.")

    organization = db.get(Organization, organization_id)
    if organization is None or not organization.is_active:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Organization not found.")

    html = _certificate_preview_html(
        organization_name=organization.name,
        recipient_name=recipient.full_name,
        program_name=program.name,
        course_selected=recipient.course_selected,
        certificate_title=payload.certificate_title,
        accent_color=payload.accent_color,
        generated_date=datetime.now(timezone.utc).date().isoformat(),
    )
    return HTMLResponse(
        content=html,
        headers={
            "Cache-Control": "no-store, max-age=0",
            "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; img-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'self'",
            "Referrer-Policy": "no-referrer",
        },
    )
