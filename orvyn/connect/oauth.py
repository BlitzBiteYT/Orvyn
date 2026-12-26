"""One-use local desktop authorization, with a loopback redirect and PKCE."""

import base64
import hashlib
import secrets
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlencode, urlsplit

from ..access import private_prompt
from ..store import require
from .adapters import request


def authorize(provider, client, port):
    require(
        provider in ("github", "drive") and 1024 <= port <= 65535,
        "Choose GitHub or Drive and an unprivileged loopback port.",
    )
    github = provider == "github"
    host = "github.com" if github else "oauth2.googleapis.com"
    url = (
        "https://github.com/login/oauth/authorize"
        if github
        else "https://accounts.google.com/o/oauth2/v2/auth"
    )
    redirect = f"http://127.0.0.1:{port}/callback"
    state = secrets.token_urlsafe(32)
    verifier = secrets.token_urlsafe(64)
    challenge = (
        base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest())
        .rstrip(b"=")
        .decode()
    )
    params = {
        "client_id": client,
        "redirect_uri": redirect,
        "state": state,
        "response_type": "code",
        "code_challenge": challenge,
        "code_challenge_method": "S256",
    }
    if not github:
        params["scope"] = "https://www.googleapis.com/auth/drive.readonly"
    result = []

    class Callback(BaseHTTPRequestHandler):
        def setup(self):
            super().setup()
            self.connection.settimeout(5)

        def log_message(self, *a):
            pass

        def do_GET(self):
            path = urlsplit(self.path)
            q = parse_qs(path.query)
            if (
                self.headers.get("Host") != f"127.0.0.1:{port}"
                or path.path != "/callback"
                or q.get("state") != [state]
                or len(q.get("code", [])) != 1
            ):
                self.send_error(403)
                return
            result.append(q["code"][0])
            self.send_response(200)
            self.send_header("Cache-Control", "no-store")
            self.send_header("Referrer-Policy", "no-referrer")
            self.end_headers()
            self.wfile.write(b"Return to Orvyn to verify your account. Close this tab.")

    with HTTPServer(("127.0.0.1", port), Callback) as server:
        server.timeout = 1
        print(
            (
                "GitHub app installation permissions apply."
                if github
                else "Google grants Drive-wide reads. Orvyn restricts calls to your selected file."
            )
            + " Open locally:\n"
            + url
            + "?"
            + urlencode(params),
            flush=True,
        )
        deadline = time.monotonic() + 180
        while not result and time.monotonic() < deadline:
            server.handle_request()
        require(result and time.monotonic() < deadline, "Authorization expired.")
    form = {
        "client_id": client,
        "code": result[0],
        "code_verifier": verifier,
        "redirect_uri": redirect,
        "grant_type": "authorization_code",
    }
    secret = private_prompt(
        "Provider client secret if required (empty for public clients): "
    )
    if secret:
        form["client_secret"] = secret
    data = request(
        host,
        "/login/oauth/access_token" if github else "/token",
        payload=form,
        form=True,
    )
    require(data.get("access_token"), "Consent failed. Check your app registration.")
    value = {"token": data["access_token"]}
    if "expires_in" in data:
        value["expires"] = time.time() + int(data["expires_in"])
    return value
