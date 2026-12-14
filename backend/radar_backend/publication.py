"""Shared publication gate for administrator approval and user allowlist automation."""

from fastapi import HTTPException
from sqlalchemy import select

from .content_moderation import ModerationHold, check_content_moderation
from .evidence_adapter import publication_blocked
from .storage import ContentCitation, ContentReuse, ContentRevision, GenerationJob
from .sync import assert_current_materials


def check_platform_brief_auto_approval(cards, review, *, is_demo):
    if is_demo or review.get("supported") is not True or review.get("mode") == "fixture" or not cards:
        raise ModerationHold(409, "快讯缺少正式成稿核对或引用证据，请人工审核")
    check_verified_cards(cards)


def check_verified_cards(cards):
    for card in cards:
        verify = card.get("verify") or {}
        receipt = verify.get("receipt") or {}
        fact_check = (card.get("confidence_parts") or {}).get("fact_verification") or {}
        if (
            card.get("card_type") != "fact_card"
            or card.get("result_nature") != "fact"
            or card.get("is_preview") is not False
            or publication_blocked(card)
            or not card.get("evidence_version_id")
            or verify.get("allow_auto_publish") is not True
            or verify.get("mode") != "biocheck_live"
            or verify.get("biocheck_status") not in {"supported", "verified_biocheck", "verified"}
            or receipt.get("hard_fact_passed") is not True
            or fact_check.get("status") != "present"
        ):
            raise ModerationHold(409, "有引用未满足上游自动放行和事实核查条件，请人工审核")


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
    check_content_moderation(
        revision.title, revision.summary, revision.body, automatic=automatic,
        review_medical=job.input_json.get("config", {}).get("policy", {}).get("review_medical_phrases", False))
    # The platform preset gate is separate from the user editorial allowlist.
    if automatic and job.owner_user_id is None and content.source == "platform" and content.kind == "brief":
        check_platform_brief_auto_approval([c.snapshot_json for c in citations],
                                           job.result_json.get("review") or {}, is_demo=content.is_demo)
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
