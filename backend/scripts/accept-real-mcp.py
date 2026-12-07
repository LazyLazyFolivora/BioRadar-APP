"""Exercise the running App/admin APIs with real MCP/model. No verifier calls."""

import argparse
import json
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
STATE = ROOT / "artifacts/real-mcp-usable.json"
BASE = "http://127.0.0.1:18765"
PROMPT = (
    "请依据 MCP 数据，简要介绍 NCT07939685 的研究目的、干预方案和目标人群，说明哪些是研究计划。仅限该试验。"
)


def login(client, admin=False):
    path = ROOT / (".local-admin-access.txt" if admin else ".local-access.txt")
    lines = path.read_text("utf-8").splitlines()
    values = {
        "username": next(x.removeprefix("用户名 ") for x in lines if x.startswith("用户名 ")),
        "password": next(x.removeprefix("密码 ") for x in lines if x.startswith("密码 ")),
    }
    prefix = "/api/v1/admin" if admin else "/api/v1/mobile"
    response = client.post(prefix + "/auth/login", json=values)
    response.raise_for_status()
    return {"Authorization": "Bearer " + response.json()["data"]["access_token" if admin else "token"]}


def data(response):
    response.raise_for_status()
    return response.json()["data"]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("stage", choices=["start", "poll", "finish", "retry-platform"])
    parser.add_argument("--run", default="trusted-mcp-1")
    args = parser.parse_args()
    state = json.loads(STATE.read_text("utf-8")) if STATE.exists() else {}
    with httpx.Client(base_url=BASE, timeout=30) as client:
        mobile, admin = login(client), login(client, True)
        if args.stage == "retry-platform":
            state.setdefault("previous_platform_briefs", []).append(state["jobs"]["platform_brief"])
            job = data(
                client.post(
                    "/api/v1/admin/presets/mcp-acceptance/runs",
                    headers={**admin, "Idempotency-Key": args.run + "-repair-platform"},
                )
            )
            state["jobs"]["platform_brief"] = {"id": job["job_id"], "status": job["status"]}
        elif args.stage == "start":
            config = data(client.get("/api/v1/admin/configuration", headers=admin))
            doc = config["document"]
            doc["policy"].pop("require_verified_platform", None)
            presets = [p for p in doc["presets"] if p["key"] != "mcp-acceptance"]
            presets.append(
                {
                    "key": "mcp-acceptance",
                    "kind": "brief",
                    "title": "MCP 实际联调：临床试验",
                    "prompt": PROMPT,
                    "skill_id": "clinical",
                    "scope": {"trial": "NCT07939685"},
                    "interval_minutes": 1440,
                    "enabled": False,
                    "publication_mode": "manual",
                }
            )
            doc["presets"] = presets
            data(
                client.put(
                    "/api/v1/admin/configuration",
                    headers=admin,
                    json={"expected_revision": config["revision"], "document": doc},
                )
            )
            state = {"run": args.run, "jobs": {}}
            for name, path, headers, body in [
                ("platform_brief", "/api/v1/admin/presets/mcp-acceptance/runs", admin, None),
                ("private_brief", "/api/v1/mobile/articles/generate", mobile, {"prompt": PROMPT}),
                ("compile", "/api/v1/mobile/topics/mcp-compile", mobile, {"prompt": PROMPT}),
            ]:
                job = data(
                    client.post(
                        path, headers={**headers, "Idempotency-Key": args.run + "-" + name}, json=body
                    )
                )
                state["jobs"][name] = {"id": job["job_id"], "status": job["status"]}
        else:
            for name, item in list(state["jobs"].items()):
                prefix, headers = (
                    ("/api/v1/admin", admin) if name == "platform_brief" else ("/api/v1/mobile", mobile)
                )
                job = data(client.get(prefix + "/jobs/" + item["id"], headers=headers))
                item.update(status=job["status"], error=job["error_code"], result_id=job["result_id"])
                if job["status"] in {"succeeded", "failed"}:
                    (ROOT / f"artifacts/real-mcp-{name}.json").write_text(
                        json.dumps(job, ensure_ascii=False, indent=2), "utf-8"
                    )
                    assert all(
                        t["tool"] != "verify_run" for t in job["result"].get("query", {}).get("trace", [])
                    )
                if name == "compile" and job["status"] == "succeeded" and "topic_id" not in state:
                    topic = data(
                        client.post(
                            "/api/v1/mobile/topics/mcp-create",
                            headers=mobile,
                            json={
                                "recipe_id": item["id"],
                                "topic_name": "NCT07939685 · 真实 MCP 专题",
                                "pin_to_home": True,
                            },
                        )
                    )
                    state["topic_id"] = topic["topic"]["topic_id"]
                    report = data(
                        client.post(
                            f"/api/v1/mobile/topics/{state['topic_id']}/runs",
                            headers={**mobile, "Idempotency-Key": state["run"] + "-report"},
                        )
                    )
                    state["jobs"]["report"] = {"id": report["job_id"], "status": report["status"]}
            if args.stage == "finish":
                assert len(state["jobs"]) == 4 and all(
                    j["status"] == "succeeded" for j in state["jobs"].values()
                ), state["jobs"]
                article_id = state["jobs"]["platform_brief"]["result_id"]
                article = data(client.get("/api/v1/admin/contents/" + article_id, headers=admin))
                assert not article["is_demo"] and article["citations"]
                if article["status"] == "draft":
                    assert (
                        client.get("/api/v1/mobile/articles/" + article_id, headers=mobile).status_code == 404
                    )
                    data(
                        client.post(
                            f"/api/v1/admin/contents/{article_id}/moderation",
                            headers=admin,
                            json={
                                "action": "publish",
                                "expected_revision": article["moderation_revision"],
                                "reason": "真实 MCP 链路验收：材料、引用及生成内容核对完成",
                            },
                        )
                    )
                published = data(client.get("/api/v1/mobile/articles/" + article_id, headers=mobile))
                assert published["citations"] and not published["is_demo"]
                feed = data(client.get("/api/v1/mobile/feed", headers=mobile))
                assert article_id in {row["id"] for row in feed["items"]}
                for name, path in [("private_brief", "articles"), ("report", "reports")]:
                    content = data(
                        client.get(
                            f"/api/v1/mobile/{path}/{state['jobs'][name]['result_id']}", headers=mobile
                        )
                    )
                    assert content["citations"] and not content["is_demo"]
                state["api_acceptance_passed"] = True
        STATE.write_text(json.dumps(state, ensure_ascii=False, indent=2), "utf-8")
        print(json.dumps(state, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
