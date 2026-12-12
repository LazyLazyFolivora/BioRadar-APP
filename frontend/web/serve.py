"""Serve the web frontend and forward requests to the shared mobile gateway."""

import argparse
import http.client
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlsplit


API_PREFIX = "/api/v1/mobile/"
STATIC_ROOT = Path(__file__).resolve().parent
REQUEST_HEADERS = ("Accept", "Authorization", "Content-Type", "Idempotency-Key", "Range",
                   "If-Range", "If-None-Match", "X-Client-Version")
RESPONSE_HEADERS = ("Cache-Control", "Content-Disposition", "Content-Length", "Content-Range",
                    "Content-Type", "Accept-Ranges", "ETag", "Last-Modified", "WWW-Authenticate")


def gateway_address(value, *, allow_insecure=False):
    endpoint = urlsplit(value)
    loopback = endpoint.hostname in {"127.0.0.1", "localhost", "::1"}
    if (not endpoint.hostname or endpoint.username is not None or endpoint.password is not None
            or endpoint.query or endpoint.fragment or endpoint.path not in {"", "/"}
            or not (endpoint.scheme == "https" or endpoint.scheme == "http" and (loopback or allow_insecure))):
        raise argparse.ArgumentTypeError("Use an HTTPS gateway origin or a local loopback HTTP origin.")
    return endpoint


def handler_for(gateway):
    class Handler(SimpleHTTPRequestHandler):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, directory=STATIC_ROOT, **kwargs)

        def do_GET(self):
            if self.path.startswith(API_PREFIX):
                self.forward()
            else:
                super().do_GET()

        def do_HEAD(self):
            if self.path.startswith(API_PREFIX):
                self.forward()
            else:
                super().do_HEAD()

        def do_POST(self):
            if not self.path.startswith(API_PREFIX):
                self.send_error(404)
                return
            self.forward()

        def send_head(self):
            parts = unquote(urlsplit(self.path).path).replace("\\", "/").split("/")
            if any(part.startswith(".") for part in parts):
                self.send_error(404)
                return None
            return super().send_head()

        def list_directory(self, path):
            self.send_error(404)
            return None

        def forward(self):
            path = unquote(urlsplit(self.path).path)
            if "\\" in path or any(part in {".", ".."} for part in path.split("/")):
                self.send_error(400)
                return
            try:
                length = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                self.send_error(400)
                return
            if not 0 <= length <= 2 * 1024 * 1024:
                self.send_error(413)
                return
            body = self.rfile.read(length) if length else None
            headers = {name: self.headers[name] for name in REQUEST_HEADERS if name in self.headers}
            connection_type = http.client.HTTPSConnection if gateway.scheme == "https" else http.client.HTTPConnection
            connection = connection_type(gateway.hostname, gateway.port, timeout=60)
            try:
                connection.request(self.command, self.path, body=body, headers=headers)
                response = connection.getresponse()
            except (OSError, http.client.HTTPException, ValueError):
                connection.close()
                self.send_error(502, "Mobile gateway unavailable")
                return
            try:
                self.send_response(response.status)
                for name in RESPONSE_HEADERS:
                    value = response.getheader(name)
                    if value is not None:
                        self.send_header(name, value)
                self.end_headers()
                if self.command != "HEAD":
                    while chunk := response.read(65536):
                        self.wfile.write(chunk)
            except (OSError, http.client.HTTPException):
                self.close_connection = True
            finally:
                connection.close()

    return Handler


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--gateway", default="http://127.0.0.1:18765")
    parser.add_argument("--allow-insecure-gateway", action="store_true",
                        help="Allow a remote HTTP gateway for local testing.")
    parser.add_argument("--port", type=int, default=8081)
    args = parser.parse_args()
    try:
        gateway = gateway_address(args.gateway, allow_insecure=args.allow_insecure_gateway)
    except (argparse.ArgumentTypeError, ValueError) as error:
        parser.error(str(error))
    with ThreadingHTTPServer(("127.0.0.1", args.port), handler_for(gateway)) as server:
        print(f"BioRadar Web: http://127.0.0.1:{server.server_port}", flush=True)
        server.serve_forever()


if __name__ == "__main__":
    main()
