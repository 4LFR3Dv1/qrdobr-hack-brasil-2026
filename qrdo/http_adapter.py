"""Thin HTTP transport: request validation, status mapping, static assets."""
from http.cookies import CookieError, SimpleCookie
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from secrets import token_urlsafe
from urllib.parse import urlsplit
import json
import sqlite3

from .application import QRdoBR, TTL, safe_token
from .domain import Rejected, need
from .qr_adapter import qr_svg


class Handler(BaseHTTPRequestHandler):
    service: QRdoBR
    assets: Path
    origin: str
    server_version = "QRdoBR"
    STATIC = {"/": ("index.html", "text/html; charset=utf-8"),
              "/credencial": ("index.html", "text/html; charset=utf-8"),
              "/entrada": ("index.html", "text/html; charset=utf-8"),
              "/app.js": ("app.js", "text/javascript; charset=utf-8"),
              "/jsQR.js": ("jsQR.js", "text/javascript; charset=utf-8"),
              "/style.css": ("style.css", "text/css; charset=utf-8"),
              "/marca.svg": ("marca.svg", "image/svg+xml")}

    def log_message(self, fmt, *args):
        # Never log credentials, query strings, or personal information.
        pass

    def output(self, status, body, ctype, cookie=None, replay=False):
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Permissions-Policy", "camera=(self), microphone=()")
        self.send_header("Content-Security-Policy", "default-src 'none'; script-src 'self'; style-src 'self'; font-src 'self'; img-src 'self' blob: data:; connect-src 'self'; media-src 'self' blob:; base-uri 'none'; frame-ancestors 'none'; form-action 'none'")
        if cookie:
            self.send_header("Set-Cookie", cookie)
        if replay:
            self.send_header("Idempotent-Replay", "true")
        self.end_headers()
        self.wfile.write(body)

    def respond(self, body, status=200, cookie=None, replay=False):
        self.output(status, json.dumps(body, ensure_ascii=False).encode(), "application/json; charset=utf-8", cookie, replay)

    def key(self, name="qrdobr_op"):
        jar = SimpleCookie()
        try:
            jar.load(self.headers.get("Cookie", ""))
            value = jar[name].value
            return value if safe_token(value) else ""
        except (KeyError, ValueError, CookieError):
            return ""

    def session_cookie(self, name, value, same_site):
        cookie = f"{name}={value}; HttpOnly; SameSite={same_site}; Path=/; Max-Age={TTL}"
        return cookie + ("; Secure" if self.origin.startswith("https://") else "")

    def incoming(self, path):
        need(self.headers.get_content_type() == "application/json", 415, "Envie JSON.")
        need(self.headers.get("Sec-Fetch-Site") not in ("cross-site", "same-site"), 403, "Origem não autorizada.")
        origin = self.headers.get("Origin")
        allowed = self.origin or f"http://{self.headers.get('Host', '')}"
        need(not origin or origin == allowed, 403, "Origem não autorizada.")
        try:
            size = int(self.headers.get("Content-Length", "0"))
            need(0 < size <= (182000 if path=="/api/operar" else 4096), 400, "Pedido inválido.")
            payload = json.loads(self.rfile.read(size))
        except (UnicodeError, ValueError):
            raise Rejected(400, "Pedido inválido.") from None
        need(isinstance(payload, dict), 400, "Pedido inválido.")
        return payload

    def setup(self):
        super().setup()
        self.connection.settimeout(12)

    def do_GET(self):
        self.handle_route(False)

    def do_POST(self):
        self.handle_route(True)

    def handle_route(self, post):
        try:
            path = urlsplit(self.path).path
            if not post and path in self.STATIC:
                filename, ctype = self.STATIC[path]
                return self.output(200, (self.assets / filename).read_bytes(), ctype)
            if not post and path == "/health":
                self.service.health()
                return self.respond({"ok": True})
            if not post and path == "/api/painel":
                return self.respond(self.service.dashboard(self.key()))
            need(post and path in {"/api/sessao","/api/qr","/api/pedir","/api/entrar","/api/visita","/api/credencial","/api/registrar","/api/operar"}, 404, "Página não encontrada.")
            p = self.incoming(path)
            if path == "/api/qr":
                v = p.get("value")
                need(isinstance(v, str) and len(v) < 460 and v.isascii(), 400, "Link do QR inválido.")
                parsed = urlsplit(v)
                origin = self.origin or f"http://{self.headers.get('Host','')}"
                need(f"{parsed.scheme}://{parsed.netloc}" == origin and parsed.path in {"/entrada","/credencial"}
                     and not parsed.query and safe_token(parsed.fragment), 400, "Link do QR inválido.")
                return self.output(200, qr_svg(v), "image/svg+xml")
            if path == "/api/credencial":
                return self.respond(self.service.get_credential(p.get("code")))
            guest_key = self.key("qrdobr_guest")
            if path == "/api/visita":
                result = self.service.guest_status(p.get("context"), guest_key)
                cookie = self.session_cookie("qrdobr_guest", token_urlsafe(32), "Lax") if not guest_key else None
                return self.respond(result, cookie=cookie)
            key = self.key()
            if path == "/api/sessao":
                payload, status, new_key = self.service.start_demo(key)
                cookie = None
                if new_key:
                    cookie = self.session_cookie("qrdobr_op", new_key, "Strict")
                return self.respond(payload, status, cookie)
            if path == "/api/operar" and p.get("action") == "inspect":
                return self.respond(self.service.inspect(key, p.get("kind"), p.get("code")))
            payload, status, replay = self.service.command(path, p, key, self.headers.get("Idempotency-Key"), guest_key)
            return self.respond(payload, status, replay=replay)
        except Rejected as e:
            self.respond({"error": e.error, "code": e.code}, e.status)
        except (ConnectionError, TimeoutError):
            return
        except sqlite3.OperationalError:
            self.respond({"error": "Banco temporariamente indisponível. Tente novamente."}, 503)
        except (TypeError, ValueError):
            self.respond({"error": "Pedido inválido."}, 400)
