"""store issued PDF bytes and prevent duplicate programme credentials

Revision ID: 3ac91f2d7e40
Revises: 4e91c6a2d7b0
"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa

revision: str = "3ac91f2d7e40"
down_revision: Union[str, Sequence[str], None] = "4e91c6a2d7b0"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("credentials", sa.Column("pdf_content", sa.LargeBinary(), nullable=True))
    op.create_unique_constraint(
        "uq_credentials_recipient_program_template", "credentials",
        ["recipient_id", "program_id", "template_version_id"],
    )


def downgrade() -> None:
    op.drop_constraint("uq_credentials_recipient_program_template", "credentials", type_="unique")
    op.drop_column("credentials", "pdf_content")
