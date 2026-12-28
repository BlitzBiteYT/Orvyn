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
        params["access_type"] = "offline"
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
    granted = data.get("scope", "")
    if not github:
        require(
            set(granted.split()) == {params["scope"]},
            "Expected only the requested Drive read scope.",
        )
    value = {"token": data["access_token"], "scope": granted}
    if data.get("refresh_token"):
        value.update(
            client_id=client, client_secret=secret, refresh_token=data["refresh_token"]
        )
    if "expires_in" in data:
        value["expires"] = time.time() + int(data["expires_in"])
    return value


def refresh(db, row):
    """Serialize rotating refresh tokens across processes without holding a DB writer."""
    import fcntl
    import os

    from ..store import config, home, write
    from . import adapters, service

    lease = config(db)["lease"]
    version = row["version"]
    lock = home() / ("refresh-" + hashlib.sha256(version.encode()).hexdigest())
    with os.fdopen(
        os.open(lock, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600), "r+b"
    ) as stream:
        fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        adapters.online(db)
        service.guard(db)
        current = service.connection(db, row["alias"])
        require(current["version"] == version, "Connection changed.")
        old = adapters.unlock(db, current)
        if old["expires"] > time.time() + 60:
            return old["token"]
        provider = row["provider"]
        require(
            provider in ("github", "drive") and old.get("refresh_token"),
            "Sign in again.",
        )
        github = provider == "github"
        payload = {
            k: old[k]
            for k in ("client_id", "client_secret", "refresh_token")
            if old.get(k)
        }
        payload["grant_type"] = "refresh_token"
        result = request(
            "github.com" if github else "oauth2.googleapis.com",
            "/login/oauth/access_token" if github else "/token",
            payload=payload,
            form=True,
        )
        scope = result.get("scope", old.get("scope", ""))
        require(
            set(scope.replace(",", " ").split())
            == set(old.get("scope", "").replace(",", " ").split()),
            "OAuth permissions changed. Sign in again.",
        )
        new = dict(
            old,
            token=result["access_token"],
            expires=time.time() + int(result["expires_in"]),
            refresh_token=result.get("refresh_token", old["refresh_token"]),
        )
        require(
            new["expires"] > time.time() + 60
            and adapters.identify(provider, row["resource"], new["token"])
            == row["identity"],
            "Account changed. Sign in again.",
        )
        ref = adapters.seal(db, current, new)
        try:
            with write(db, lease=lease):
                service.guard(db)
                require(
                    db.execute(
                        "UPDATE cx_accounts SET credential=?,verified=? WHERE alias=? AND version=? AND credential=?",
                        (
                            ref,
                            service.now(),
                            row["alias"],
                            version,
                            current["credential"],
                        ),
                    ).rowcount,
                    "Connection revoked.",
                )
                service.log(db, "refreshed", row["alias"])
        except BaseException:
            adapters.forget(ref)
            raise
        adapters.forget(current["credential"])
        return new["token"]
