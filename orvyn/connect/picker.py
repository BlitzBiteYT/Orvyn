"""One-time local selection. Tokens and provider URLs never reach the page."""

import html
import secrets
import time
from http.server import BaseHTTPRequestHandler, HTTPServer

from ..store import require


def select(choices, more, announce=print):
    path = "/" + secrets.token_urlsafe(32)
    options = {
        str(i): html.escape(f"{name} · {res}")
        for i, (name, res, _) in enumerate(choices, 1)
    }
    if more:
        options["n"] = "Request next page in terminal"
    options["cancel"] = "Cancel"
    selected = []
    page = """<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Orvyn · Select access</title>
    <style>body{margin:3vh auto;max-width:42rem;padding:1rem;font:1rem system-ui}button{text-align:left;width:100%;padding:1rem;margin:.25rem 0;overflow-wrap:anywhere;font:inherit}</style>
    <h1>Choose one resource</h1><p>Check the name and ID. Selecting a resource creates a connection with all tools disabled.</p><form method="post">"""
    page += (
        "".join(
            f'<button name="choice" value="{value}"><bdi>{name}</bdi></button>'
            for value, name in options.items()
        )
        + "</form>"
    )

    class Handler(BaseHTTPRequestHandler):
        def setup(self):
            super().setup()
            self.connection.settimeout(2)

        def log_message(self, *args):
            pass

        def reply(self, code, text):
            self.send_response(code)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header(
                "Content-Security-Policy",
                "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'",
            )
            self.send_header("Cache-Control", "no-store")
            self.send_header("Referrer-Policy", "no-referrer")
            self.end_headers()
            self.wfile.write(text.encode())

        def valid(self):
            return self.headers.get("Host") == host and secrets.compare_digest(
                self.path.encode(), path.encode()
            )

        def do_GET(self):
            if self.valid():
                self.reply(200, page)
            else:
                self.reply(404, "Unavailable")

        def do_POST(self):
            size = self.headers.get("Content-Length", "")
            if (
                self.valid()
                and self.headers.get("Origin") == "http://" + host
                and size.isascii()
                and size.isdecimal()
                and len(size) <= 2
                and int(size) <= 16
            ):
                raw = self.rfile.read(int(size))
                for value in options:
                    if raw == ("choice=" + value).encode():
                        selected.append(value)
                        self.reply(
                            200, "Return to the Orvyn terminal to check the result."
                        )
                        return
            self.reply(400, "Invalid selection")

    with HTTPServer(("127.0.0.1", 0), Handler) as server:
        host = f"127.0.0.1:{server.server_port}"
        server.timeout = 1
        until = time.monotonic() + 180
        announce("http://" + host + path)
        while not selected and time.monotonic() < until:
            server.handle_request()
    require(selected and selected[0] != "cancel", "Selection expired or cancelled.")
    return selected[0]
