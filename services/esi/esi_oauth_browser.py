"""ESI OAuth PKCE 辅助与本地回环回调 HTTP 服务（自 esi_oauth_tokens.py 拆分）。"""

from __future__ import annotations

import base64
import hashlib
import secrets
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlparse


def _pkce_pair() -> tuple[str, str]:
    """生成 PKCE verifier 与 SHA-256 S256 challenge。"""
    verifier = base64.urlsafe_b64encode(secrets.token_bytes(32)).decode().rstrip("=")
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
    return verifier, challenge


class _CallbackServer(HTTPServer):
    """一次性接收 ESI OAuth 浏览器回调的本地 HTTP 服务。"""

    timeout = 0.5
    allow_reuse_address = True
    pending: dict[str, str] | None = None


class _CallbackHandler(BaseHTTPRequestHandler):
    """校验 state 参数并捕获授权码回调的请求处理器。"""

    server: _CallbackServer
    timeout = 5.0

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        params = {k: v[0] for k, v in parse_qs(parsed.query).items()}
        if parsed.path != "/callback" or not (params.get("code") or params.get("error")):
            self.send_error(404)
            return
        expected_state = getattr(self.server, "expected_state", None)
        got_state = params.get("state") or ""
        if expected_state and not secrets.compare_digest(got_state, str(expected_state)):
            self.send_error(400, "invalid state")
            return
        self.server.pending = params
        from services.infra.ui_text import is_english

        if is_english():
            html = (
                "<!doctype html><html lang='en'><head><meta charset='utf-8'>"
                "<title>Authorization Received</title></head>"
                "<body style='font-family:sans-serif;padding:2rem;line-height:1.6'>"
                "<h2 style='margin:0 0 .5rem'>Authorization Received</h2>"
                "<p style='margin:0'>Exchanging token and syncing character skills in the assistant. "
                "Please return to the app to check progress; you may close this window.</p>"
                "</body></html>"
            )
        else:
            html = (
                "<!doctype html><html lang='zh-CN'><head><meta charset='utf-8'>"
                "<title>已收到授权回调</title></head>"
                "<body style='font-family:sans-serif;padding:2rem;line-height:1.6'>"
                "<h2 style='margin:0 0 .5rem'>已收到授权回调</h2>"
                "<p style='margin:0'>正在助手内换取令牌并同步角色技能，请返回软件查看进度；此窗口可随时关闭。</p>"
                "</body></html>"
            )
        body = html.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args: object) -> None:
        return


__all__ = ["_CallbackHandler", "_CallbackServer", "_pkce_pair"]
