"""Worker liveness and the narrow set of database failures safe to retry."""

from datetime import timedelta

from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import DisconnectionError, InterfaceError, OperationalError
from sqlalchemy.exc import TimeoutError as PoolTimeoutError

from .storage import WorkerHeartbeat, new_id, now

TRANSIENT_DATABASE_ERRORS = (OperationalError, InterfaceError, DisconnectionError, PoolTimeoutError)
HEARTBEAT_INTERVAL_SECONDS = 10
HEARTBEAT_STALE_SECONDS = 45


class WorkerHealth:
    def __init__(self, db):
        self.db, self.id = db, new_id()

    def touch(self):
        with self.db.session.begin() as session:
            statement = insert(WorkerHeartbeat).values(id=self.id, last_seen=now())
            session.execute(
                statement.on_conflict_do_update(
                    index_elements=[WorkerHeartbeat.id], set_={"last_seen": statement.excluded.last_seen}
                )
            )

    def remove(self):
        with self.db.session.begin() as session:
            session.execute(delete(WorkerHeartbeat).where(WorkerHeartbeat.id == self.id))


def worker_status(db):
    with db.session() as session:
        count = session.scalar(
            select(func.count())
            .select_from(WorkerHeartbeat)
            .where(WorkerHeartbeat.last_seen >= now() - timedelta(seconds=HEARTBEAT_STALE_SECONDS))
        )
    return {"status": "ok" if count else "unavailable", "active_workers": count}
