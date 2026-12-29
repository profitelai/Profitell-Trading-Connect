"""The only door to IBKR's Client Portal Gateway on this computer.

Every request goes through Gateway.call, which refuses anything that is not on the
short read list below. There is no order code anywhere in this program.
"""
import http.client
import json
import re
import ssl
import time
import urllib.error
import urllib.request

DEFAULT_URL = "https://localhost:5001/v1/api"

ALLOWED = (
    ("POST", r"/tickle"),  # keeps your sign-in from timing out
    ("GET", r"/portfolio/accounts"),
    ("GET", r"/portfolio/[A-Za-z0-9]+/summary"),
    ("GET", r"/portfolio/[A-Za-z0-9]+/positions/\d+"),
    ("GET", r"/iserver/accounts"),
    ("GET", r"/iserver/account/trades\?days=\d"),  # past fills, not orders
)


class NotAllowed(Exception):
    """Something asked for an address this program is not permitted to use."""


class NotSignedIn(Exception):
    """You are not signed in on the gateway page."""


class GatewayError(Exception):
    """The gateway is not running or returned something unexpected."""


class Gateway:
    def __init__(self, base=DEFAULT_URL, min_gap=0.2, timeout=10):
        self.base = base.rstrip("/")
        self.min_gap = min_gap
        self.timeout = timeout
        self._last = 0.0
        # IBKR's gateway uses its own certificate. Skipping the check is limited to
        # this computer: any other host keeps normal certificate checking.
        self._context = ssl.create_default_context()
        if re.match(r"^https://(localhost|127\.0\.0\.1)(:\d+)?/", self.base + "/"):
            self._context.check_hostname = False
            self._context.verify_mode = ssl.CERT_NONE

    def call(self, method, path):
        if not any(method == m and re.fullmatch(p, path) for m, p in ALLOWED):
            raise NotAllowed("%s %s is not on the read list" % (method, path))
        wait = self.min_gap - (time.monotonic() - self._last)
        if wait > 0:
            time.sleep(wait)
        self._last = time.monotonic()
        request = urllib.request.Request(
            self.base + path,
            method=method,
            data=b"" if method == "POST" else None,
            headers={"User-Agent": "profitell-trading-connect", "Accept": "application/json"},
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout, context=self._context) as reply:
                text = reply.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as error:
            error.close()
            if error.code in (401, 403):
                raise NotSignedIn("not signed in") from None
            raise GatewayError("gateway answered %s for %s" % (error.code, path)) from None
        except (urllib.error.URLError, OSError, http.client.HTTPException) as error:
            raise GatewayError("cannot reach the gateway: %s" % error) from None
        try:
            return json.loads(text) if text.strip() else None
        except ValueError:
            raise GatewayError("gateway sent something that is not data for %s" % path) from None
