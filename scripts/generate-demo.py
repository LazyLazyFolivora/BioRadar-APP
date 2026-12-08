"""Export the packaged offline demo from the supplied mobile Mock contract."""
import json
from http.server import ThreadingHTTPServer
from pathlib import Path
from runpy import run_path
from threading import Thread
from urllib.request import Request, urlopen

root = Path(__file__).resolve().parents[1]
mock = run_path(str(root / "BioRadar-APP接口契约与Mock服务-v1.1(1)/BioRadar-APP接口契约与Mock服务-v1.1/mock_server.py"))


class QuietHandler(mock["MockHandler"]):
    def log_message(self, *_args):
        pass


with ThreadingHTTPServer(("127.0.0.1", 0), QuietHandler) as server:
    Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_port}/api/v1/mobile"

    def get(path, body=None):
        payload = json.dumps(body).encode() if body is not None else None
        request = Request(base + path, payload, {"Content-Type": "application/json"})
        with urlopen(request, timeout=5) as response:
            return json.load(response)["data"]

    try:
        fixtures = {
            "scope": get("/scope/options"),
            "pulse": get("/pulse"),
            "topics": get("/topics"),
            "radar": get("/radar/overview"),
            "radarNation": get("/radar/overview?space_code=CN"),
            "calendar": get("/calendar"),
            "catalog": get("/objects/search")["items"],
            "objects": mock["OBJECTS_DB"],
            "provenance": mock["PROVENANCE_DB"],
            "ask": {
                "region": get("/ask", {"query": "江苏和上海的 ADC 赛道对比"}),
                "product": get("/ask", {"query": "尼莫地平的持有人和生产企业"}),
            },
            "mechanism": get("/mech/evaluate", {"target": "GLP1R", "disease": "MASH", "species": "human"}),
        }
        for answer in fixtures["ask"].values():
            answer.pop("conversation_id", None)
    finally:
        server.shutdown()

destination = root / "app/src/main/assets/fixtures.json"
destination.write_text(json.dumps(fixtures, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
print(destination)
