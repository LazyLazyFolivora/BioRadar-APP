"""Convert the supplied editorial workbooks to a backend dashboard publication.

Install scripts/requirements-dashboard.txt; run from any directory. Inputs are
read-only. The generated JSON is checked in and needs no Python on a phone.
"""
from __future__ import annotations

import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import re

from openpyxl import load_workbook
from openpyxl.utils import get_column_letter

ROOT = Path(__file__).resolve().parents[1]


def clean(value):
    return "" if value is None else str(value).strip()


def table(sheet, start, end, first=1, last=None):
    return [list(row) for row in sheet.iter_rows(
        min_row=start, max_row=end, min_col=first,
        max_col=last or sheet.max_column, values_only=True)]


def record(key, name, pairs, **extra):
    return dict(id=key, name=clean(name), fields=[
        [label, clean(value)] for label, value in pairs if clean(value)], **extra)


def panel(key, title, kind, categories, series, source, **extra):
    return dict(id=key, title=title, kind=kind, categories=list(map(str, categories)),
                series=[dict(name=n, values=v) for n, v in series], source=source,
                unit="个", **extra)


def rank_panel(key, title, counts, source, **extra):
    pairs = sorted(counts.items(), key=lambda pair: -pair[1])
    return panel(key, title, "rank", [p[0] for p in pairs],
                 [("数量", [p[1] for p in pairs])], source, **extra)


def cn1(w):
    rows = table(w["药品信息表格"], 2, 248)
    headers = [clean(c.value) for c in w["药品信息表格"][1]]
    records = [record(f"cn1-{i}", r[1], zip(headers, r), year=clean(r[0]),
                      region=clean(r[4]), disease=clean(r[6]), mechanism=clean(r[8]),
                      drug_type=clean(r[3]), overseas=clean(r[9]))
               for i, r in enumerate(rows, 2) if r[1]]
    ref = "药品信息表格!A1:N248"
    years = sorted({r["year"] for r in records})
    types = ["化学药", "生物药", "中药"]
    annual = panel("annual", "年度获批数量", "stack", years,
                   [(t, [sum(r["year"] == y and r["drug_type"] == t for r in records)
                         for y in years]) for t in types], ref,
                   note="2026H1 为半年数据，不与完整年度直接比较增速。")
    annual["drill"] = [[r["id"] for r in records if r["year"] == y] for y in years]
    regions = rank_panel("regions", "省份 / 国家分布", Counter(r["region"] for r in records), ref)
    regions["kind"] = "map"
    regions["drill"] = [[r["id"] for r in records if r["region"] == c] for c in regions["categories"]]
    panels = [annual, regions]
    for key, title, field in [("disease", "疾病领域年度构成", "disease"),
                               ("mechanism", "作用机制年度构成", "mechanism")]:
        names = list(dict.fromkeys(r[field] or "未注明" for r in records))
        p = panel(key, title, "percent", years,
                  [(name, [sum(r["year"] == y and (r[field] or "未注明") == name for r in records)
                           for y in years]) for name in names], ref,
                  note="每年独立计算占比；分类沿用提供的表格。")
        p["drill"] = annual["drill"]
        panels.append(p)
    panels.append(dict(id="overseas", title="已在美国、欧盟和日本上市的中国创新药（2021-2026）", kind="records", source=ref,
                       ids=[r["id"] for r in records if r["overseas"]],
                       note="保留原表列出的欧美日上市信息与适应症说明。"))
    return dict(id="cn1", title="中国创新药获批", subtitle="创新版图 · 疾病领域 · 作用机制",
                period="2021—2026H1", total=len(records), unit="个药品", records=records,
                metrics=[["收录药品", len(records)], ["2025 年获批", sum(r["year"] == "2025" for r in records)],
                         ["2026H1 获批", sum(r["year"] == "2026H1" for r in records)],
                         ["覆盖地区 / 国家", len(regions["categories"])]], panels=panels,
                notes=["按药品信息表格逐行统计。2026H1 单独标注；地区包含境内省份与境外国家。"])


def combo(w):
    sheet = w["药品信息表格"]
    headers = [clean(c.value) for c in sheet[1]]
    records = [record(f"combo-{i}", r[1], zip(headers, r), region=clean(r[4]),
                      disease=clean(r[6])) for i, r in enumerate(table(sheet, 2, 73), 2) if r[1]]
    provinces = set("北京 天津 河北 山西 内蒙古 辽宁 吉林 黑龙江 上海 江苏 浙江 安徽 福建 江西 山东 河南 湖北 湖南 广东 广西 海南 重庆 四川 贵州 云南 西藏 陕西 甘肃 青海 宁夏 新疆 台湾 香港 澳门".split())
    for r in records:
        r["domestic"] = "国内" if r["region"] in provinces else "境外"
    ref = "药品信息表格!A1:S73"
    panels = []
    for key, title, field in [("disease", "疾病领域分布", "disease"), ("region", "国内 / 境外分布", "domestic")]:
        p = rank_panel(key, title, Counter(r[field] for r in records), ref)
        p["kind"] = "donut"
        p["drill"] = [[r["id"] for r in records if r[field] == c] for c in p["categories"]]
        panels.append(p)
    by_name = {r["name"]: r["id"] for r in records}
    edges = []
    for a, b, count, drugs, *_ in table(w["靶点连线图示意图"], 3, 36):
        names = clean(drugs).split("；")
        missing = [n for n in names if n not in by_name]
        if missing:
            raise ValueError(f"Unresolved graph drugs: {missing}")
        edges.append(dict(source=a, target=b, count=count, ids=[by_name[n] for n in names]))
    # Node size counts distinct compounds, never the sum of incident edge weights.
    node_ids = {}
    for e in edges:
        for name in [e["source"], e["target"]]:
            node_ids.setdefault(name, set()).update(e["ids"])
    nodes = [dict(id=name, count=len(ids), ids=sorted(ids)) for name, ids in node_ids.items()]
    panels.append(dict(id="network", title="复方药物靶点共现网络", kind="network",
                       nodes=nodes, edges=edges, source="靶点连线图示意图!A2:D36",
                       note="连线表示同一复方内靶点共现，无方向；位置仅用于排版，不表示生物学距离。节点大小按连线所涉的去重复方数计算。"))
    return dict(id="combo", title="复方药物全景", subtitle="疾病分布 · 地域构成 · 靶点共现",
                period="2021—2026", total=len(records), unit="个复方", records=records,
                metrics=[["收录复方", len(records)], ["国内", sum(r["domestic"] == "国内" for r in records)],
                         ["关联靶点", len(nodes)], ["共现连接", len(edges)]], panels=panels,
                notes=["地区占比以本表收录的 70 个复方为分母：国内 22、境外 48。",
                       "网络依据提供的靶点连线底表，仅覆盖有共现连接的复方；未连线药品仍保留在全部明细中。"])


def cn2(w):
    raw = table(w["原始逐号索引"], 6, 438, 2, 13)
    groups = {}
    for r in raw:
        if r[0]:
            groups.setdefault(r[0], []).append(r)
    headers = [clean(w["原始逐号索引"].cell(5, c).value) for c in range(2, 14)]
    records = []
    for key, rows in groups.items():
        values = ["；".join(dict.fromkeys(clean(r[c]) for r in rows if clean(r[c]))) for c in range(12)]
        records.append(record(key, rows[0][1], zip(headers, values), years=sorted({clean(r[5]) for r in rows})))
    panels = []
    for name, kind in [("01_五年药品构成", "donut"), ("02_省级地区分布", "map"),
                       ("03_年度获批药品数", "stack"), ("04_靶点TOP10", "rank"),
                       ("05_获批企业TOP10", "rank"), ("06_剂型TOP8", "rank"),
                       ("07_审批通道构成", "percent"), ("08_注册分类构成", "percent"),
                       ("09_分组年度同比", "group")]:
        s = w[name]
        data = []
        for row in table(s, 35, 56, 2):
            if row[0] is None:
                break
            data.append(row)
        labels = [clean(c) for c in table(s, 34, 34, 2)[0]]
        while labels and not labels[-1]:
            labels.pop()
        series = [(labels[c], [r[c] for r in data]) for c in range(1, len(labels))]
        if name.startswith("03"):
            # Raw plot columns include total; do not stack total on its components.
            annual = table(w["I_年度明细表"], 6, 10, 2, 7)
            data = annual
            series = [(t, [r[c] for r in annual]) for t, c in
                      [("化学药", 3), ("治疗用生物制品", 4), ("预防用生物制品", 5)]]
        if name.startswith("09"):
            series = [(n, [None if v is None else round(v * 100, 4) for v in vs]) for n, vs in series]
        p = panel(name[:2], clean(s["B2"].value).split("｜")[0], kind, [r[0] for r in data],
                  series, f"{name}!B34:{get_column_letter(s.max_column)}56", note=clean(s["B3"].value))
        if name.startswith("09"):
            p["unit"] = "%"
        if kind in {"rank", "map", "donut"}:
            # Trace IDs from the accompanying detail block, not substring matching.
            drill = {}
            for r in table(s, 59, s.max_row, 2):
                if not r[0]:
                    continue
                label = clean(r[0] if kind == "donut" else r[1])
                ids = set(re.findall(r"\b[BC]\d{3}\b", " ".join(clean(v) for v in r)))
                if ids:
                    drill[label] = sorted(ids)
            p["drill"] = [drill.get(c, []) for c in p["categories"]]
        elif name.startswith("03"):
            p["drill"] = [[r["id"] for r in records if str(c) in r["years"]] for c in p["categories"]]
        panels.append(p)
    return dict(id="cn2", title="中国 2 类药品获批", subtitle="地区格局 · 审批通道 · 企业与靶点",
                period="2021—2025", total=len(records), unit="个药品", records=records,
                metrics=[["五年去重药品", len(records)], ["2025 年获批", 69], ["2025 年同比", "27.8%"],
                         ["化学药", 112]], panels=panels,
                notes=["年度内去重与五年跨年去重口径不同，各年相加不等于 173。",
                       "同一药品可计入多个地区、企业、靶点或剂型；审批标签按原表组合展示。"])


def fda(w, details):
    records = []
    summary = details["疾病领域5年汇总"]
    groups = {}
    for row in table(summary, 2, summary.max_row):
        key = (clean(row[0]), clean(row[1] or row[2]))
        if key in groups:
            raise ValueError(f"重复的 FDA 分类记录 {key}")
        groups[key] = row
    biosimilars = table(details["生物类似药"], 2, 6)
    overview = table(w["FDA审评五年总览"], 2, 6)
    channels = table(w["特殊审评通道"], 2, 6)
    efficiency = table(w["审评效率三项指标"], 2, 6)
    for index, y in enumerate(range(2021, 2026)):
        s = details[f"{y}年新药"]
        headers = [clean(c.value) for c in s[1]]
        rows = [r for r in table(s, 2, s.max_row) if r[0] is not None]
        for i, r in enumerate(rows, 2):
            key = (str(y), clean(r[2] or r[3]))
            group = groups.pop(key, None)
            if not group or [group[j] for j in (2, 3, 5, 8)] != [r[3], r[6], r[7], r[5]]:
                raise ValueError(f"FDA 年表与疾病领域汇总不一致 {key}")
            fields = list(zip(headers, r))
            fields.extend([("细分领域", group[4]), ("剂型（规范）", group[6]), ("给药途径", group[7])])
            records.append(record(f"fda-{y}-{i}", key[1], fields, year=str(y)))
        totals = overview[index]
        counts = [sum(r[j] == "是" for r in rows) for j in range(8, 17)]
        accelerated = sum("是" in r[10:14] for r in rows)
        if (clean(totals[0]) != str(y) or totals[1:4] != [len(rows), sum(r[6] == "肿瘤" for r in rows),
                                                           sum(r[6] == "非肿瘤" for r in rows)]
                or totals[6:9] != [*counts[:2], accelerated]
                or totals[9:11] != biosimilars[index][1:3]
                or channels[index][1:5] != counts[2:6]
                or efficiency[index][1:7:2] != counts[6:]):
            raise ValueError(f"{y} 年 FDA 逐药统计与图表底表不一致")
    if groups:
        raise ValueError(f"FDA 汇总存在未匹配记录 {list(groups)}")
    panels = []
    specs = [("FDA审评五年总览", "stack", 2, 6, 0, [2, 3]),
             ("历年新药批准数量", "bar", 2, 15, 0, [1]),
             ("生物类似药批准", "line", 2, 6, 0, [1, 2]),
             ("同类首创数量与占比", "bar", 2, 6, 0, [1]),
             ("孤儿药数量与占比", "bar", 2, 6, 0, [1]),
             ("特殊审评通道", "group", 2, 6, 0, [1, 2, 3, 4]),
             ("审评效率三项指标", "line", 2, 6, 0, [2, 4, 6]),
             ("剂型构成", "rank", 2, 11, 0, [1]),
             ("给药途径结构", "stack", 2, 5, 0, []),
             ("疾病领域数量TOP10", "rank", 2, 14, 1, [2])]
    for idx, (name, kind, start, end, cat, cols) in enumerate(specs):
        s = w[name]
        rows = table(s, start, end)
        headers = [clean(c.value) for c in s[1]]
        cats = [r[cat] for r in rows]
        series = [(headers[c], [r[c] for r in rows]) for c in cols]
        if name == "给药途径结构":
            cats = list(map(str, range(2021, 2026)))
            series = [(r[0], r[3:8]) for r in rows]
        p = panel(str(idx), name, kind, cats, series, f"{name}!A1:{get_column_letter(s.max_column)}{end}")
        p["unit"] = "%" if name == "审评效率三项指标" else "款"
        p["table"] = dict(headers=headers, rows=rows)
        if idx in {0, 1}:
            p["drill"] = [[r["id"] for r in records if r["year"] == str(c)] for c in cats]
        if idx in {3, 4}:
            p["percentLabels"] = [r[3] for r in rows]
            p["note"] = "柱高为数量；柱上另列占当年新药总量的比例。"
        if kind == "rank":
            order = sorted(range(len(cats)), key=lambda i: -series[0][1][i])
            p["categories"] = [str(cats[i]) for i in order]
            p["series"][0]["values"] = [series[0][1][i] for i in order]
        panels.append(p)
    return dict(id="fda", title="FDA 新药审评五年纵览", subtitle="规模与总量 · 创新成色 · 产品结构",
                period="2021—2025", total=len(records), unit="款新药", records=records,
                metrics=[[label, sum(row[col] for row in overview)] for label, col in
                         [("五年批准新药", 1), ("同类首创", 6), ("孤儿药", 7), ("至少一种加速通道", 8)]],
                coverage_note=f"五年共 {len(records)} 款新药，均可查看逐药明细。",
                panels=panels, notes=["2012—2020 年仅提供年度汇总。",
                    "疾病领域沿用提供的中文归类。审批通道可重叠，不能将各通道数量直接相加作为药品总量。"])


def build(source):
    files = ["2021-2025年获批1类新药数据-v5.xlsx", "2021-2026中国获批上市复方药物-v6.xlsx",
             "2类药品获批截图原生图与数据.xlsx", "FDA审评五年纵览_图表底表-V1.xlsx",
             "FDA_CDER新药审批数据_2021-2025_总表.xlsx"]
    books = [load_workbook(source / name, read_only=True, data_only=True) for name in files]
    try:
        boards = [cn1(books[0]), cn2(books[2]), combo(books[1]), fda(books[3], books[4])]
        for b, name in zip(boards, [files[0], files[2], files[1], files[3]]):
            b["workbook"] = name
        for b in boards:
            for p in b["panels"]:
                p["desktop_span"] = 3 if p["kind"] in {"network", "records"} else 1
        return dict(schema_version=1, snapshot_date="2026-12-10", boards=boards,
                    presentation=dict(desktop_columns=2, wide_columns=3, motion=True,
                                      palette=["#38d3eb", "#ffbc59", "#a18bff", "#40d8ae", "#fa82ae", "#72a9ff",
                                               "#d9de70", "#ec947b", "#63bfa9", "#d6a6ef", "#90b9d5", "#c6a779",
                                               "#edb7cc", "#8ed3d3", "#c3c8e4", "#a2ca83", "#dbbc97"]),
                    sources=[dict(file=n, sha256=sha256((source / n).read_bytes()).hexdigest()) for n in files])
    finally:
        for book in books:
            book.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=ROOT / "assets" / "大屏")
    parser.add_argument("--output", type=Path, default=ROOT / "backend/config/dashboard.json")
    args = parser.parse_args()
    payload = build(args.source)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    temporary = args.output.with_suffix(args.output.suffix + ".tmp")
    temporary.write_text(json.dumps(payload, ensure_ascii=False, separators=(",", ":"), allow_nan=False), encoding="utf-8")
    temporary.replace(args.output)
    print("Dashboard snapshot:", [(b["id"], len(b["records"]), len(b["panels"])) for b in payload["boards"]])


if __name__ == "__main__":
    main()
