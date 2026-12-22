import hashlib
import hmac
import io
import json
import secrets
import uuid
from base64 import urlsafe_b64encode
from datetime import date
from pathlib import Path
from xml.sax.saxutils import escape

from cryptography.fernet import Fernet, InvalidToken
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import mm
from reportlab.graphics import renderPDF
from svglib.svglib import svg2rlg
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from app.core.config import settings


def _fernet() -> Fernet:
    pepper = settings.otp_pepper.get_secret_value().encode("utf-8")
    key = urlsafe_b64encode(hashlib.sha256(b"soll-credential-blinding-v1:" + pepper).digest())
    return Fernet(key)


def create_credential_material(data: dict) -> tuple[bytes, bytes, bytes]:
    canonical = json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    blinding = secrets.token_bytes(32)
    commitment = hashlib.sha256(b"soll-credential-v1:" + canonical + blinding).digest()
    encrypted_blinding = _fernet().encrypt(blinding)
    credential_id = hashlib.sha256(b"soll-credential-id-v1:" + uuid.uuid4().bytes + commitment).digest()
    return credential_id, commitment, encrypted_blinding


def verify_credential_material(data: dict, commitment: bytes, encrypted_blinding: bytes) -> bool:
    try:
        blinding = _fernet().decrypt(encrypted_blinding)
    except (InvalidToken, ValueError, TypeError):
        return False
    if len(blinding) != 32 or len(commitment) != 32:
        return False
    canonical = json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    expected = hashlib.sha256(b"soll-credential-v1:" + canonical + blinding).digest()
    return hmac.compare_digest(expected, commitment)


def _format_issue_date(value: date) -> str:
    day = value.day
    suffix = "th" if 11 <= day % 100 <= 13 else {1: "st", 2: "nd", 3: "rd"}.get(day % 10, "th")
    return f"{day}{suffix} {value.strftime('%B, %Y')}"


def _certificate_border(canvas, document) -> None:
    """Draw a quiet branded background, double frame, top logo and centred footer."""
    canvas.saveState()
    page_width, page_height = landscape(A4)

    # Soft abstract corner forms: deliberately low contrast so the certificate
    # remains clean and readable when printed.
    canvas.setFillColor(colors.HexColor("#F2F6EF"))
    canvas.circle(13*mm, page_height-10*mm, 43*mm, stroke=0, fill=1)
    canvas.circle(page_width-8*mm, 9*mm, 39*mm, stroke=0, fill=1)
    canvas.setStrokeColor(colors.HexColor("#E2EBDD"))
    canvas.setLineWidth(0.8)
    for radius in (27, 33, 39):
        canvas.circle(13*mm, page_height-10*mm, radius*mm, stroke=1, fill=0)
    for radius in (24, 30, 36):
        canvas.circle(page_width-8*mm, 9*mm, radius*mm, stroke=1, fill=0)

    # Double-line frame.
    canvas.setStrokeColor(colors.HexColor("#171717"))
    canvas.setLineWidth(1.8)
    canvas.rect(8*mm, 8*mm, page_width-16*mm, page_height-16*mm, stroke=1, fill=0)
    canvas.setLineWidth(0.5)
    canvas.rect(11*mm, 11*mm, page_width-22*mm, page_height-22*mm, stroke=1, fill=0)

    # Use an explicit canvas transform so the logo's true aspect ratio and
    # vertical placement do not depend on Drawing.scale() metadata.
    logo_path = Path(__file__).resolve().parents[1] / "assets" / "soll-network-logo.svg"
    logo = svg2rlg(str(logo_path))
    if logo and logo.width and logo.height:
        logo_width = 52*mm
        scale = logo_width / logo.width
        logo_height = logo.height * scale
        canvas.saveState()
        canvas.translate((page_width-logo_width)/2, page_height-18*mm-logo_height)
        canvas.scale(scale, scale)
        renderPDF.draw(logo, canvas, 0, 0)
        canvas.restoreState()

    canvas.setFillColor(colors.HexColor("#53645A"))
    canvas.setFont("Helvetica", 8)
    canvas.drawCentredString(page_width/2, 19*mm, f"DATE OF ISSUE  ·  {_format_issue_date(document.issue_date)}")
    if document.credential_id and document.credential_id != "PREVIEW-NOT-ISSUED":
        canvas.setFont("Helvetica", 6)
        canvas.drawCentredString(page_width/2, 15*mm, f"Credential ID  ·  {document.credential_id}")
    canvas.restoreState()

def render_certificate_pdf(*, organization_name: str, recipient_name: str, program_name: str,
                           course: str | None, issue_date: date, credential_id: str) -> bytes:
    """Render the issued PDF using the approved SOLL Network T3 certificate layout."""
    output = io.BytesIO()
    document = SimpleDocTemplate(
        output, pagesize=landscape(A4),
        rightMargin=38*mm, leftMargin=38*mm,
        topMargin=56*mm, bottomMargin=30*mm,
    )
    styles = getSampleStyleSheet()
    styles.add(ParagraphStyle(
        name="ProudlyPresents", parent=styles["Normal"],
        fontName="Helvetica-Bold", fontSize=8, leading=11,
        textColor=colors.HexColor("#555555"), alignment=1,
        spaceAfter=13, tracking=2.0,
    ))
    styles.add(ParagraphStyle(
        name="IssuerLine", parent=styles["Normal"],
        fontName="Helvetica-Bold", fontSize=8, leading=11,
        textColor=colors.HexColor("#53645A"), alignment=1,
        spaceAfter=10, tracking=2.2,
    ))
    styles.add(ParagraphStyle(
        name="CertificateTitle", parent=styles["Title"],
        fontName="Times-Roman", fontSize=30, leading=36,
        textColor=colors.HexColor("#171717"), alignment=1,
        spaceAfter=17,
    ))
    styles.add(ParagraphStyle(
        name="Intro", parent=styles["Normal"],
        fontName="Helvetica", fontSize=11, leading=16,
        textColor=colors.HexColor("#555555"), alignment=1,
        spaceAfter=14,
    ))
    styles.add(ParagraphStyle(
        name="RecipientName", parent=styles["Heading1"],
        fontName="Times-Bold", fontSize=26, leading=32,
        textColor=colors.HexColor("#111111"), alignment=1,
        spaceAfter=8,
    ))
    styles.add(ParagraphStyle(
        name="Recognition", parent=styles["BodyText"],
        fontName="Times-Roman", fontSize=15, leading=21,
        textColor=colors.HexColor("#333333"), alignment=1,
        spaceBefore=16, spaceAfter=9,
    ))
    styles.add(ParagraphStyle(
        name="CourseTrack", parent=styles["Normal"],
        fontName="Helvetica", fontSize=10, leading=15,
        textColor=colors.HexColor("#555555"), alignment=1,
        spaceAfter=0,
    ))
    styles.add(ParagraphStyle(
        name="IssueDate", parent=styles["Normal"],
        fontName="Helvetica", fontSize=8, leading=12,
        textColor=colors.HexColor("#666666"), alignment=2,
    ))

    safe_name = escape(recipient_name)
    safe_program = escape(program_name)
    safe_course = escape(course) if course else ""
    cohort = safe_program or "T3"
    story = [
        Spacer(1, 7*mm),
        Paragraph(f"PRESENTED BY {escape(organization_name).upper()}", styles["IssuerLine"]),
        Paragraph("Certificate of Participation", styles["CertificateTitle"]),
        Paragraph("This certificate is prepared for", styles["Intro"]),
        Paragraph(safe_name, styles["RecipientName"]),
        Table([[""]], colWidths=[115*mm], rowHeights=[0.35], style=TableStyle([
            ("LINEBELOW", (0, 0), (-1, -1), 0.6, colors.HexColor("#999999")),
        ])),
        Paragraph(
            f"in recognition of their participation in the <b>{cohort}</b>.",
            styles["Recognition"],
        ),
    ]
    if safe_course:
        story.append(Paragraph(
            f"Selected track: <b>{safe_course}</b>",
            styles["CourseTrack"],
        ))
    document.issue_date = issue_date
    document.credential_id = credential_id
    document.build(story, onFirstPage=_certificate_border, onLaterPages=_certificate_border)
    return output.getvalue()
