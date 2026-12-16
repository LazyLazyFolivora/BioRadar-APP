"""Shared validation for optional reader profile fields sent upstream."""

MAX_AFFILIATIONS = 20
MAX_AFFILIATION_LENGTH = 80


def normalize_affiliations(values) -> list[str]:
    if values is None:
        return []
    if not isinstance(values, (list, tuple)):
        raise ValueError("所属机构格式无效")
    result, seen = [], set()
    for value in values:
        if not isinstance(value, str):
            raise ValueError("所属机构名称格式无效")
        name = " ".join(value.split()).strip()
        if not name:
            continue
        if len(name) > MAX_AFFILIATION_LENGTH:
            raise ValueError(f"单个机构名称不能超过 {MAX_AFFILIATION_LENGTH} 个字符")
        key = name.casefold()
        if key in seen:
            continue
        seen.add(key)
        result.append(name)
        if len(result) > MAX_AFFILIATIONS:
            raise ValueError(f"所属机构最多填写 {MAX_AFFILIATIONS} 个")
    return result
