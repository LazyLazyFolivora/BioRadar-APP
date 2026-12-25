"""Reader-facing v1.1 documents and transactional delivery/change history."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from io import BytesIO
from itertools import batched
from xml.sax.saxutils import escape
from zipfile import ZIP_DEFLATED, ZipFile

from sqlalchemy import and_, select, text
from sqlalchemy.dialects.postgresql import insert

from .card_contract import key_facts
from .storage import (
    Content,
    ContentCitation,
    ContentRevision,
    DocumentChange,
    DocumentFeedback,
    DocumentReceipt,
    ReaderAction,
    Notification,
    TopicSubscription,
    now,
)

BEIJING = timezone(timedelta(hours=8))


def local_time(value):
    if not value:
        return None
    if isinstance(value, str):
        value = datetime.fromisoformat(value)
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(BEIJING).strftime("%Y-%m-%d %H:%M")


def summary_v11(item):
    data = item.model_dump(mode="json") if hasattr(item, "model_dump") else dict(item)
    if "coverage" in data:
        # Stored coverage contains full retrieval traces and upstream payloads.
        # Readers only need the limitation notice; retain full provenance in storage.
        data["coverage"] = {
            "gaps": ["部分问题尚缺少资料支持。"] if data["coverage"].get("gaps") else []
        }
    report = data.get("kind") == "topic_report" or data.get("doc_type") == "report"
    return {
        **data,
        "doc_id": data["id"],
        "doc_type": "report" if report else "article",
        "kind": "special" if report else "news",
        "lead": data.get("summary", ""),
        "cover_media_sha256": None,
        "topic_ids": [data["topic_id"]] if data.get("topic_id") else [],
        "object_refs": [],
        "nature_label": "mixed",
        "verify_status": data.get("verify_status") or (data.get("verify") or {}).get("biocheck_status") or "unknown",
        "published_at": local_time(data.get("published_at")),
        "has_correction": False,
        "withdrawn": False,
        "judgment_state": None,
    }


def decorate_summaries(session, items, owner=None):
    result = [summary_v11(item) for item in items]
    if not result:
        return result
    ids = [item["doc_id"] for item in result]
    corrected = select(DocumentChange.id).where(
        DocumentChange.content_id == Content.id, DocumentChange.kind == "correction"
    ).exists()
    documents = {
        row.id: row
        for row in session.execute(
            select(Content.id, Content.status, ContentRevision.document_json,
                   DocumentReceipt.read_at, corrected.label("has_correction"))
            .join(ContentRevision, and_(ContentRevision.content_id == Content.id,
                                        ContentRevision.revision == Content.current_revision))
            .outerjoin(DocumentReceipt, and_(DocumentReceipt.content_id == Content.id,
                                             DocumentReceipt.user_id == owner))
            .where(Content.id.in_(ids))
        )
    }
    from .media import summary_covers
    from .reader_metadata import public_metadata, verification

    # Also cover articles written before the status was projected.
    statuses = {}
    for cid, status in session.execute(
        select(ContentCitation.content_id, ContentCitation.snapshot_json["verify"]["biocheck_status"].as_string())
        .join(Content, and_(Content.id == ContentCitation.content_id,
                            Content.current_revision == ContentCitation.revision))
        .where(ContentCitation.content_id.in_(ids))
    ):
        statuses.setdefault(cid, []).append({"verify": {"biocheck_status": status}})
    covers = summary_covers(session, ids)
    for item in result:
        content_id = item["doc_id"]
        cover = covers.get(content_id)
        item["cover_media_sha256"] = cover["sha256"] if cover else None
        item["cover_media"] = cover
        document = documents[content_id]
        item.update(public_metadata(document.document_json or {}, document.read_at))
        item["verify_status"] = verification(statuses.get(content_id, []))
        item["withdrawn"] = document.status == "withdrawn"
        item["has_correction"] = document.has_correction
    return result


def _lock_publication(session):
    # Serialize delivery against changes so a concurrent withdrawal cannot miss a recipient.
    from .sync import PUBLICATION_LOCK

    session.execute(text("SELECT pg_advisory_xact_lock_shared(:key)"), {"key": PUBLICATION_LOCK})


def read_document(session, contents, content_id, owner, kind):
    _lock_publication(session)
    content = contents.readable_content(session, str(content_id), owner, kind, include_withdrawn=True, lock=True)
    _record_delivery(session, owner, {content.id: content}, read=True)
    article, revision = contents.load_detail(session, content)
    return article, document_v11(session, article, owner, revision=revision)


def receive_many(session, owner, content_ids, *, read=False):
    ids = sorted(set(content_ids))
    if not ids:
        return
    _lock_publication(session)
    # Every feed takes row locks in the same order, regardless of display order.
    contents = {c.id: c for c in session.scalars(
        select(Content).where(Content.id.in_(ids)).order_by(Content.id).with_for_update()
    )}
    if contents:
        _record_delivery(session, owner, contents, read=read)


def _record_delivery(session, owner, contents, *, read):
    ids = list(contents)
    read_at = now() if read else None
    statement = insert(DocumentReceipt).values([
        {"user_id": owner, "content_id": key, "read_at": read_at} for key in ids
    ])
    if read:
        statement = statement.on_conflict_do_update(
            index_elements=["user_id", "content_id"], set_={"read_at": read_at}
        )
    else:
        statement = statement.on_conflict_do_nothing()
    session.execute(statement)
    if read:
        session.execute(
            insert(ReaderAction).values([
                {"user_id": owner, "action": "history", "content_id": key} for key in ids
            ])
            .on_conflict_do_update(index_elements=["user_id", "action", "content_id"],
                                   set_={"updated_at": now()})
        )
    # A first delivery after a change must also expose the correction notice.
    _change_notices(session, [owner], contents)


def _change_notices(session, owners, contents):
    changes = session.scalars(select(DocumentChange).where(DocumentChange.content_id.in_(contents.keys())))
    rows = (row for change in changes for row in _notice_rows(
        owners, contents[change.content_id], change.kind, change.summary, str(change.id), change.details))
    for batch in batched(rows, 500):
        _insert_notices(session, batch)


def _notice_rows(owners, content, kind, summary, event_key, details):
    # Private content never leaks through subscriptions or historical delivery records.
    if content.source != "platform":
        owners = [owner for owner in owners if owner == content.owner_user_id]
    if not owners:
        return []
    titles = {
        "withdrawal": "一篇你收到的文稿已撤回",
        "correction": "一篇你收到的文稿已更正",
        "terminal_closure": "你关注的事项已有结局",
        "topic_update": "关注的专题有新内容",
        "generation_complete": "你提交的内容已生成",
    }
    notice = dict(content_id=content.id, kind=kind, summary=summary,
                  title=titles.get(kind, "有新的研究内容"), event_key=event_key, details=details or {})
    return [dict(notice, user_id=owner) for owner in owners]


def _insert_notices(session, rows):
    session.execute(
        insert(Notification).values(list(rows))
        .on_conflict_do_nothing(constraint="uq_notice_event_user")
    )


def add_notices(session, owners, content, kind, summary, event_key, details=None):
    rows = _notice_rows(owners, content, kind, summary, event_key, details)
    if rows:
        _insert_notices(session, rows)


def notify_publication(session, content):
    if content.status != "published":
        return
    event_key = f"published:{content.id}:{content.current_revision}"
    if content.owner_user_id:
        label = "专题研报" if content.kind == "topic_report" else "快讯"
        add_notices(session, [content.owner_user_id], content, "generation_complete",
                   f"你的{label}已生成，点击查看内容。", event_key)
    if not content.topic_id:
        return
    from .storage import NotificationOutbox
    session.execute(insert(NotificationOutbox).values(
        event_key=event_key, content_id=content.id,
        after_user="", done=False, created_at=now()).on_conflict_do_nothing())


def dispatch_notifications(db, batch_size=100):
    from .storage import NotificationOutbox
    from .sync import PUBLICATION_LOCK
    with db.session.begin() as session:
        # Acquire the publication lock before content row locks, matching receive_many().
        session.execute(text("SELECT pg_advisory_xact_lock_shared(:key)"), {"key": PUBLICATION_LOCK})
        event = session.scalar(select(NotificationOutbox).where(NotificationOutbox.done.is_(False))
                               .order_by(NotificationOutbox.created_at)
                               .with_for_update(skip_locked=True).limit(1))
        if not event:
            return False
        content = session.get(Content, event.content_id, with_for_update=True)
        if not content or content.status != "published":
            event.done = True
            return True
        query = select(TopicSubscription.user_id).where(
            TopicSubscription.topic_id == content.topic_id, TopicSubscription.push.is_(True),
            TopicSubscription.user_id > event.after_user)
        if content.source != "platform":
            query = query.where(TopicSubscription.user_id == content.owner_user_id)
        owners = session.scalars(query.order_by(TopicSubscription.user_id).limit(batch_size)).all()
        if owners:
            # The publication and content locks already cover the whole batch.
            session.execute(insert(DocumentReceipt).values([
                {"user_id": owner, "content_id": content.id} for owner in owners
            ]).on_conflict_do_nothing())
            _change_notices(session, owners, {content.id: content})
            label = "快讯主题" if content.kind == "brief" else "专题"
            add_notices(session, owners, content, "topic_update", f"你关注的{label}已发布新内容。", event.event_key)
            event.after_user = owners[-1]
        event.done = len(owners) < batch_size
        return True


def record_change(session, content, kind, reason, details=None):
    """Keep the old revision immutable; status change, new revision and notices commit together."""
    previous = session.get(ContentRevision, (content.id, content.current_revision))
    if not previous:
        return
    old_number = content.current_revision
    content.current_revision += 1
    session.add(
        ContentRevision(
            content_id=content.id,
            revision=content.current_revision,
            title=previous.title,
            summary=previous.summary,
            body=previous.body,
            sections_json=previous.sections_json,
            subject_tags=previous.subject_tags,
            as_of_date=previous.as_of_date,
            coverage_json=previous.coverage_json,
            document_json=previous.document_json,
        )
    )
    session.flush()
    for citation in session.scalars(
        select(ContentCitation).where(
            ContentCitation.content_id == content.id, ContentCitation.revision == old_number
        )
    ):
        session.add(
            ContentCitation(
                content_id=content.id,
                revision=content.current_revision,
                citation_no=citation.citation_no,
                upstream_card_id=citation.upstream_card_id,
                upstream_card_revision=citation.upstream_card_revision,
                evidence_version_id=citation.evidence_version_id,
                result_nature=citation.result_nature,
                snapshot_json=citation.snapshot_json,
            )
        )
    if kind is None:
        return
    change = DocumentChange(
        content_id=content.id,
        revision=content.current_revision,
        kind=kind,
        summary=reason,
        reason=reason,
        details=details or {},
    )
    session.add(change)
    session.flush()
    for owners in session.scalars(
        select(DocumentReceipt.user_id).where(DocumentReceipt.content_id == content.id)
    ).partitions(100):
        add_notices(session, owners, content, kind, reason, str(change.id), details)


def _reader_blocks(stored):
    """Give saved blocks stable anchors before inserting figures, without editing the revision."""
    reserved = {b["block_id"] for b in stored if isinstance(b.get("block_id"), str)}
    used = set()
    blocks = []
    for index, block in enumerate(stored):
        anchor = block.get("block_id")
        if not isinstance(anchor, str) or not anchor.strip() or anchor in used:
            anchor = f"stored-{index}"
            while anchor in reserved:
                anchor += "-"
            block = {**block, "block_id": anchor}
        used.add(anchor)
        blocks.append(block)
    return blocks


def document_v11(session, article, owner, *, revision=None):
    doc = summary_v11(article)
    actions = set(session.scalars(select(ReaderAction.action).where(
        ReaderAction.user_id == owner, ReaderAction.content_id == article.id)))
    doc.update(liked="likes" in actions, favorited="favorites" in actions)
    content = session.get(Content, article.id)
    if revision is None:
        revision = session.get(ContentRevision, (article.id, article.revision))
    additions = revision.document_json or {}
    from .reader_metadata import public_metadata, social_blocks

    doc.update(public_metadata(additions))
    doc["unlinked_mentions"] = additions.get("unlinked_mentions", [])
    doc["commentary_stats"] = additions.get(
        "commentary_stats", {"primary_source_count": 0, "commentator_count": 0, "folded_mention_count": 0}
    )
    from .reader_metadata import verification
    from .polish import evidence_sections, reader_evidence

    doc["verify_status"] = verification([c.snapshot for c in article.citations])
    doc["paragraph_trace"] = additions.get("paragraph_trace", [])
    citations = []
    reference_ids = {}
    for citation in article.citations:
        cid = f"c{citation.citation_no}"
        reference_ids[citation.card_id] = cid
        snapshot = citation.snapshot
        sources = [s.model_dump() for s in citation.reader_sources]
        # Only explicit upstream support levels are rendered as such; don't infer 'stated_done'.
        support = snapshot.get("support_level")
        support_note = (
            snapshot.get("support_note")
            if support in {"stated_plan", "reported_at_meeting", "inferred"}
            else None
        )
        citations.append(
            {
                "id": cid,
                "label": sources[0]["name"] if sources else "参考资料",
                "tier": "参考来源",
                "source_tier": snapshot.get("source_tier") or "unknown",
                "version_id": citation.evidence_version_id,
                "evidence_version_id": citation.evidence_version_id,
                "media_sha256": None,
                "card_id": citation.card_id,
                "support_level": support or "unknown",
                "support_note": support_note,
                "reader_sources": sources,
                "key_facts": key_facts(snapshot),
                "verify_status": (snapshot.get("verify") or {}).get("biocheck_status") or "unknown",
                **({"evidence": reader_evidence(snapshot)} if doc["doc_type"] == "article" else {}),
                "citation_no": citation.citation_no,
            }
        )
    if doc["doc_type"] == "article":
        doc["evidence_sections"] = evidence_sections(citations, doc["paragraph_trace"])
    blocks = _reader_blocks(additions.get("blocks") or [])
    if not blocks:
        for index, section in enumerate(article.sections):
            if doc["doc_type"] == "report" and section.get("heading"):
                blocks.append(
                    {"block_id": f"h{index}", "type": "heading", "level": 1, "text": section["heading"]}
                )
            for part, paragraph in enumerate(section.get("text", "").splitlines()):
                if paragraph.strip():
                    blocks.append(
                        {
                            "block_id": f"p{index}-{part}",
                            "type": "paragraph",
                            "text": paragraph,
                            "nature": section.get("nature", "clue"),
                            "citation_ids": [
                                reference_ids[c]
                                for c in section.get("citation_ids", [])
                                if c in reference_ids
                            ],
                        }
                    )
    from .media import insert_figures
    media = insert_figures(blocks, [citation.snapshot for citation in article.citations], reference_ids,
                           additions.get("media_sections"), bool(additions.get("direct_card")))
    doc["media"] = media
    doc["cover_media_sha256"] = media[0]["sha256"] if media else None
    doc["cover_media"] = media[0] if media else None
    blocks.extend(social_blocks(additions))
    changes = session.scalars(
        select(DocumentChange)
        .where(DocumentChange.content_id == article.id)
        .order_by(DocumentChange.revision)
    ).all()
    corrections = [
        {
            "revision": c.revision,
            "at": local_time(c.created_at),
            "type": c.kind,
            "summary": c.summary,
            "reason": c.reason,
            "before": str(c.details.get("before") or ""),
            "after": str(c.details.get("after") or ""),
            "field_diffs": c.details.get("field_diffs", []),
        }
        for c in changes
    ]
    feedback = session.get(DocumentFeedback, (owner, article.id))
    doc.update(
        {
            "updated_at": local_time(revision.created_at),
            "blocks": blocks,
            "citations": citations,
            "corrections": corrections,
            "has_correction": bool(corrections),
            "withdrawn": content.status == "withdrawn",
            "my_mark": feedback.mark if feedback else None,
            "verify": {
                "status": doc["verify_status"],
                "mode": "source_based_writing",
            },
            "confidence_parts": [
                {
                    "part": "original",
                    "label": "参考来源",
                    "state": "partial",
                    "text": "可展开查看本文引用的资料；没有公开链接的材料仅保留来源说明。",
                }
            ],
            "based_on": {
                "cards": len(citations),
                "originals": len({c["version_id"] for c in citations if c["version_id"]}),
            },
            "judgment": additions.get("judgment"),
            "exportable_formats": ["md", "docx"] if doc["doc_type"] == "report" else [],
        }
    )
    if doc["withdrawn"] and not corrections:
        # Historical withdrawals predate the v1.1 change table; keep their status visible.
        doc["corrections"] = [
            {
                "revision": article.revision,
                "at": local_time(revision.created_at),
                "type": "withdrawal",
                "summary": "本文已撤回，待重新整理。",
                "reason": "本文已撤回，待重新整理。",
            }
        ]
        doc["has_correction"] = True
    if article.coverage.get("gaps"):
        doc["confidence_parts"].append(
            {
                "part": "coverage_and_freshness",
                "label": "资料范围",
                "state": "partial",
                "text": "部分问题尚缺少资料支持，请结合正文中的限制说明阅读。",
            }
        )
    if doc["doc_type"] == "report":
        doc.update(
            toc=[
                {"block_id": b["block_id"], "text": b["text"]}
                for b in blocks
                if b.get("type") == "heading" and b.get("level") == 1 and b.get("text")
            ],
            authored_by="recipe",
            recipe_id=content.topic_id,
        )
    return doc


def document_lines(doc):
    def refs(item):
        ids = item.get("citation_ids") or ([item["citation_id"]] if item.get("citation_id") else [])
        return "".join(f"[{cid}]" for cid in ids)

    lines = [doc["title"], doc["lead"], f"发布于 {doc['published_at']}"]
    if doc.get("withdrawn"):
        lines.append("本文已撤回，请勿据此作出判断。")
    lines.extend(c["summary"] for c in doc.get("corrections", []))
    for block in doc["blocks"]:
        kind = block.get("type")
        if kind in {"heading", "paragraph", "callout", "coverage_note"}:
            lines.append(block.get("text", "") + refs(block))
        elif kind == "bullet_list":
            lines.extend("• " + i.get("text", "") + refs(i) for i in block.get("items", []))
        elif kind == "table":
            lines.append(" | ".join(map(str, block.get("columns", []))))
            lines.extend(" | ".join(map(str, row)) for row in block.get("rows", []))
            lines.append(block.get("caption", "") + refs(block))
        elif kind == "stat_row":
            lines.extend(
                f"{i.get('label', '')}: {i.get('value', '')}{i.get('unit', '')}" + refs(i)
                for i in block.get("items", [])
            )
        elif kind == "figure":
            lines.append(block.get("caption", "图示") + refs(block))
        elif kind == "expert_commentary":
            lines.append("观点摘录，未核实 · " + block.get("author_name", ""))
            lines.append(block.get("quote_original", ""))
            lines.extend(block.get("points_zh", []))
            if block.get("has_image_unread"):
                lines.append("原帖带图，以上要点未包含图片内容。")
            lines.append(block.get("source_url", ""))
        elif kind == "lead_notice":
            lines.extend(
                [
                    block.get("unverified_note") or "未经官方证实",
                    block.get("claim_zh", ""),
                    block.get("claimed_by", ""),
                ]
            )
            lines.extend("其他解释：" + v for v in block.get("alternatives", []))
            lines.extend(
                ["证实条件：" + block.get("confirm_if", ""), "证伪条件：" + block.get("refute_if", "")]
            )
        elif kind == "judgment_box" and doc.get("judgment"):
            judgment = doc["judgment"]
            lines.append("研判：" + judgment.get("claim", ""))
            lines.extend("也可能是：" + t for t in judgment.get("alternatives", []))
            lines.extend("出现以下情况则撤回：" + t for t in judgment.get("falsifiers", []))
    lines.append("参考来源")
    for citation in doc["citations"]:
        lines.append(f"[{citation['id']}] {citation['label']}")
        if citation.get("support_note"):
            lines.append(citation["support_note"])
        lines.extend(
            " ".join(str(s.get(k) or "") for k in ("title", "published_at", "url"))
            for s in citation.get("reader_sources", [])
        )
    return lines


def export_docx(doc):
    output = BytesIO()
    paragraphs = "".join(
        f'<w:p><w:r><w:t xml:space="preserve">{escape(line)}</w:t></w:r></w:p>'
        for line in document_lines(doc)
    )
    with ZipFile(output, "w", ZIP_DEFLATED) as archive:
        archive.writestr(
            "[Content_Types].xml",
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
            "</Types>",
        )
        archive.writestr(
            "_rels/.rels",
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>'
            "</Relationships>",
        )
        archive.writestr(
            "word/document.xml",
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
            f"<w:body>{paragraphs}</w:body></w:document>",
        )
    return output.getvalue()
