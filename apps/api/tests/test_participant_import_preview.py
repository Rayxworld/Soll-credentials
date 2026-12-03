from datetime import datetime, timezone
import csv
import io
import uuid

import pytest
from fastapi.testclient import TestClient

from app.db.dependencies import get_db
from app.main import app
from app.models import Organization, OrganizationMembership, User
from app.services.auth_session import create_auth_session


@pytest.fixture
def client(db_session):
    def override_get_db():
        yield db_session

    previous_overrides = app.dependency_overrides.copy()
    app.dependency_overrides[get_db] = override_get_db
    try:
        with TestClient(app, client=("198.51.100.30", 50000)) as test_client:
            yield test_client
    finally:
        app.dependency_overrides.clear()
        app.dependency_overrides.update(previous_overrides)


def setup_owner(db_session, client, *, role="owner"):
    user = User(
        email=f"{uuid.uuid4().hex}@example.com",
        email_verified_at=datetime.now(timezone.utc),
    )
    db_session.add(user)
    db_session.flush()

    session = create_auth_session(db_session, user)
    db_session.commit()
    client.cookies.set("soll_session", session.session_token)
    client.cookies.set("soll_csrf", session.csrf_token)

    organization = Organization(
        name="SOLL Network",
        slug=uuid.uuid4().hex,
        custody_mode="external",
    )
    db_session.add(organization)
    db_session.flush()
    db_session.add(
        OrganizationMembership(
            organization_id=organization.id,
            user_id=user.id,
            role=role,
            is_active=True,
        )
    )
    db_session.flush()
    return organization


def csv_bytes(rows):
    output = io.StringIO()
    writer = csv.DictWriter(
        output,
        fieldnames=[
            "name",
            "email",
            "has_joined_event",
            "approval_status",
            "Choose one of the available courses ",
        ],
    )
    writer.writeheader()
    writer.writerows(rows)
    return output.getvalue().encode("utf-8-sig")


def participant(name, email, joined="Yes", approval="Approved", course="Blockchain Education"):
    return {
        "name": name,
        "email": email,
        "has_joined_event": joined,
        "approval_status": approval,
        "Choose one of the available courses ": course,
    }


def test_preview_filters_to_approved_joined_and_does_not_write(client, db_session):
    organization = setup_owner(db_session, client)
    payload = csv_bytes([
        participant("Ada Participant", "ada@example.com"),
        participant("Not Joined", "notjoined@example.com", joined="No"),
        participant("Not Approved", "notapproved@example.com", approval="Pending"),
    ])

    response = client.post(
        f"/api/v1/organizations/{organization.id}/participants/import-preview",
        files={"file": ("t3.csv", payload, "text/csv")},
        headers={"X-CSRF-Token": client.cookies.get("soll_csrf")},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["source_rows"] == 3
    assert body["eligible_count"] == 1
    assert body["not_joined_count"] == 1
    assert body["not_approved_count"] == 1
    assert body["participants"][0]["full_name"] == "Ada Participant"
    assert body["participants"][0]["email"] == "ada@example.com"
    assert db_session.query(OrganizationMembership).count() == 1
    # Preview is read-only: it must not create recipient or credential records.
    from app.models import Recipient, Credential
    assert db_session.query(Recipient).count() == 0
    assert db_session.query(Credential).count() == 0


def test_preview_excludes_all_rows_with_duplicate_eligible_email(client, db_session):
    organization = setup_owner(db_session, client)
    payload = csv_bytes([
        participant("First Person", "same@example.com"),
        participant("Second Person", "SAME@example.com"),
    ])

    response = client.post(
        f"/api/v1/organizations/{organization.id}/participants/import-preview",
        files={"file": ("t3.csv", payload, "text/csv")},
        headers={"X-CSRF-Token": client.cookies.get("soll_csrf")},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["eligible_count"] == 0
    assert body["duplicate_count"] == 2
    assert len(body["participants"]) == 0


def test_preview_rejects_missing_required_columns(client, db_session):
    organization = setup_owner(db_session, client)
    response = client.post(
        f"/api/v1/organizations/{organization.id}/participants/import-preview",
        files={"file": ("bad.csv", b"name,email\nAda,ada@example.com\n", "text/csv")},
        headers={"X-CSRF-Token": client.cookies.get("soll_csrf")},
    )
    assert response.status_code == 422
    assert "Missing required CSV columns" in response.json()["detail"]


def test_preview_requires_authentication(client, db_session):
    organization = Organization(
        name="SOLL Network",
        slug=uuid.uuid4().hex,
        custody_mode="external",
    )
    db_session.add(organization)
    db_session.flush()

    response = client.post(
        f"/api/v1/organizations/{organization.id}/participants/import-preview",
        files={"file": ("t3.csv", csv_bytes([]), "text/csv")},
    )
    assert response.status_code == 401


def test_preview_hides_organizations_without_membership(client, db_session):
    organization = Organization(
        name="Private Organisation",
        slug=uuid.uuid4().hex,
        custody_mode="external",
    )
    db_session.add(organization)
    db_session.flush()

    setup_owner(db_session, client)
    response = client.post(
        f"/api/v1/organizations/{organization.id}/participants/import-preview",
        files={"file": ("t3.csv", csv_bytes([]), "text/csv")},
        headers={"X-CSRF-Token": client.cookies.get("soll_csrf")},
    )
    assert response.status_code == 404


def test_import_persists_eligible_recipient_and_is_idempotent(client, db_session):
    from app.models import Credential, Program, Recipient, RecipientImportBatch

    organization = setup_owner(db_session, client)
    payload = csv_bytes([
        participant("Ada Participant", "ada@example.com", course="Digital Marketing"),
        participant("Not Joined", "absent@example.com", joined="No"),
    ])
    url = f"/api/v1/organizations/{organization.id}/participants/import"
    headers = {"X-CSRF-Token": client.cookies.get("soll_csrf")}

    first = client.post(url, files={"file": ("t3.csv", payload, "text/csv")}, headers=headers)
    assert first.status_code == 201, first.text
    body = first.json()
    assert body["eligible_count"] == 1
    assert body["created_count"] == 1
    assert body["already_present_count"] == 0
    assert body["idempotent_replay"] is False

    recipient = db_session.query(Recipient).filter_by(organization_id=organization.id).one()
    assert recipient.full_name == "Ada Participant"
    assert recipient.email == "ada@example.com"
    assert recipient.course_selected == "Digital Marketing"
    assert recipient.program_id == db_session.query(Program).one().id
    assert recipient.source_row == 2
    assert db_session.query(RecipientImportBatch).count() == 1
    assert db_session.query(Credential).count() == 0

    second = client.post(url, files={"file": ("t3.csv", payload, "text/csv")}, headers=headers)
    assert second.status_code == 201, second.text
    replay = second.json()
    assert replay["batch_id"] == body["batch_id"]
    assert replay["created_count"] == 1
    assert replay["idempotent_replay"] is True
    assert db_session.query(Recipient).filter_by(organization_id=organization.id).count() == 1
    assert db_session.query(RecipientImportBatch).count() == 1


def test_import_skips_email_already_in_organisation(client, db_session):
    from app.models import Recipient

    organization = setup_owner(db_session, client)
    db_session.add(Recipient(
        organization_id=organization.id,
        full_name="Existing Recipient",
        email="ada@example.com",
    ))
    db_session.flush()

    payload = csv_bytes([participant("Ada Participant", "ADA@example.com")])
    response = client.post(
        f"/api/v1/organizations/{organization.id}/participants/import",
        files={"file": ("t3.csv", payload, "text/csv")},
        headers={"X-CSRF-Token": client.cookies.get("soll_csrf")},
    )
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["eligible_count"] == 1
    assert body["created_count"] == 0
    assert body["already_present_count"] == 1
    assert db_session.query(Recipient).filter_by(organization_id=organization.id).count() == 1



def test_issuer_can_preview_but_cannot_import(client, db_session):
    organization = setup_owner(db_session, client, role="issuer")
    payload = csv_bytes([participant("Ada Participant", "ada@example.com")])
    headers = {"X-CSRF-Token": client.cookies.get("soll_csrf")}

    preview_response = client.post(
        f"/api/v1/organizations/{organization.id}/participants/import-preview",
        files={"file": ("t3.csv", payload, "text/csv")},
        headers=headers,
    )
    assert preview_response.status_code == 200

    import_response = client.post(
        f"/api/v1/organizations/{organization.id}/participants/import",
        files={"file": ("t3.csv", payload, "text/csv")},
        headers=headers,
    )
    assert import_response.status_code == 403
    from app.models import Recipient, RecipientImportBatch
    assert db_session.query(Recipient).count() == 0
    assert db_session.query(RecipientImportBatch).count() == 0
