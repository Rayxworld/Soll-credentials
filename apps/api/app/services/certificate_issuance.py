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


def render_certificate_pdf(*, organization_name: str, recipient_name: str, program_name: str,
                           course: str | None, issue_date: date, credential_id: str) -> bytes:
    output = io.BytesIO()
    document = SimpleDocTemplate(output, pagesize=landscape(A4), rightMargin=24*mm,
                                 leftMargin=24*mm, topMargin=20*mm, bottomMargin=20*mm)
    styles = getSampleStyleSheet()
    styles.add(ParagraphStyle(name="Org", parent=styles["Normal"], fontName="Helvetica-Bold",
                              fontSize=15, leading=20, textColor=colors.HexColor("#C65A24"),
                              alignment=1, spaceAfter=20))
    styles.add(ParagraphStyle(name="MainTitle", parent=styles["Title"], fontName="Times-Bold",
                              fontSize=31, leading=38, textColor=colors.HexColor("#202020"),
                              alignment=1, spaceAfter=16))
    styles.add(ParagraphStyle(name="Recipient", parent=styles["Heading1"], fontName="Times-Bold",
                              fontSize=27, leading=34, alignment=1, textColor=colors.HexColor("#202020")))
    styles.add(ParagraphStyle(name="BodyCenter", parent=styles["BodyText"], fontSize=13,
                              leading=20, alignment=1, textColor=colors.HexColor("#454545")))
    safe_org, safe_name, safe_program = map(escape, (organization_name, recipient_name, program_name))
    safe_course = escape(course or "")
    course_line = f" — {safe_course}" if safe_course else ""
    story = [
        Spacer(1, 8*mm), Paragraph(safe_org.upper(), styles["Org"]),
        Paragraph("CERTIFICATE OF PARTICIPATION", styles["MainTitle"]),
        Paragraph("This certificate is proudly presented to", styles["BodyCenter"]),
        Spacer(1, 5*mm), Paragraph(safe_name, styles["Recipient"]),
        Spacer(1, 5*mm),
        Paragraph(f"For participating in <b>{safe_program}</b>{course_line}.", styles["BodyCenter"]),
        Spacer(1, 8*mm),
        Paragraph(f"Issued on {issue_date.strftime('%d %B %Y')}", styles["BodyCenter"]),
        Spacer(1, 13*mm),
    ]
    footer = Table([[Paragraph("<b>SOLL Network</b><br/>Authorised Issuer", styles["BodyCenter"]),
                     Paragraph(f"<font size='8'>Certificate ID<br/>{escape(credential_id)}</font>", styles["BodyCenter"])]],
                   colWidths=[110*mm, 110*mm])
    footer.setStyle(TableStyle([("LINEABOVE", (0,0), (-1,-1), 0.7, colors.HexColor("#C65A24")),
                                ("TOPPADDING", (0,0), (-1,-1), 8), ("VALIGN", (0,0), (-1,-1), "TOP")]))
    story.append(footer)
    document.build(story)
    return output.getvalue()
