"""Owner-scoped encrypted history. Never keep a database connection during SSE."""

import json
from datetime import timedelta

from fastapi import HTTPException
from sqlalchemy import select

from .runtime_config import cipher
from .storage import AskRun, AskThread, AskTurn, now

EXPIRED = "这段对话已无法接续，请重新提问"


def owned(session, owner, identity, *, lock=False):
    query = select(AskThread).where(AskThread.id == identity, AskThread.user_id == owner)
    row = session.scalar(query.with_for_update() if lock else query)
    if not row:
        raise HTTPException(404, "对话不存在")
    return row


def resumable(row):
    return bool(row.follow_secret and now() - row.updated_at < timedelta(days=7))


class History:
    def __init__(self, db, settings):
        self.db = db
        self.box = cipher(settings)

    def reserve(self, owner, identity, seconds):
        with self.db.session.begin() as session:
            row = owned(session, owner, identity, lock=True)
            if not resumable(row):
                raise HTTPException(410, EXPIRED)
            if row.busy_until and row.busy_until > now():
                raise HTTPException(409, "本轮回答尚未完成")
            row.version += 1
            row.busy_until = now() + timedelta(seconds=seconds)
            return self.box.decrypt(row.follow_secret).decode(), row.version

    def release(self, owner, identity, version, expired):
        with self.db.session.begin() as session:
            row = owned(session, owner, identity, lock=True)
            if row.version == version:
                row.busy_until = None
                if expired:
                    row.follow_secret = None

    def save(self, owner, identity, version, question, answer, token, *, run_id=None):
        with self.db.session.begin() as session:
            if run_id:
                run = session.get(AskRun, run_id, with_for_update=True)
                if not run or run.user_id != owner or run.status != "running":
                    raise HTTPException(409, "本轮问答已停止")
            if identity:
                row = owned(session, owner, identity, lock=True)
                if row.version != version or not row.busy_until:
                    raise HTTPException(409, "对话已更新，请重新打开")
            else:
                row = AskThread(user_id=owner, version=1)
                session.add(row)
                session.flush()
            row.busy_until = None
            row.updated_at = now()
            row.follow_secret = self.box.encrypt(token.encode()) if token else None
            body = json.dumps({"question": question, "answer": answer}, ensure_ascii=False).encode()
            session.add(AskTurn(thread_id=row.id, number=row.version, payload=self.box.encrypt(body)))
            if run_id:
                # Never expose a completed task before its encrypted answer is committed.
                run.thread_id, run.turn_number = row.id, row.version
                run.status, run.preview = "succeeded", None
            return row.id

    def recent(self, owner, offset, limit):
        with self.db.session() as session:
            rows = session.execute(
                select(AskThread, AskTurn.payload)
                .join(AskTurn)
                .where(AskThread.user_id == owner, AskTurn.number == 1)
                .order_by(AskThread.updated_at.desc(), AskThread.id.desc())
                .offset(offset)
                .limit(limit + 1)
            ).all()
            return {
                "items": [
                    {
                        "conversation_id": r.id,
                        "question": json.loads(self.box.decrypt(body))["question"][:120],
                        "updated_at": r.updated_at.isoformat(),
                        "can_follow": resumable(r),
                    }
                    for r, body in rows[:limit]
                ],
                "has_more": len(rows) > limit,
            }

    def read(self, owner, identity, before, limit):
        with self.db.session() as session:
            row = owned(session, owner, identity)
            query = select(AskTurn).where(AskTurn.thread_id == identity)
            if before:
                query = query.where(AskTurn.number < before)
            turns = session.scalars(query.order_by(AskTurn.number.desc()).limit(limit + 1)).all()
            return {
                "conversation_id": identity,
                "can_follow": resumable(row),
                "before": turns[limit - 1].number if len(turns) > limit else None,
                "turns": [
                    {**json.loads(self.box.decrypt(t.payload)), "created_at": t.created_at.isoformat()}
                    for t in reversed(turns[:limit])
                ],
            }

    def remove(self, owner, identity):
        with self.db.session.begin() as session:
            row = owned(session, owner, identity, lock=True)
            if row.busy_until and row.busy_until > now():
                raise HTTPException(409, "请等待本轮问答结束后再删除")
            session.delete(row)
