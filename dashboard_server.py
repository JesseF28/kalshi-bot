"""Serve the Bitcoin research dashboard on this computer."""

from argparse import ArgumentParser
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from mimetypes import guess_type
import os
from pathlib import Path
from urllib.error import URLError
from urllib.parse import parse_qs, quote, unquote, urlsplit

from markdown_it import MarkdownIt

from dashboard.historical_journal import historical_journal
from dashboard.research_data import candles, default_research_root, research_payload
from dashboard.strategy_scorecard import scorecard_payload
from kalshi_connection import check_connection
from kalshi_signal import settlement, snapshot
from paper_book import book_summary


REPO = Path(__file__).resolve().parent
WEB_DIR = REPO / "dashboard" / "web"
STATIC = {"/": "index.html", "/app.js": "app.js", "/charts.js": "charts.js",
          "/replay.js": "replay.js", "/styles.css": "styles.css"}
RESEARCH_FOLDERS = ("reports", "research_notes")
ASSET_TYPES = {".md", ".png", ".json", ".jsonl", ".csv", ".gz", ".py", ".xlsx"}
MARKDOWN = MarkdownIt("commonmark", {"html": False}).enable("table")
POLICY = "default-src 'self'; img-src 'self'; style-src 'self'; script-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"


def configure_windows_account():
    if os.name != "nt":
        return
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment") as settings:
            for name in ("KALSHI_API_KEY_ID", "KALSHI_PRIVATE_KEY_PATH"):
                if not os.environ.get(name):
                    try:
                        value, _ = winreg.QueryValueEx(settings, name)
                        os.environ[name] = os.path.expandvars(value)
                    except FileNotFoundError:
                        pass
    except FileNotFoundError:
        pass


def research_path(workspace, path):
    if not path or path.startswith(("//", "\\")):
        raise FileNotFoundError
    relative = Path(path)
    if relative.is_absolute() or relative.drive or not relative.parts:
        raise FileNotFoundError
    if relative.parts[0] not in RESEARCH_FOLDERS:
        raise FileNotFoundError
    allowed = workspace / relative.parts[0]
    candidate = (workspace / relative).resolve()
    if not candidate.is_relative_to(allowed) or candidate.suffix.lower() not in ASSET_TYPES:
        raise FileNotFoundError
    if not candidate.is_file():
        raise FileNotFoundError
    return candidate


def report_catalog(workspace):
    paths = sorted((workspace / "reports").glob("*.md"))
    paths += sorted((workspace / "research_notes").glob("*/*.md"))
    result = []
    for path in paths:
        relative = path.relative_to(workspace).as_posix()
        try:
            path = research_path(workspace, relative)
        except FileNotFoundError:
            continue
        lines = path.read_text(encoding="utf-8-sig").splitlines()
        heading = next((line[2:].strip() for line in lines if line.startswith("# ")), path.stem)
        result.append({"path": relative, "title": heading, "name": path.stem,
                       "category": "Reports" if relative.startswith("reports/") else "Research notes"})
    return result


def markdown_link(workspace, document, raw):
    raw = unquote(raw)
    if raw.startswith("#"):
        return raw, False
    if raw.startswith(("https://", "http://")):
        return raw, True
    if raw.startswith(("\\", "//")):
        return "", False
    path = Path(raw.split("#", 1)[0])
    if path.drive and not path.is_absolute():
        return "", False
    resolved = (document.parent / path).resolve()
    if not resolved.is_relative_to(workspace):
        return "", False
    relative = resolved.relative_to(workspace).as_posix()
    try:
        research_path(workspace, relative)
    except FileNotFoundError:
        return "", False
    if resolved.suffix.lower() == ".md":
        return f"/#reports/{quote(relative, safe='')}", False
    return f"/research/{quote(relative)}", False


def render_report(workspace, relative):
    document = research_path(workspace, relative)
    if document.suffix.lower() != ".md":
        raise FileNotFoundError
    tokens = MARKDOWN.parse(document.read_text(encoding="utf-8-sig"))
    for token in tokens:
        for child in token.children or []:
            if child.type not in ("image", "link_open"):
                continue
            attribute = "src" if child.type == "image" else "href"
            target, external = markdown_link(workspace, document, child.attrGet(attribute) or "")
            child.attrSet(attribute, "#" if not target or (external and child.type == "image") else target)
            if external and child.type == "link_open":
                child.attrSet("target", "_blank")
                child.attrSet("rel", "noopener noreferrer")
    return MARKDOWN.renderer.render(tokens, MARKDOWN.options, {})


class DashboardHandler(BaseHTTPRequestHandler):
    server_version = "ResearchDashboard"

    def do_GET(self):
        port = self.server.server_port
        if self.headers.get("Host") not in (f"127.0.0.1:{port}", f"localhost:{port}"):
            self.send_error(403)
            return

        url = urlsplit(self.path)
        path = unquote(url.path)
        params = parse_qs(url.query)
        workspace = self.server.research_workspace
        if path.startswith("/api/") and self.headers.get("Sec-Fetch-Site") == "cross-site":
            self.send_json({"error": "Open the local dashboard to use its API."}, status=403)
            return
        try:
            if path in STATIC:
                self.send_file(WEB_DIR / STATIC[path])
            elif path == "/api/research":
                self.send_json(research_payload(workspace))
            elif path == "/api/scorecard":
                run = params.get("run", ["quiet-middle"])[0]
                width = int(params.get("width", ["15"])[0])
                self.send_json(scorecard_payload(workspace, run, width))
            elif path == "/api/reports":
                self.send_json(report_catalog(workspace))
            elif path == "/api/report":
                self.send_json({"html": render_report(workspace, params.get("path", [""])[0])})
            elif path.startswith("/research/"):
                self.send_file(research_path(workspace, path.removeprefix("/research/")))
            elif path == "/api/candles":
                center = datetime.fromisoformat(params.get("at", [""])[0])
                if center.tzinfo is None:
                    raise ValueError("Supply a timezone-aware candle timestamp.")
                self.send_json(candles(workspace, center.astimezone(UTC), hours=3))
            elif path == "/api/live":
                self.send_json(snapshot(include_activity=True))
            elif path == "/api/account-status":
                check_connection("production")
                self.send_json({"status": "Authenticated read verified", "checked_utc": datetime.now(UTC).isoformat()})
            elif path == "/api/paper-book":
                self.send_json(book_summary())
            elif path == "/api/historical-journal":
                self.send_json(historical_journal())
            elif path == "/api/settlement":
                self.send_json(settlement(params.get("ticker", [""])[0]))
            else:
                self.send_json({"error": "This page is unavailable."}, status=404)
        except FileNotFoundError:
            self.send_json({"error": "The requested research file is unavailable."}, status=404)
        except (URLError, TimeoutError):
            self.send_json({"error": "The market data request could not be completed. Try refreshing."}, status=502)
        except (ValueError, KeyError, IndexError) as error:
            message = str(error) if isinstance(error, ValueError) else "The data response was incomplete."
            self.send_json({"error": message}, status=422)

    def send_json(self, output, status=200):
        self.send_content(json.dumps(output, allow_nan=False).encode(), "application/json; charset=utf-8", status)

    def send_file(self, path):
        content_type = guess_type(path.name)[0] or "application/octet-stream"
        if path.suffix == ".md":
            content_type = "text/plain; charset=utf-8"
        self.send_content(path.read_bytes(), content_type)

    def send_content(self, body, content_type, status=200):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Security-Policy", POLICY)
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--research-root", type=Path, default=default_research_root())
    args = parser.parse_args()
    configure_windows_account()
    with ThreadingHTTPServer(("127.0.0.1", args.port), DashboardHandler) as server:
        server.research_workspace = args.research_root.resolve()
        print(f"Local dashboard: http://127.0.0.1:{server.server_port}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
