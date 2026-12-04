"""Schema `app`: users, profiles, ideas, idea_versions, verdicts, dimension_scores, runs, run_steps, approvals, conversations.

Revision ID: 0001
Revises:
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

TABLES = (
    "conversations", "approvals", "run_steps", "runs", "dimension_scores", "verdicts",
    "idea_versions", "ideas", "profiles", "users",
)


def _schema() -> str | None:
    """Postgres keeps everything in schema `app`. SQLite (tests) has no schemas."""
    return "app" if op.get_context().dialect.name == "postgresql" else None


def upgrade() -> None:
    schema = _schema()
    ref = f"{schema}." if schema else ""
    timestamp = sa.DateTime(timezone=True)

    op.create_table(
        "users",
        sa.Column("id", sa.String(40), primary_key=True),
        sa.Column("email", sa.String(254), nullable=False),
        sa.Column("hash", sa.String(255), nullable=False),
        sa.Column("created_at", timestamp, nullable=False),
        sa.UniqueConstraint("email", name="uq_users_email"),
        schema=schema,
    )
    op.create_table(
        "profiles",
        sa.Column("user_id", sa.String(40), sa.ForeignKey(f"{ref}users.id"), primary_key=True),
        sa.Column("skills", sa.JSON(), nullable=False),
        sa.Column("hours_per_week", sa.Float(), nullable=False),
        sa.Column("weeks_available", sa.Float(), nullable=False),
        sa.Column("team_size", sa.Integer(), nullable=False),
        sa.Column("compute", sa.String(20), nullable=False),
        sa.Column("goal", sa.String(20), nullable=False),
        sa.Column("interests", sa.JSON(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        schema=schema,
    )
    op.create_table(
        "ideas",
        sa.Column("id", sa.String(40), primary_key=True),
        sa.Column("user_id", sa.String(40), sa.ForeignKey(f"{ref}users.id"), nullable=False),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("source", sa.String(20), nullable=False),
        sa.Column("created_at", timestamp, nullable=False),
        sa.CheckConstraint("source IN ('own', 'generated')", name="ck_ideas_source"),
        schema=schema,
    )
    op.create_index("ix_ideas_user_id", "ideas", ["user_id"], schema=schema)
    op.create_table(
        "idea_versions",
        sa.Column("idea_id", sa.String(40), sa.ForeignKey(f"{ref}ideas.id"), primary_key=True),
        sa.Column("version", sa.Integer(), primary_key=True, autoincrement=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("change_note", sa.Text(), nullable=False),
        sa.Column("created_at", timestamp, nullable=False),
        schema=schema,
    )
    op.create_table(
        "verdicts",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("idea_id", sa.String(40), sa.ForeignKey(f"{ref}ideas.id"), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("run_id", sa.String(64), nullable=False),
        sa.Column("verdict", sa.String(30), nullable=False),
        sa.Column("stability", sa.String(20), nullable=False),
        sa.Column("score", sa.Float(), nullable=True),
        sa.Column("confidence", sa.Float(), nullable=True),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.Column("created_at", timestamp, nullable=False),
        schema=schema,
    )
    op.create_index("ix_verdicts_idea_version", "verdicts", ["idea_id", "version"], schema=schema)
    op.create_table(
        "dimension_scores",
        sa.Column("verdict_id", sa.Integer(), sa.ForeignKey(f"{ref}verdicts.id"), primary_key=True, autoincrement=False),
        sa.Column("dimension", sa.String(30), primary_key=True),
        sa.Column("score", sa.Float(), nullable=True),
        sa.Column("confidence", sa.Float(), nullable=False),
        sa.Column("evidence_ids", sa.JSON(), nullable=False),
        schema=schema,
    )
    op.create_table(
        "runs",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("user_id", sa.String(40), sa.ForeignKey(f"{ref}users.id"), nullable=False),
        sa.Column("kind", sa.String(20), nullable=False),
        sa.Column("idea_id", sa.String(40), sa.ForeignKey(f"{ref}ideas.id"), nullable=True),
        sa.Column("status", sa.String(30), nullable=False),
        sa.Column("state", sa.String(60), nullable=False),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.Column("created_at", timestamp, nullable=False),
        sa.Column("updated_at", timestamp, nullable=False),
        schema=schema,
    )
    op.create_index("ix_runs_user_id", "runs", ["user_id"], schema=schema)
    op.create_table(
        "run_steps",
        sa.Column("run_id", sa.String(64), sa.ForeignKey(f"{ref}runs.id"), primary_key=True),
        sa.Column("name", sa.String(80), primary_key=True),
        sa.Column("input_hash", sa.String(128), nullable=False),
        sa.Column("output", sa.JSON(), nullable=True),
        schema=schema,
    )
    op.create_table(
        "approvals",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("run_id", sa.String(64), sa.ForeignKey(f"{ref}runs.id"), nullable=False),
        sa.Column("action", sa.String(60), nullable=False),
        sa.Column("decision", sa.String(20), nullable=False),
        sa.Column("estimate_cost_usd", sa.Float(), nullable=False),
        sa.Column("decided_at", timestamp, nullable=False),
        schema=schema,
    )
    op.create_index("ix_approvals_run_id", "approvals", ["run_id"], schema=schema)
    op.create_table(
        "conversations",
        sa.Column("idea_id", sa.String(40), sa.ForeignKey(f"{ref}ideas.id"), primary_key=True),
        sa.Column("turns", sa.JSON(), nullable=False),
        schema=schema,
    )


def downgrade() -> None:
    schema = _schema()
    for table in TABLES:
        op.drop_table(table, schema=schema)
