"""A small web server only this PC can reach. A website can't drive it: every request needs this run's secret token."""
from __future__ import annotations

import hmac
import json
import secrets
import select
import socket
import socketserver
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from auditor.download import COMPANIES
from auditor.edgar import CONFIG, save_contact

from . import ai
from .job import Job, Problem, company_list, contact, message, search
from .store import Store

STATIC = Path(__file__).parent / "static"
FILES = {"/": ("index.html", "text/html"), "/app.css": ("app.css", "text/css"), "/app.js": ("app.js", "text/javascript"),
         "/icon.svg": ("icon.svg", "image/svg+xml")}
HEADERS = {
    "Content-Security-Policy": "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'; connect-src 'self'; "
                               "base-uri 'none'; form-action 'none'; frame-ancestors 'none'",
    "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer", "Cache-Control": "no-store",
    "Cross-Origin-Resource-Policy": "same-origin", "Cross-Origin-Opener-Policy": "same-origin"}
LONGEST_BODY = 2000
CLOSE_AFTER, OPEN_WITHIN = 5, 120  # seconds: a reload reconnects well inside the first


class Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = False  # on Windows, reuse would let another program take over the port

    def __init__(self, offline: bool = False, config: Path = CONFIG, session=None, model=ai.model, store: Path | None = None):
        self.store, self.companies = Store(store), []
        self.offline, self.config, self.session, self.model = offline, config, session, model
        self.token = secrets.token_urlsafe(32)
        self.job: Job | None = None
        self.lock = threading.Lock()
        self.windows, self.last_closed, self.started = 0, None, time.monotonic()
        self.ending = False
        super().__init__(("127.0.0.1", 0), Handler)

    def handle_error(self, request, client_address):
        """A window closed halfway through an answer is normal, and a printed error could hold what was sent."""

    def server_bind(self):
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        socketserver.TCPServer.server_bind(self)  # skips the usual name lookup, which can be slow
        self.server_name, self.server_port = self.server_address[:2]

    @property
    def host(self) -> str:
        return f"127.0.0.1:{self.server_port}"

    @property
    def address(self) -> str:
        """The token is after the #, a part browsers never send, so it isn't in any request or log."""
        return f"http://{self.host}/#t={self.token}"

    def window(self, change: int) -> None:
        with self.lock:
            self.windows += change
            if change < 0:
                self.last_closed = time.monotonic()

    def abandoned(self) -> bool:
        """True a few seconds after the last window closed, or if no window ever opened."""
        with self.lock:
            if self.windows:
                return False
            if self.last_closed is None:
                return time.monotonic() - self.started > OPEN_WITHIN
            return time.monotonic() - self.last_closed > CLOSE_AFTER

    def end(self) -> None:
        self.ending = True
        if self.job:
            self.job.stopped = True
        self.shutdown()

    def end_with_window(self) -> None:
        def watch():
            while not self.abandoned():
                time.sleep(0.5)
            self.end()

        threading.Thread(target=watch, daemon=True).start()

    def find(self, text: str) -> list[dict]:
        """Companies whose name or ticker fits. Without the SEC's list there are no suggestions, and typing a ticker still works."""
        try:
            with Job.turn:
                self.companies = self.companies or company_list(self.config, self.offline, self.session)
            return search(self.companies, text)
        except Exception:
            return []

    def new_job(self, ticker: str) -> Job:
        with self.lock:
            if self.job:
                self.job.stopped = True
            self.job = Job(ticker, self.config, self.offline, self.session, self.model, self.store.add)
        return self.job.start()


class Handler(BaseHTTPRequestHandler):
    server: Server
    timeout = 30

    def log_message(self, *args):
        """Nothing is logged: a request can hold the contact email."""

    def version_string(self):
        return "AI Auditor"

    def reply(self, status: int, body, kind: str = "application/json") -> None:
        data = json.dumps(body).encode() if kind == "application/json" else body
        self.send_response(status)
        self.send_header("Content-Type", f"{kind}; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        for name, value in HEADERS.items():
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(data)

    def refuse(self, status: int, text: str) -> None:
        self.reply(status, {"error": {"code": "refused", "title": "Request refused", "text": text}})

    def allowed(self) -> bool:
        """The address must be this server's own, which stops a website that points its name at this PC."""
        origins = self.headers.get_all("Origin") or []
        return self.headers.get_all("Host") == [self.server.host] and all(o == f"http://{self.server.host}" for o in origins)

    def has_token(self) -> bool:
        return hmac.compare_digest((self.headers.get("X-Token") or "").encode(), self.server.token.encode())

    def do_GET(self):
        path = urlsplit(self.path).path
        if not self.allowed():
            return self.refuse(403, "It didn't come from this app.")
        if path in FILES:
            name, kind = FILES[path]
            data = (STATIC / name).read_bytes()
            if name == "index.html":  # the right colors from the first moment, without a flash
                data = data.replace(b'data-theme="dark"', f'data-theme="{self.server.store.theme}"'.encode())
            return self.reply(200, data, kind)
        if not self.has_token():
            return self.refuse(403, "The app's token is missing or wrong.")
        job = self.server.job
        if path == "/api/state":
            return self.reply(200, self.state())
        if path == "/api/search":
            text = parse_qs(urlsplit(self.path).query).get("q", [""])[0]
            return self.reply(200, {"found": self.server.find(text[:60])})
        if path == "/api/window":
            return self.stay_open()
        if path == "/api/job" and job:
            return self.reply(200, job.status())
        if path == "/api/report" and job and job.html:
            return self.reply(200, {"id": job.id, "html": job.html})
        self.refuse(404, "There's nothing at that address.")

    def do_POST(self):
        body = self.body()  # read before answering, so a refusal always reaches the sender
        if not self.allowed():
            return self.refuse(403, "It didn't come from this app.")
        if not self.has_token():
            return self.refuse(403, "The app's token is missing or wrong.")
        if body is None:
            return self.refuse(400, "The request couldn't be read.")
        path = urlsplit(self.path).path
        if path == "/api/report":
            return self.reply(200, self.server.new_job(str(body.get("ticker", ""))[:20]).status())
        if path == "/api/contact" and not self.server.offline:
            email = str(body.get("email", ""))
            if email.isascii() and save_contact(email, self.server.config):  # the SEC's request header takes plain letters only
                return self.reply(200, {"saved": True})
            return self.refuse(400, "That doesn't look like an email address. Try again.")
        if path == "/api/theme":
            if self.server.store.set_theme(body.get("theme")):
                return self.reply(200, {"saved": True})
            return self.refuse(400, "There's no such theme.")
        if path == "/api/forget":
            self.server.store.clear()
            return self.reply(200, {"recent": []})
        if path == "/api/ai" and self.server.job:
            self.server.job.start_ai()
            return self.reply(200, self.server.job.status())
        self.refuse(404, "There's nothing at that address.")

    def body(self) -> dict | None:
        try:
            size = int(self.headers.get("Content-Length") or "")
            if self.headers.get_content_type() != "application/json" or not 0 < size <= LONGEST_BODY:
                return None
            found = json.loads(self.rfile.read(size))
            return found if isinstance(found, dict) else None
        except (ValueError, RecursionError):
            return None

    def state(self) -> dict:
        """Says whether a contact is saved, never what it is."""
        needs = False
        if not self.server.offline:
            try:
                contact(self.server.config)
            except Problem:
                needs = True
        return {"offline": self.server.offline, "needs_contact": needs, "contact_message": message("contact"),
                "saved": COMPANIES, "recent": self.server.store.recent}

    def stay_open(self) -> None:
        """The page keeps this one request open. When it ends, the window is gone."""
        self.send_response(200)
        self.send_header("Content-Type", "text/plain")
        for name, value in HEADERS.items():
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(b"open\n")
        self.server.window(1)
        try:
            while not self.server.ending and not select.select([self.connection], [], [], 1)[0]:
                pass
        except OSError:
            pass
        finally:
            self.server.window(-1)
