"""Import only aggregate metrics from the verified teaching and research ledger."""

import argparse
import json
from pathlib import Path

from sqlalchemy import delete

from .config import Settings
from .storage import Database, FacultySummary


def read_ledger(path: Path):
    # The delivery uses a JS assignment. Only decode its literal JSON, never execute it.
    text = path.read_text(encoding="utf-8-sig").strip()
    if not text.startswith("const DATA="):
        raise ValueError("请使用统计台账中的 data.js")
    return json.loads(text.removeprefix("const DATA=").removesuffix(";"))


def summaries(data):
    if data["finance_view"]["vertical_basis"] != "project" or not data["records"]:
        raise ValueError("台账为空或纵向经费口径已变化")
    people = {p["key"]: p for p in data["people"] if not p["unresolved"]}
    buckets = {}

    def periods(key, record):
        if key not in people:
            return []
        values = buckets.setdefault(key, {})
        year = record.get("y")
        fixed = record.get("m") in ("graduate", "graduate_hours")
        groups = [values.setdefault("all", {})]
        if fixed or (year and 2021 <= year <= 2025):
            groups.append(values.setdefault("2021-2025", {}))
        if fixed or year == 2026:
            groups.append(values.setdefault("2026", {}))
        return groups

    for record in data["records"]:
        metric, amount = record["m"], record["n"]
        if metric == "receipt":
            fields = ({"horizontal": "h_receipt", "vertical": "v_receipt"}[record["kind"]], "total_receipt")
        elif metric in ("contract", "project"):
            fields = ("h_contract" if metric == "contract" else "v_contract", "total_contract")
        elif metric in ("achievement", "undergrad", "graduate_hours", "other"):
            fields = (metric,)
        elif metric == "graduate":
            fields = ()  # Old converted workload does not count as teaching hours.
        else:
            raise ValueError("无法识别的台账指标")
        for values in periods(record["k"], record):
            if amount is not None:
                for field in fields:
                    values[field] = values.get(field, 0) + amount
    # A shared result includes the person in the cohort, without duplicating individual points.
    for record in data["collaborations"]:
        for key in record["contributors"]:
            periods(key, record)

    roster = data["major_roster"]
    for key, values in buckets.items():
        majors = roster["people"].get(key, {}).get("major_keys", [])
        photo = data["portraits"].get(key, {}).get("data_url")
        if photo and not photo.startswith("data:image/jpeg;base64,"):
            raise ValueError("不支持的头像类型")
        yield FacultySummary(
            name=people[key]["name"],
            department=data["primary_departments"]["people"].get(key, {}).get("department") or "未分类",
            majors=[roster["majors"][major]["full_name"] for major in majors],
            periods=values, portrait=photo,
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ledger", type=Path)
    parser.add_argument("--replace", action="store_true", help="事务内替换统计快照，默认仅校验")
    args = parser.parse_args()
    rows = list(summaries(read_ledger(args.ledger)))
    if not rows:
        raise ValueError("没有可识别的教师记录")
    print(f"教师 {len(rows)} 人，含头像 {sum(bool(r.portrait) for r in rows)} 人")
    if args.replace:
        db = Database.from_settings(Settings())
        try:
            with db.session.begin() as session:
                session.execute(delete(FacultySummary))
                session.add_all(rows)
            print("已更新教师统计快照")
        finally:
            db.close()


if __name__ == "__main__":
    main()
