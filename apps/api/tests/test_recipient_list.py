from datetime import datetime, timezone
import uuid

import pytest
from fastapi.testclient import TestClient

from app.db.dependencies import get_db
from app.main import app
from app.models import Organization, OrganizationMembership, Program, Recipient, User
from app.services.auth_session import create_auth_session


@pytest.fixture
def client(db_session):
    def override_get_db():
        yield db_session

    previous_overrides = app.dependency_overrides.copy()
    app.dependency_overrides[get_db] = override_get_db
    try:
        with TestClient(app, client=("198.51.100.32", 50002)) as test_client:
            yield test_client
    finally:
        app.dependency_overrides.clear()
        app.dependency_overrides.update(previous_overrides)


def setup_data(db_session, client, *, role="owner", active=True):
    user = User(
        email=f"{uuid.uuid4().hex}@example.com",
        email_verified_at=datetime.now(timezone.utc),
    )
    db_session.add(user)
    db_session.flush()
    session = create_auth_session(db_session, user)
    db_session.commit()
    client.cookies.set("soll_session", session.session_token)

    organization = Organization(name="SOLL Network", slug=uuid.uuid4().hex)
    db_session.add(organization)
    db_session.flush()
    db_session.add(OrganizationMembership(
        organization_id=organization.id,
        user_id=user.id,
        role=role,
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
        full_name="Ada Participant",
        email="ada@example.com",
        course_selected="Blockchain Education",
        program_id=program.id,
        is_active=True,
    )
    db_session.add(recipient)
    db_session.commit()
    return organization, recipient, program


def test_list_recipients_returns_only_active_tenant_records(client, db_session):
    organization, recipient, _program = setup_data(db_session, client)
    other_organization = Organization(name="Other", slug=uuid.uuid4().hex)
    db_session.add(other_organization)
    db_session.flush()
    db_session.add(Recipient(
        organization_id=other_organization.id,
        full_name="Other Person",
        email="other@example.com",
        is_active=True,
    ))
    db_session.add(Recipient(
        organization_id=organization.id,
        full_name="Inactive Person",
        email="inactive@example.com",
        is_active=False,
    ))
    db_session.commit()

    response = client.get(f"/api/v1/organizations/{organization.id}/recipients")

    assert response.status_code == 200
    assert len(response.json()) == 1
    assert response.json()[0]["id"] == str(recipient.id)
    assert response.json()[0]["program_name"] == "T3 Program"


def test_list_recipients_requires_authentication(client, db_session):
    organization, _recipient, _program = setup_data(db_session, client)
    client.cookies.clear()

    response = client.get(f"/api/v1/organizations/{organization.id}/recipients")

    assert response.status_code == 401


def test_list_recipients_requires_active_membership(client, db_session):
    organization, _recipient, _program = setup_data(db_session, client, active=False)

    response = client.get(f"/api/v1/organizations/{organization.id}/recipients")

    assert response.status_code == 404


def test_list_recipients_supports_bounded_pagination(client, db_session):
    organization, _recipient, _program = setup_data(db_session, client)
    for index in range(3):
        db_session.add(Recipient(
            organization_id=organization.id,
            full_name=f"Participant {index}",
            email=f"person{index}@example.com",
            is_active=True,
        ))
    db_session.commit()

    response = client.get(f"/api/v1/organizations/{organization.id}/recipients?limit=2&offset=1")

    assert response.status_code == 200
    assert len(response.json()) == 2


def test_list_recipients_does_not_expose_foreign_programme_name(client, db_session):
    organization, recipient, _program = setup_data(db_session, client)
    foreign_organization = Organization(name="Foreign", slug=uuid.uuid4().hex)
    db_session.add(foreign_organization)
    db_session.flush()
    foreign_program = Program(
        organization_id=foreign_organization.id,
        name="Private Foreign Programme",
        code="FOREIGN",
        is_active=True,
    )
    db_session.add(foreign_program)
    db_session.flush()
    recipient.program_id = foreign_program.id
    db_session.commit()

    response = client.get(f"/api/v1/organizations/{organization.id}/recipients")

    assert response.status_code == 200
    assert response.json()[0]["program_id"] is None
    assert response.json()[0]["program_name"] is None
    assert "Private Foreign Programme" not in response.text
