"""Public navigation metadata from the v1.3.4 handoff."""

HOME_COLUMNS = [
    {"column_code": code, "label": label, "labels": labels.split()}
    for code, label, labels in (
        ("frontline", "一线", ""),
        ("regulatory", "监管", "审评审批 加快通道 法规政策 质量标准 安全警戒"),
        ("clinical", "临床", "新登记 阶段推进 数据读出 异常预警"),
        ("research", "科研", "机制靶点 前沿技术 临床转化 专利成果"),
        ("pharmacy", "药学", "化学药 生物药 中药 制剂递送 药理机制"),
        ("industry", "产业", "法定公告 管线动态 交易融资 披露异动"),
    )
]
COLUMN_CODES = [entry["column_code"] for entry in HOME_COLUMNS]
OFFICIAL_TOPICS = [
    {"topic_id": code, "label": label, "labels": labels.split()}
    for code, label, labels in (
        ("multi_target", "多靶标前沿追踪", "临床进展 方法与工具 综述"),
        ("glp1_metabolic", "GLP-1 与代谢赛道", "监管 临床 科研 产业"),
        ("adc_global", "ADC 与偶联药物追踪", "监管 临床 科研 产业"),
        ("jiangsu_pharma", "江苏重点药企与区域对标", "监管 临床 公告 区域"),
    )
]
JUDGMENT_BANNER = {"topic_id": "fixed_risk_signals", "label": "关键研判与异动预警", "card_type": "judgment_card"}
TOPIC_DESCRIPTIONS = {
    "fixed_risk_signals": "行业趋势、重点事件与数据解读",
    "multi_target": "新靶点、新机制与研发进展",
    "glp1_metabolic": "GLP-1 相关药物研发、临床与市场动态",
    "adc_global": "ADC 研发进展、临床数据与产业动态",
    "jiangsu_pharma": "江苏医药产业动态与企业竞争力分析",
}
for entry in [JUDGMENT_BANNER, *OFFICIAL_TOPICS]:
    entry["description"] = TOPIC_DESCRIPTIONS[entry["topic_id"]]

TOPIC_NAVIGATION = {"official_topics": OFFICIAL_TOPICS, "judgment_banner": JUDGMENT_BANNER,
                    "personal_topics_label": "我的定制专题"}
OFFICIAL_BY_ID = {item["topic_id"]: item for item in [*OFFICIAL_TOPICS, JUDGMENT_BANNER]}
TOPIC_ALIASES = {
    code: code for code in [*(topic["topic_id"] for topic in OFFICIAL_TOPICS), JUDGMENT_BANNER["topic_id"]]
}
for canonical, aliases in (
    ("glp1_metabolic", "glp1_metabolic_obesity_watch glp1_metabolic_obesity_biweekly "
                       "glp1_metabolic_obesity_longterm glp1_gipr_gcgr_multitarget_obesity_14d ts2_glp1_metabolic"),
    ("adc_global", "adc_global_watch adc_global_biweekly adc_global_biweekly_watch ts2_adc_global"),
    ("jiangsu_pharma", "jiangsu_pharma_weekly_brief jiangsu_pharma_weekly_brief_v1 "
                       "jiangsu_4clusters_3tracks_weekly ts2_jiangsu_biopharma"),
):
    TOPIC_ALIASES.update(dict.fromkeys(aliases.split(), canonical))


def topic_aliases(canonical):
    return [name for name, target in TOPIC_ALIASES.items() if target == canonical] or [canonical]


def local_official_topic(session, canonical):
    from sqlalchemy import case, exists, or_, select

    from .storage import Content, ContentCitation, Topic

    aliases = topic_aliases(canonical)
    matching_report = exists(select(Content.id).join(ContentCitation, ContentCitation.content_id == Content.id).where(
        Content.topic_id == Topic.id, Content.source == "platform", Content.status == "published",
        ContentCitation.revision == Content.current_revision,
        ContentCitation.snapshot_json["topic_id"].as_string().in_(aliases),
    ))
    return session.scalar(select(Topic).where(
        Topic.source == "platform", Topic.status == "active",
        or_(Topic.preset_key.in_(aliases), matching_report),
    ).order_by(case((Topic.preset_key == canonical, 0), (Topic.preset_key.in_(aliases), 1), else_=2),
               Topic.created_at, Topic.id).limit(1))
