import hashlib
import hmac
import io
import json
import secrets
import uuid
from base64 import urlsafe_b64encode
from datetime import date
from xml.sax.saxutils import escape

from cryptography.fernet import Fernet, InvalidToken
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import mm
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


def _certificate_border(canvas, document) -> None:
    canvas.saveState()
    page_width, page_height = landscape(A4)
    canvas.setStrokeColor(colors.HexColor("#171717"))
    canvas.setLineWidth(2)
    canvas.rect(8*mm, 8*mm, page_width-16*mm, page_height-16*mm, stroke=1, fill=0)
    canvas.setLineWidth(0.55)
    canvas.rect(11*mm, 11*mm, page_width-22*mm, page_height-22*mm, stroke=1, fill=0)

    # Compact monochrome emblem and wordmark, matching the supplied SOLL template's placement.
    cx, cy = page_width/2, page_height-21*mm
    canvas.setFillColor(colors.HexColor("#111111"))
    canvas.roundRect(cx-24*mm, cy-6*mm, 8*mm, 8*mm, 1.2*mm, stroke=0, fill=1)
    canvas.setFillColor(colors.white)
    canvas.setFont("Helvetica-Bold", 9)
    canvas.drawCentredString(cx-20*mm, cy-3.2*mm, "S")
    canvas.setFillColor(colors.HexColor("#171717"))
    canvas.setFont("Helvetica", 8)
    canvas.drawString(cx-14*mm, cy+0.4*mm, "The Soll")
    canvas.drawString(cx-14*mm, cy-3.5*mm, "Network")
    canvas.restoreState()


def render_certificate_pdf(*, organization_name: str, recipient_name: str, program_name: str,
                           course: str | None, issue_date: date, credential_id: str) -> bytes:
    output = io.BytesIO()
    document = SimpleDocTemplate(output, pagesize=landscape(A4), rightMargin=35*mm,
                                 leftMargin=35*mm, topMargin=39*mm, bottomMargin=31*mm)
    styles = getSampleStyleSheet()
    styles.add(ParagraphStyle(name="Org", parent=styles["Normal"], fontName="Helvetica-Bold",
                              fontSize=10, leading=13, textColor=colors.HexColor("#171717"),
                              alignment=1, spaceAfter=5))
    styles.add(ParagraphStyle(name="MainTitle", parent=styles["Title"], fontName="Times-Bold",
                              fontSize=29, leading=34, textColor=colors.HexColor("#111111"),
                              alignment=1, spaceAfter=1))
    styles.add(ParagraphStyle(name="Subtitle", parent=styles["Normal"], fontName="Helvetica",
                              fontSize=10, leading=13, alignment=1, spaceAfter=22))
    styles.add(ParagraphStyle(name="BodyCenter", parent=styles["BodyText"], fontName="Helvetica",
                              fontSize=10, leading=15, alignment=1, textColor=colors.HexColor("#444444")))
    styles.add(ParagraphStyle(name="Recipient", parent=styles["Heading1"], fontName="Times-Bold",
                              fontSize=25, leading=31, alignment=1, textColor=colors.HexColor("#111111")))
    styles.add(ParagraphStyle(name="Track", parent=styles["Heading2"], fontName="Helvetica-Bold",
                              fontSize=14, leading=18, alignment=1, textColor=colors.HexColor("#171717")))
    safe_org, safe_name, safe_program = map(escape, (organization_name, recipient_name, program_name))
    # The supplied SOLL template identifies the cohort as T3; course selection stays in
    # the platform credential data and is intentionally not printed on this certificate.
    cohort = safe_program if safe_program else "T3"
    story = [
        Spacer(1, 2*mm),
        Paragraph(safe_org.upper(), styles["Org"]),
        Table([[""]], colWidths=[42*mm], rowHeights=[0.5], style=TableStyle([
            ("LINEBELOW", (0,0), (-1,-1), 0.8, colors.HexColor("#171717")),
        ])),
        Spacer(1, 8*mm),
        Paragraph("CERTIFICATE", styles["MainTitle"]),
        Paragraph("OF PARTICIPATION", styles["Subtitle"]),
        Paragraph("This certificate is proudly presented to", styles["BodyCenter"]),
        Spacer(1, 5*mm),
        Paragraph(safe_name, styles["Recipient"]),
        Spacer(1, 3*mm),
        Paragraph(f"in recognition of their participation in", styles["BodyCenter"]),
        Spacer(1, 2*mm),
        Paragraph(cohort, styles["Track"]),
        Spacer(1, 2*mm),
        Paragraph("Presented by SOLL Network", styles["BodyCenter"]),
        Spacer(1, 17*mm),
    ]
    footer = Table([[
        Paragraph("<b>SOLL NETWORK</b><br/>Authorised Signatory", styles["BodyCenter"]),
        Paragraph(f"<b>{issue_date.strftime('%d %B %Y')}</b><br/>Date of Issue", styles["BodyCenter"]),
    ]], colWidths=[75*mm, 75*mm], hAlign="CENTER")
    footer.setStyle(TableStyle([
        ("LINEABOVE", (0,0), (0,0), 0.65, colors.HexColor("#333333")),
        ("LINEABOVE", (1,0), (1,0), 0.65, colors.HexColor("#333333")),
        ("TOPPADDING", (0,0), (-1,-1), 5),
        ("VALIGN", (0,0), (-1,-1), "TOP"),
        ("LEFTPADDING", (0,0), (-1,-1), 10),
        ("RIGHTPADDING", (0,0), (-1,-1), 10),
    ]))
    story.append(footer)
    story.extend([
        Spacer(1, 9*mm),
        Paragraph(f"<font size='7' color='#666666'>Credential ID: {escape(credential_id)}</font>", styles["BodyCenter"]),
        Paragraph("<font size='7' color='#666666'>Verify this certificate through the official SOLL Credential verification page.</font>", styles["BodyCenter"]),
    ])
    document.build(story, onFirstPage=_certificate_border, onLaterPages=_certificate_border)
    return output.getvalue()
