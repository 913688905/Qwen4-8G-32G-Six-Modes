"""Windows user-scoped loopback credentials and client. No key on disk in plaintext."""
import json
import secrets
import urllib.error
import urllib.request
from pathlib import Path

import win32crypt

GATEWAY_PORT = 18081
BASE_URL = f"http://127.0.0.1:{GATEWAY_PORT}"
KEYFILE = Path(__file__).resolve().parents[1]/"runtime"/"local.dpapi"


def secret(path=KEYFILE, *, create=False):
    if create and not path.exists():
        path.parent.mkdir(parents=True,exist_ok=True)
        token = secrets.token_hex(32).encode("ascii")
        protected = win32crypt.CryptProtectData(token,"Qwen4Local",None,None,None,1)
        try:
            with path.open("xb") as f:
                f.write(protected)
        except FileExistsError:
            pass
    if not path.is_file():
        raise RuntimeError("start the local gateway first")
    return win32crypt.CryptUnprotectData(path.read_bytes(),None,None,None,1)[1].decode("ascii")


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def api(route, data=None, *, timeout=2450):
    if not route.startswith("/") or route.startswith("//"):
        raise ValueError("invalid route")
    payload = json.dumps(data,ensure_ascii=False,allow_nan=False).encode() if data is not None else None
    req = urllib.request.Request(BASE_URL+route,data=payload,headers={"Authorization":"Bearer "+secret(),
                                 "Content-Type":"application/json","Connection":"close"})
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect())
    try:
        with opener.open(req,timeout=timeout) as response:
            return json.loads(response.read())
    except urllib.error.HTTPError as exc:
        with exc:
            raw = exc.read(4096)
        try:
            reason = json.loads(raw)["error"]["message"]
        except (ValueError,KeyError,TypeError):
            reason = f"HTTP {exc.code}"
        raise RuntimeError(reason) from None
    except urllib.error.URLError as exc:
        raise RuntimeError(f"local gateway unavailable on {GATEWAY_PORT}") from exc
