"""Relax legacy research defaults without overwriting custom budgets or credentials."""

from copy import deepcopy
from uuid import uuid4

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "c34d890fa126"
down_revision = "b12ac781ee20"
branch_labels = None
depends_on = None


def upgraded_document(document):
    result = deepcopy(document)
    policy = result.setdefault("policy", {})
    for kind, defaults in {"brief": (8, 180, 20), "topic": (16, 420, 40), "compile": (6, 180, 10)}.items():
        budget = policy.setdefault(kind, {})
        legacy = dict(zip(("max_calls", "max_seconds", "max_cards"), defaults))
        legacy.update(max_tool_chars=24000, no_progress_limit=3)
        for key, old in legacy.items():
            if key not in budget or budget[key] == old:
                budget[key] = 0
    policy.setdefault("task_timeout_seconds", 0)
    if policy.get("draft_attempts", 2) == 2:
        policy["draft_attempts"] = 6
    connections = result.get("connections", {})
    if connections.get("llm_work_tokens") == 48000:
        connections["llm_work_tokens"] = 0
    capacity = connections.get("llm_work_tokens") or connections.get("llm_context_window", 131072)
    if connections.get("llm_output_tokens") == 8192 and capacity > 16384:
        connections["llm_output_tokens"] = 16384
    if connections.get("llm_timeout_seconds") == 120:
        connections["llm_timeout_seconds"] = 900
    if result != document:
        policy["version"] = "2026-12-08.research-budget-v2"
    return result


def upgrade():
    connection = op.get_bind()
    connection.execute(sa.text("SELECT pg_advisory_xact_lock(48131620)"))
    for row in connection.execute(
        sa.text("SELECT id, revision, data FROM admin_configuration FOR UPDATE")
    ).mappings():
        document = upgraded_document(row["data"])
        if document == row["data"]:
            continue
        revision_number = row["revision"] + 1
        connection.execute(
            sa.text(
                "UPDATE admin_configuration SET data=:data, revision=:revision, updated_at=now() WHERE id=:id"
            ).bindparams(sa.bindparam("data", type_=JSONB)),
            {"data": document, "revision": revision_number, "id": row["id"]},
        )
        connection.execute(
            sa.text(
                "INSERT INTO admin_audit (id,actor,action,object_id,details,created_at) "
                "VALUES (:id,'budget-migration','configuration.save',:revision,:details,now())"
            ).bindparams(sa.bindparam("details", type_=JSONB)),
            {
                "id": str(uuid4()),
                "revision": str(revision_number),
                "details": {"before": row["data"], "after": document, "credentials_changed": []},
            },
        )


def downgrade():
    # Operator configuration is not automatically reverted after it may have been edited.
    pass
