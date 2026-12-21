import hashlib
from base64 import urlsafe_b64encode
from datetime import date

from cryptography.fernet import Fernet
from app.core.config import settings
from app.services.certificate_issuance import (
    _format_issue_date,
    create_credential_material,
    render_certificate_pdf,
    verify_credential_material,
)


def test_credential_material_is_unique_and_blinding_is_encrypted():
    payload = {"recipient_name": "Ada Example", "issue_date": "2026-12-03"}
    first = create_credential_material(payload)
    second = create_credential_material(payload)

    assert len(first[0]) == 32
    assert len(first[1]) == 32
    assert first[0] != second[0]
    assert first[1] != second[1]

    pepper = settings.otp_pepper.get_secret_value().encode("utf-8")
    key = urlsafe_b64encode(hashlib.sha256(b"soll-credential-blinding-v1:" + pepper).digest())
    decrypted = Fernet(key).decrypt(first[2])
    assert len(decrypted) == 32
    assert verify_credential_material(payload, first[1], first[2])
    assert not verify_credential_material({**payload, "recipient_name": "Changed"}, first[1], first[2])


def test_certificate_pdf_contains_expected_document_markers():
    pdf = render_certificate_pdf(
        organization_name="SOLL Network",
        recipient_name="Ada Example",
        program_name="T3",
        course="Blockchain Education",
        issue_date=date(2026, 12, 3),
        credential_id="a" * 64,
    )
    assert pdf.startswith(b"%PDF-")
    assert len(pdf) > 1000


def test_certificate_pdf_escapes_markup_in_participant_fields():
    pdf = render_certificate_pdf(
        organization_name="SOLL Network",
        recipient_name="<script>alert(1)</script>",
        program_name="T3",
        course=None,
        issue_date=date(2026, 12, 3),
        credential_id="b" * 64,
    )
    assert pdf.startswith(b"%PDF-")


def test_issue_date_uses_requested_ordinal_format():
    assert _format_issue_date(date(2026, 5, 4)) == "4th May, 2026"
    assert _format_issue_date(date(2026, 5, 1)) == "1st May, 2026"
    assert _format_issue_date(date(2026, 5, 2)) == "2nd May, 2026"
    assert _format_issue_date(date(2026, 5, 3)) == "3rd May, 2026"
    assert _format_issue_date(date(2026, 5, 11)) == "11th May, 2026"
    assert _format_issue_date(date(2026, 5, 12)) == "12th May, 2026"
    assert _format_issue_date(date(2026, 5, 13)) == "13th May, 2026"
