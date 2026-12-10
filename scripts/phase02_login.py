"""Acquire a short-lived local Keycloak access token through browser login and PKCE."""
import base64
import hashlib
from http.server import BaseHTTPRequestHandler, HTTPServer
import secrets
import sys
from time import monotonic
from urllib.parse import parse_qs, urlencode, urlsplit

import httpx

ISSUER = "http://127.0.0.1:8081/realms/hospital-demo"
REDIRECT = "http://127.0.0.1:8765/callback"
CLIENT = "hospital-staff"


def main():
    state = secrets.token_urlsafe(32)
    verifier = secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
    result = {}

    class Callback(BaseHTTPRequestHandler):
        def log_message(self, *_args):
            pass

        def do_GET(self):
            url = urlsplit(self.path)
            data = parse_qs(url.query)
            if url.path != "/callback" or data.get("state") != [state] or len(data.get("code", [])) != 1:
                self.send_error(400, "Invalid login callback")
                return
            result["code"] = data["code"][0]
            self.send_response(200)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.end_headers()
            self.wfile.write(b"Local login received. Return to the terminal.")

    with HTTPServer(("127.0.0.1", 8765), Callback) as server:
        server.timeout = 1
        params = urlencode({
            "client_id": CLIENT, "response_type": "code", "scope": "openid",
            "redirect_uri": REDIRECT, "state": state, "code_challenge": challenge,
            "code_challenge_method": "S256", "prompt": "login",
        })
        print(f"Open in a browser: {ISSUER}/protocol/openid-connect/auth?{params}", file=sys.stderr)
        deadline = monotonic() + 180
        while "code" not in result and monotonic() < deadline:
            server.handle_request()
    if "code" not in result:
        raise SystemExit("Local login timed out")
    try:
        with httpx.Client(timeout=5, trust_env=False, follow_redirects=False) as client:
            response = client.post(f"{ISSUER}/protocol/openid-connect/token", data={
                "grant_type": "authorization_code", "client_id": CLIENT,
                "code": result["code"], "redirect_uri": REDIRECT, "code_verifier": verifier,
            })
            response.raise_for_status()
            print(response.json()["access_token"])
    except (httpx.HTTPError, ValueError, KeyError):
        raise SystemExit("Could not exchange the local login code") from None


if __name__ == "__main__":
    main()
