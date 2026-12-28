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


def check_publication(session, content, settings, *, automatic=False, acknowledge_lead=False):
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
    direct = ((revision.document_json or {}).get("direct_card") or {}) if revision else {}
    if (not automatic and content.kind == "brief" and content.source == "platform"
            and content.input_scope.get("manual_brief") and revision and not content.is_demo
            and len(citations) == 1 and citations[0].upstream_card_id == "manual:" + content.id):
        from .manual_briefs import check_manual, check_unique_source

        check_manual(revision.title, revision.summary, revision.body, revision.document_json["editorial_author"])
        check_unique_source(session, content.dedupe_key)
        return
    if not job:
        reuse = session.get(ContentReuse, content.id)
        if reuse:
            job = session.scalar(select(GenerationJob).where(
                GenerationJob.result_content_id == reuse.source_content_id,
                GenerationJob.status == "succeeded"))
    if not citations or (not direct and (
        not job or not revision.coverage_json.get("review", {}).get("supported")
    )):
        raise HTTPException(409, "生成或证据核验未完成，不能发布")
    if settings.environment == "production" and content.is_demo:
        raise HTTPException(409, "演示内容不能在生产环境发布")
    check_content_moderation(
        revision.title, revision.summary, revision.body, automatic=automatic,
        review_medical=job.input_json.get("config", {}).get("policy", {}).get("review_medical_phrases", False))
    # The platform preset gate is separate from the user editorial allowlist.
    if automatic and job and job.owner_user_id is None and content.source == "platform" and content.kind == "brief":
        check_platform_brief_auto_approval([c.snapshot_json for c in citations],
                                           job.result_json.get("review") or {}, is_demo=content.is_demo)
    from pydantic import ValidationError

    from .config import Skill
    from .direct_cards import BLOCKING_VERIFY
    from .errors import PipelineError
    from .frontline import manual_frontline
    from .generation import Evidence, validate_draft
    from .schemas import Draft
    from .storage import UpstreamCardState

    if direct:
        try:
            assert_current_materials(session, [c.snapshot_json for c in citations])
            card = citations[0].snapshot_json
            if (
                len(citations) != 1
                or card.get("is_preview")
                or card.get("parse_gate_blocked")
                or card.get("verification_status") in BLOCKING_VERIFY
            ):
                raise HTTPException(409, "上游成品卡已失效，不能发布")
        except PipelineError as exc:
            raise HTTPException(409, "上游成品卡已更新，请刷新后重试") from exc
        return

    frontline = manual_frontline(job.input_json)
    if frontline:
        if automatic or not acknowledge_lead or content.source != "platform" or content.kind != "brief":
            raise HTTPException(409, "一线稿件须单篇核对原文、确认未核标识并填写审核说明")
        if len(citations) != 1 or revision.document_json.get("card_kind") != "lead":
            raise HTTPException(409, "一线稿件引用或未核标识缺失")
    try:
        assert_current_materials(session, [c.snapshot_json for c in citations])
        if frontline:
            from .production import identifiers, verified

            card = citations[0].snapshot_json
            ref = job.input_json["editorial_sources"][0]
            namespace = card.get("upstream_namespace")
            row = session.get(UpstreamCardState, (namespace, card["card_id"])) if namespace else None
            if not row or identifiers(card) != ref or verified(row, frontline=True) != card:
                raise HTTPException(409, "一线原始线索已变化，请重新生成")
        validate_draft(
            Draft(
                title=revision.title,
                summary=revision.summary,
                sections=revision.sections_json,
                tags=revision.subject_tags,
            ),
            Evidence(cards=[c.snapshot_json for c in citations]),
            Skill.model_validate(job.input_json["config"]["skill"]),
            platform=True, frontline=frontline,
        )
    except (PipelineError, ValidationError) as exc:
        raise HTTPException(409, "稿件不满足当前引用与证据规则，请重新生成") from exc
