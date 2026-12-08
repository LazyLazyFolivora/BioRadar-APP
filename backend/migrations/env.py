from alembic import context

from radar_backend.config import Settings
from radar_backend.storage import Base, Database


def run():
    db = Database.from_settings(Settings())
    with db.engine.connect() as connection:
        context.configure(connection=connection, target_metadata=Base.metadata, compare_type=True)
        with context.begin_transaction():
            context.run_migrations()
    db.close()


run()
