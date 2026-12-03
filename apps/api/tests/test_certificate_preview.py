from datetime import datetime, timezone
import uuid

import pytest
from fastapi.testclient import TestClient

from app.db.dependencies import get_db
from app.main import app
from app.models import Credential, Organization, OrganizationMembership, Program, Recipient, User
from app.services.auth_session import create_auth_session


@pytest.fixture
def client(db_session):
    def override_get_db():
        yield db_session

    previous_overrides = app.dependency_overrides.copy()
    app.dependency_overrides[get_db] = override_get_db
    try:
        with TestClient(app, client=("198.51.100.31", 50001)) as test_client:
            yield test_client
    finally:
        app.dependency_overrides.clear()
        app.dependency_overrides.update(previous_overrides)


def setup_preview_data(db_session, client, *, full_name="Ada Participant", active=True):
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

    organization = Organization(name="SOLL Network", slug=uuid.uuid4().hex)
    db_session.add(organization)
    db_session.flush()
    db_session.add(OrganizationMembership(
        organization_id=organization.id,
        user_id=user.id,
        role="owner",
        is_active=active,
    ))
    program = Program(
        organization_id=organization.id,
        name="T3 Program",
        code="T3",
        is_active=True,
    )
    db_session.add(program)
    db_session.flush()
    recipient = Recipient(
        organization_id=organization.id,
        full_name=full_name,
        email=f"{uuid.uuid4().hex}@example.com",
        course_selected="Blockchain Education",
        program_id=program.id,
        is_active=True,
    )
    db_session.add(recipient)
    db_session.commit()
    return organization, recipient, user


def preview(client, organization, recipient, payload=None):
    return client.post(
        f"/api/v1/organizations/{organization.id}/recipients/{recipient.id}/certificate-preview",
        json=payload or {},
        headers={"X-CSRF-Token": client.cookies.get("soll_csrf")},
    )


def test_preview_is_authenticated_read_only_and_explicitly_unissued(client, db_session):
    organization, recipient, _user = setup_preview_data(db_session, client)
    response = preview(client, organization, recipient)

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")
    assert response.headers["cache-control"] == "no-store, max-age=0"
    assert "PREVIEW ONLY" in response.text
    assert "NOT AN ISSUED CERTIFICATE" in response.text
    assert "participation in the <strong>T3 Program</strong>" in response.text
    assert "Selected track: <strong>Blockchain Education</strong>" in response.text
    assert db_session.query(Credential).count() == 0


def test_preview_escapes_recipient_and_template_text(client, db_session):
    organization, recipient, _user = setup_preview_data(
        db_session, client, full_name='<script>alert("x")</script>',
    )
    response = preview(client, organization, recipient, {
        "certificate_title": '<img src=x onerror="alert(1)">',
        "signatory_label": "Authorised Representative",
        "accent_color": "#222222",
    })

    assert response.status_code == 200
    assert "<script>" not in response.text
    assert "<img src=x" not in response.text
    assert "&lt;script&gt;" in response.text
    assert "&lt;img" in response.text


def test_preview_rejects_invalid_accent_colour(client, db_session):
    organization, recipient, _user = setup_preview_data(db_session, client)
    response = preview(
        client, organization, recipient,
        {"accent_color": "red; background:url(javascript:alert(1))"},
    )
    assert response.status_code == 422


def test_preview_requires_authentication(client, db_session):
    organization, recipient, _user = setup_preview_data(db_session, client)
    client.cookies.clear()
    response = client.post(
        f"/api/v1/organizations/{organization.id}/recipients/{recipient.id}/certificate-preview",
        json={},
    )
    assert response.status_code == 401


def test_preview_is_scoped_to_organisation(client, db_session):
    _organization, recipient, user = setup_preview_data(db_session, client)
    other_organization = Organization(name="Other Organisation", slug=uuid.uuid4().hex)
    db_session.add(other_organization)
    db_session.flush()
    db_session.add(OrganizationMembership(
        organization_id=other_organization.id,
        user_id=user.id,
        role="admin",
        is_active=True,
    ))
    db_session.commit()

    response = preview(client, other_organization, recipient)
    assert response.status_code == 404


def test_preview_requires_active_organisation_membership(client, db_session):
    organization, recipient, _user = setup_preview_data(db_session, client, active=False)
    response = preview(client, organization, recipient)
    assert response.status_code == 403



def test_preview_rejects_inactive_recipient(client, db_session):
    organization, recipient, _user = setup_preview_data(db_session, client)
    recipient.is_active = False
    db_session.commit()

    response = preview(client, organization, recipient)
    assert response.status_code == 409


def test_preview_rejects_recipient_without_programme(client, db_session):
    organization, recipient, _user = setup_preview_data(db_session, client)
    recipient.program_id = None
    db_session.commit()

    response = preview(client, organization, recipient)
    assert response.status_code == 409


def test_preview_rejects_programme_from_another_organisation(client, db_session):
    organization, recipient, _user = setup_preview_data(db_session, client)
    other_organization = Organization(name="Other Organisation", slug=uuid.uuid4().hex)
    db_session.add(other_organization)
    db_session.flush()
    other_program = Program(
        organization_id=other_organization.id,
        name="Foreign Programme",
        code="FOREIGN",
        is_active=True,
    )
    db_session.add(other_program)
    db_session.flush()
    recipient.program_id = other_program.id
    db_session.commit()

    response = preview(client, organization, recipient)
    assert response.status_code == 409


def test_preview_requires_valid_csrf_token(client, db_session):
    organization, recipient, _user = setup_preview_data(db_session, client)
    response = client.post(
        f"/api/v1/organizations/{organization.id}/recipients/{recipient.id}/certificate-preview",
        json={},
        headers={"X-CSRF-Token": "invalid-token"},
    )
    assert response.status_code == 403
