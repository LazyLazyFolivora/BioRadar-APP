"""Run real migration SQL on isolated tables when CI provides PostgreSQL."""

import os
import unittest
from unittest.mock import patch
from uuid import uuid4

import sqlalchemy as sa
from test_research_budget import migration, settings

from radar_backend.config import Configuration
from radar_backend.runtime_config import default_document
from radar_backend.storage import AdminAudit, AdminConfiguration


@unittest.skipUnless(os.environ.get("RADAR_TEST_DATABASE_URL"), "requires isolated PostgreSQL test URL")
class BudgetMigrationPostgresTests(unittest.TestCase):
    def test_upgrade_updates_json_revision_and_audit_preserving_credentials(self):
        engine = sa.create_engine(os.environ["RADAR_TEST_DATABASE_URL"])
        schema = "budget_test_" + uuid4().hex
        try:
            with engine.connect() as connection:
                # Transaction rollback removes this randomly named test schema and tables.
                transaction = connection.begin()
                try:
                    connection.execute(sa.schema.CreateSchema(schema))
                    connection.execute(sa.text(f'SET LOCAL search_path TO "{schema}"'))
                    AdminConfiguration.__table__.create(connection)
                    AdminAudit.__table__.create(connection)
                    document = default_document(Configuration(settings()))
                    document["policy"]["topic"].update(max_calls=16, max_cards=40, max_seconds=420)
                    document["policy"]["brief"]["max_calls"] = 777
                    document["connections"].update(llm_work_tokens=48000, llm_output_tokens=8192)
                    connection.execute(
                        AdminConfiguration.__table__.insert().values(
                            id=1, revision=7, data=document, encrypted_secrets="opaque-test-ciphertext"
                        )
                    )
                    module = migration()
                    with patch.object(module.op, "get_bind", return_value=connection):
                        module.upgrade()
                        module.upgrade()  # A repeat must not add a second revision/audit.
                    row = connection.execute(sa.select(AdminConfiguration.__table__)).mappings().one()
                    self.assertEqual(row["revision"], 8)
                    self.assertEqual(row["data"]["policy"]["topic"]["max_calls"], 0)
                    self.assertEqual(row["data"]["policy"]["brief"]["max_calls"], 777)
                    self.assertEqual(row["encrypted_secrets"], "opaque-test-ciphertext")
                    audit = connection.execute(sa.select(AdminAudit.__table__)).mappings().one()
                    self.assertEqual(audit["details"]["before"], document)
                    self.assertEqual(audit["details"]["after"], row["data"])
                finally:
                    transaction.rollback()
        finally:
            engine.dispose()
