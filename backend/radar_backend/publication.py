"""Shared publication gate for administrator approval and user allowlist automation."""

from fastapi import HTTPException
from sqlalchemy import select

from .content_moderation import check_content_moderation
from .storage import ContentCitation, ContentReuse, ContentRevision, GenerationJob
from .sync import assert_current_materials


def check_publication(session, content, settings, *, automatic=False):
    revision = session.get(ContentRevision, (content.id, content.current_revision))
    job = session.scalar(
        select(GenerationJob).where(
            GenerationJob.result_content_id == content.id, GenerationJob.status == "succeeded"
        )
    )
    citations = session.scalars(
        select(ContentCitation).where(
            ContentCitation.content_id == content.id,
            ContentCitation.revision == content.current_revision,
        )
    ).all()
    if not job:
        reuse = session.get(ContentReuse, content.id)
        if reuse:
            job = session.scalar(select(GenerationJob).where(
                GenerationJob.result_content_id == reuse.source_content_id,
                GenerationJob.status == "succeeded"))
    if not job or not citations or not revision.coverage_json.get("review", {}).get("supported"):
        raise HTTPException(409, "生成或证据核验未完成，不能发布")
    if settings.environment == "production" and content.is_demo:
        raise HTTPException(409, "演示内容不能在生产环境发布")
    check_content_moderation(revision.title, revision.summary, revision.body, automatic=automatic)
    from pydantic import ValidationError

    from .config import Skill
    from .errors import PipelineError
    from .generation import Evidence, validate_draft
    from .schemas import Draft

    try:
        assert_current_materials(session, [c.snapshot_json for c in citations])
        validate_draft(
            Draft(
                title=revision.title,
                summary=revision.summary,
                sections=revision.sections_json,
                tags=revision.subject_tags,
            ),
            Evidence(cards=[c.snapshot_json for c in citations]),
            Skill.model_validate(job.input_json["config"]["skill"]),
            platform=True,
        )
    except (PipelineError, ValidationError) as exc:
        raise HTTPException(409, "稿件不满足当前引用与证据规则，请重新生成") from exc
