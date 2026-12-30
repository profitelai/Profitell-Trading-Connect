"""Links this computer to your Members account and sends the record there.

Only outgoing, encrypted requests. Nothing on your computer is opened to the internet.
"""
import http.client
import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request

from . import __version__

DEFAULT_URL = "https://members.profitell.com"
_HOME = os.environ.get("PROFITELL_HOME") or os.path.join(os.path.expanduser("~"), ".profitell-connect")
CONFIG_PATH = os.path.join(_HOME, "config.json")


class Refused(Exception):
    """Members said no, with a reason."""


class Unpaired(Exception):
    """This computer's key is no longer accepted."""


def check_url(url):
    url = url.strip().rstrip("/")
    parts = urllib.parse.urlsplit(url)
    local = parts.hostname in ("127.0.0.1", "localhost")
    if not parts.hostname or parts.scheme != "https" and not (parts.scheme == "http" and local):
        raise ValueError("the Members address must start with https://")
    return url


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None  # never carry the key to another address


def _post(url, body, token=None):
    headers = {"Content-Type": "application/json", "User-Agent": "profitell-trading-connect/" + __version__}
    if token:
        headers["Authorization"] = "Bearer " + token
    request = urllib.request.Request(url, data=json.dumps(body).encode(), headers=headers, method="POST")
    try:
        with urllib.request.build_opener(_NoRedirect).open(request, timeout=20) as reply:
            answer = json.loads(reply.read().decode() or "{}")
            if not isinstance(answer, dict):
                raise ValueError("not a record")
            return answer
    except (ValueError, http.client.HTTPException):
        raise Refused("Members sent an answer this program cannot read") from None
    except urllib.error.HTTPError as error:
        try:
            reason = json.loads(error.read().decode()).get("error")
        except (ValueError, AttributeError):
            reason = None
        error.close()
        if error.code == 401:
            raise Unpaired(reason or "this computer is no longer linked") from None
        raise Refused(reason or "Members answered %s" % error.code) from None


def pair(url, code, path=CONFIG_PATH):
    url = check_url(url)
    code = re.sub(r"[^A-Z0-9]", "", code.upper())
    token = _post(url + "/connect/pair", {"code": code}).get("token")
    if not token:
        raise Refused("Members did not send a key")
    os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
    handle = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(handle, "w") as f:
        json.dump({"server": url, "token": token}, f)
    os.chmod(path, 0o600)


def load(path=CONFIG_PATH):
    try:
        with open(path) as f:
            link = json.load(f)
        return {"server": check_url(link["server"]), "token": str(link["token"])}
    except (OSError, ValueError, KeyError, TypeError):
        return None


def forget(path=CONFIG_PATH):
    try:
        os.remove(path)
    except OSError:
        pass


def send(link, record):
    return _post(link["server"] + "/connect/snapshot", record, link["token"])
