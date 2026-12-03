"""add auditable recipient import batches and T3 course metadata

Revision ID: 4e91c6a2d7b0
Revises: b3a7d91c4e62
Create Date: 2026-12-03
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "4e91c6a2d7b0"
down_revision: Union[str, Sequence[str], None] = "b3a7d91c4e62"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "recipient_import_batches",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("program_id", sa.Uuid(), nullable=False),
        sa.Column("imported_by_user_id", sa.Uuid(), nullable=False),
        sa.Column("source_sha256", sa.String(length=64), nullable=False),
        sa.Column("source_row_count", sa.Integer(), nullable=False),
        sa.Column("eligible_count", sa.Integer(), nullable=False),
        sa.Column("created_count", sa.Integer(), nullable=False),
        sa.Column("already_present_count", sa.Integer(), nullable=False),
        sa.Column("invalid_count", sa.Integer(), nullable=False),
        sa.Column("duplicate_count", sa.Integer(), nullable=False),
        sa.Column("not_joined_count", sa.Integer(), nullable=False),
        sa.Column("not_approved_count", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["program_id"], ["programs.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["imported_by_user_id"], ["users.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("organization_id", "source_sha256", name="uq_recipient_import_batches_org_source_hash"),
    )
    op.add_column("recipients", sa.Column("course_selected", sa.String(length=200), nullable=True))
    op.add_column("recipients", sa.Column("program_id", sa.Uuid(), nullable=True))
    op.add_column("recipients", sa.Column("import_batch_id", sa.Uuid(), nullable=True))
    op.add_column("recipients", sa.Column("source_row", sa.Integer(), nullable=True))
    op.create_foreign_key(
        "fk_recipients_program_id_programs",
        "recipients", "programs", ["program_id"], ["id"], ondelete="RESTRICT",
    )
    op.create_foreign_key(
        "fk_recipients_import_batch_id_recipient_import_batches",
        "recipients", "recipient_import_batches", ["import_batch_id"], ["id"], ondelete="RESTRICT",
    )
    # Fail with an actionable message instead of allowing a production migration
    # to fail opaquely if historical recipient rows already share an email.
    op.execute(sa.text("""
        DO $
        BEGIN
            IF EXISTS (
                SELECT 1
                FROM recipients
                WHERE email IS NOT NULL
                GROUP BY organization_id, lower(email)
                HAVING COUNT(*) > 1
            ) THEN
                RAISE EXCEPTION
                    'Cannot add organisation-scoped unique recipient email index: existing duplicate emails must be reviewed and resolved first.';
            END IF;
        END
        $;
    """))
    op.create_index(
        "uq_recipients_org_email_lower",
        "recipients",
        ["organization_id", sa.text("lower(email)")],
        unique=True,
        postgresql_where=sa.text("email IS NOT NULL"),
    )


def downgrade() -> None:
    op.drop_index("uq_recipients_org_email_lower", table_name="recipients")
    op.drop_constraint(
        "fk_recipients_import_batch_id_recipient_import_batches",
        "recipients", type_="foreignkey",
    )
    op.drop_constraint(
        "fk_recipients_program_id_programs", "recipients", type_="foreignkey",
    )
    op.drop_column("recipients", "source_row")
    op.drop_column("recipients", "import_batch_id")
    op.drop_column("recipients", "program_id")
    op.drop_column("recipients", "course_selected")
    op.drop_table("recipient_import_batches")
