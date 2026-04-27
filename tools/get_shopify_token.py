"""One-shot Shopify OAuth helper — get a ``shpat_`` Admin API access token.

Two modes
=========
1. **Local server (default)** — runs a tiny HTTP server on
   ``http://localhost:8765/cb`` to receive the OAuth redirect cleanly.
   Requires ``http://localhost:8765/cb`` to be in the app's
   "Allowed redirection URLs".

2. **Manual paste** (``--manual``) — uses ``https://example.com/cb`` as the
   redirect URI. The browser will land on a 404-style page; you copy the
   ``code=...`` value from the URL bar and paste it back into the script.
   Requires ``https://example.com/cb`` to be in the allowed list (Shopify's
   default test redirect, often already whitelisted).

Usage
=====
    python tools/get_shopify_token.py            # local server mode
    python tools/get_shopify_token.py --manual   # paste-code mode

In either mode the script prints your ``shpat_`` access token at the end.
Paste it straight into GitHub Secrets as ``STORE1_TOKEN``. Don't commit it,
don't post it in chat.
"""
from __future__ import annotations

import getpass
import http.server
import json
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import webbrowser

PORT = 8765
REDIRECT_URI = f"http://localhost:{PORT}/cb"
SCOPES = "read_products,write_products,read_inventory,write_inventory,read_locations"

# Mutable holder for the captured callback. Populated by the request handler.
_state: dict = {"code": None, "error": None, "shop": None}


class _CallbackHandler(http.server.BaseHTTPRequestHandler):
    def do_GET(self) -> None:  # noqa: N802 — stdlib name
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path != "/cb":
            self.send_response(404)
            self.end_headers()
            return

        params = urllib.parse.parse_qs(parsed.query)
        if "error" in params:
            _state["error"] = params["error"][0]
        elif "code" in params:
            _state["code"] = params["code"][0]
            _state["shop"] = (params.get("shop") or [None])[0]

        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        if _state["code"]:
            self.wfile.write(
                b"<html><body style='font-family:system-ui;text-align:center;padding:60px'>"
                b"<h2>Got it &check;</h2>"
                b"<p>You can close this tab. Check the script's terminal for your token.</p>"
                b"</body></html>"
            )
        else:
            msg = (_state.get("error") or "no code in callback").encode("utf-8")
            self.wfile.write(
                b"<html><body style='font-family:system-ui;text-align:center;padding:60px'>"
                b"<h2 style='color:#c00'>Error</h2><p>" + msg + b"</p></body></html>"
            )

    def log_message(self, *args, **kwargs):
        # Silence the default access log; we print our own progress.
        return


def _prompt_inputs() -> tuple[str, str, str]:
    print("=" * 64)
    print("  Shopify OAuth → Admin API access token helper")
    print("=" * 64)
    print()

    shop = input("Store handle (e.g. dev-1231235234234294): ").strip()
    if not shop:
        sys.exit("Store handle is required.")
    if "." in shop or "/" in shop or shop.startswith("http"):
        sys.exit(
            "Just the store HANDLE, no '.myshopify.com' or 'https://'.\n"
            "It's the part of the admin URL between '/store/' and the next '/'."
        )

    client_id = input("Client ID (Dev Dashboard → Settings → Credentials): ").strip()
    if not client_id:
        sys.exit("Client ID is required.")

    client_secret = getpass.getpass(
        "Client Secret (input is hidden so it won't echo): "
    ).strip()
    if not client_secret:
        sys.exit("Client Secret is required.")
    if not client_secret.startswith("shpss_"):
        print("  Warning: secret didn't start with 'shpss_'; double-check you copied the right value.")

    return shop, client_id, client_secret


def _start_callback_server() -> http.server.HTTPServer:
    try:
        server = http.server.HTTPServer(("localhost", PORT), _CallbackHandler)
    except OSError as e:
        sys.exit(
            f"Couldn't bind to {REDIRECT_URI}: {e}\n"
            f"Is something else already using port {PORT}?"
        )
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def _build_authorize_url(shop: str, client_id: str, redirect_uri: str) -> str:
    qs = urllib.parse.urlencode({
        "client_id": client_id,
        "scope": SCOPES,
        "redirect_uri": redirect_uri,
        "state": "stocksync",
    })
    return f"https://{shop}.myshopify.com/admin/oauth/authorize?{qs}"


def _wait_for_callback(timeout_sec: int = 300) -> None:
    print(f"\nWaiting for the OAuth callback (up to {timeout_sec // 60} minutes)…")
    deadline = time.time() + timeout_sec
    while _state["code"] is None and _state["error"] is None and time.time() < deadline:
        time.sleep(0.5)
    if _state["error"]:
        sys.exit(f"\nShopify returned an OAuth error: {_state['error']}")
    if _state["code"] is None:
        sys.exit(
            "\nTimed out. If your browser showed Shopify's install page but the redirect "
            "didn't reach localhost, check that http://localhost:8765/cb is in your "
            "app's Allowed redirection URLs (Dev Dashboard → Settings → URLs)."
        )


def _exchange_code_for_token(
    shop: str, client_id: str, client_secret: str, code: str
) -> str:
    url = f"https://{shop}.myshopify.com/admin/oauth/access_token"
    payload = json.dumps({
        "client_id": client_id,
        "client_secret": client_secret,
        "code": code,
    }).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=payload,
        headers={
            "Content-Type": "application/json",
            "Accept": "application/json",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            body = resp.read().decode("utf-8")
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", errors="replace")
        sys.exit(f"\nToken exchange failed: HTTP {e.code}\n{detail}")
    except urllib.error.URLError as e:
        sys.exit(f"\nToken exchange failed: {e}")

    try:
        result = json.loads(body)
    except json.JSONDecodeError:
        sys.exit(f"\nNon-JSON response from token endpoint:\n{body}")

    token = result.get("access_token")
    if not token:
        sys.exit(f"\nNo access_token in response: {result}")
    return token


def _print_token_and_next_steps(token: str) -> None:
    print()
    print("=" * 64)
    print("  Access token (this is your STORE1_TOKEN):")
    print()
    print(f"    {token}")
    print()
    print("=" * 64)
    print()
    print("Next:")
    print("  1. Copy the token above.")
    print("  2. GitHub repo → Settings → Secrets and variables → Actions →")
    print("     New repository secret.")
    print("  3. Name: STORE1_TOKEN     Value: <paste>")
    print()
    print("Then close this terminal — the token is sensitive and shouldn't")
    print("stay in your scrollback longer than necessary.")


def _run_local_server_mode(shop: str, client_id: str, client_secret: str) -> int:
    server = _start_callback_server()
    try:
        authorize_url = _build_authorize_url(shop, client_id, REDIRECT_URI)
        print(f"\nLocal callback server listening on {REDIRECT_URI}")
        print("\nOpening your browser to the Shopify authorize page…")
        print("If it doesn't open automatically, copy this URL into a browser:\n")
        print(f"  {authorize_url}\n")
        try:
            webbrowser.open(authorize_url)
        except Exception:
            pass

        _wait_for_callback()
        code = _state["code"]
        assert code  # _wait_for_callback exits if not set
        print(f"Got authorization code (first 8 chars): {code[:8]}…")
        print("Exchanging for access token…")

        token = _exchange_code_for_token(shop, client_id, client_secret, code)
        _print_token_and_next_steps(token)
        return 0
    finally:
        server.shutdown()


def _run_manual_mode(shop: str, client_id: str, client_secret: str) -> int:
    redirect = "https://example.com/cb"
    authorize_url = _build_authorize_url(shop, client_id, redirect)
    print()
    print("Manual mode — using https://example.com/cb as the redirect URI.")
    print("(Make sure that URI is in your app's Allowed redirection URLs.)")
    print()
    print("1. Open this URL in your browser:")
    print()
    print(f"   {authorize_url}")
    print()
    print("2. Click 'Install' if prompted (or wait for the auto-redirect).")
    print()
    print("3. The browser lands on an 'Example Domain' page — that's expected.")
    print("   Look at the URL BAR (top of browser, not the page content).")
    print("   It will look like:")
    print()
    print("     https://example.com/cb?code=LONGHEXSTRING&hmac=...&shop=...")
    print()
    print("4. Copy the value of `code=` (the long hex bit between `code=` and")
    print("   the next `&`).")
    print()
    code = input("Paste the code here: ").strip()
    if not code:
        sys.exit("No code entered.")
    if "=" in code or "&" in code or "/" in code:
        sys.exit(
            "That doesn't look like just the code value. Paste only the part "
            "between `code=` and the next `&`, not the full URL."
        )

    print()
    print(f"Got authorization code (first 8 chars): {code[:8]}…")
    print("Exchanging for access token…")
    token = _exchange_code_for_token(shop, client_id, client_secret, code)
    _print_token_and_next_steps(token)
    return 0


def main() -> int:
    manual = "--manual" in sys.argv[1:]
    shop, client_id, client_secret = _prompt_inputs()
    if manual:
        return _run_manual_mode(shop, client_id, client_secret)
    return _run_local_server_mode(shop, client_id, client_secret)


if __name__ == "__main__":
    sys.exit(main())
