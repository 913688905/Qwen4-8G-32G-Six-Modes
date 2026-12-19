"""Explicit searches only. Never follow result URLs or reuse engine credentials."""
import ipaddress
import json
import re
import time
from urllib.parse import urlsplit
from xml.etree import ElementTree as ET

import requests


def public_link(url):
    try:
        parsed = urlsplit(url)
        host = parsed.hostname or ""
        if (parsed.scheme not in ("http","https") or not host or parsed.username or parsed.password or
                "\\" in url or any(ord(c)<33 for c in url) or len(url)>2048):
            return False
        try:
            return ipaddress.ip_address(host).is_global
        except ValueError:
            return "." in host and not host.lower().rstrip(".").endswith((".internal",".local",".localhost"))
    except (ValueError,TypeError):
        return False


def parse_web(raw):
    if b"<!DOCTYPE" in raw.upper() or b"<!ENTITY" in raw.upper() or b"\0" in raw:
        raise ValueError("invalid search feed")
    root = ET.fromstring(raw.decode("utf-8-sig"))
    return [(it.findtext("title"),it.findtext("link"),it.findtext("description")) for it in root.iter("item")]


def search(query, *, enabled=False, provider="web", limit=5):
    if not enabled:
        raise PermissionError("network search disabled")
    if not isinstance(query,str) or not 1 <= len(query.strip()) <= 256 or type(limit) is not int or not 1 <= limit <= 10:
        raise ValueError("search expects a short public query and 1–10 results")
    if provider=="web":
        # The global RSS endpoint returns an empty channel on this network.
        # Send the query once, to the explicitly documented regional search endpoint.
        url = "https://cn.bing.com/search"
        params = {"q":query,"format":"rss"}
    elif provider=="github":
        url, params = "https://api.github.com/search/repositories", {"q":query,"per_page":limit}
    elif provider in ("zhwiki","enwiki"):
        url = "https://" + provider[:2] + ".wikipedia.org/w/api.php"
        params = {"action":"opensearch","search":query,"limit":limit,"format":"json"}
    else:
        raise ValueError("unknown provider")
    deadline = time.monotonic()+14
    with requests.Session() as client:
        client.trust_env = False
        client.headers["User-Agent"] = "Qwen4Local/0.1 (user activated search)"
        with client.get(url, params=params, stream=True, timeout=(4,8), allow_redirects=False) as reply:
            if reply.status_code != 200:
                raise RuntimeError(f"search provider HTTP {reply.status_code}")
            raw = bytearray()
            for chunk in reply.iter_content(16384):
                if time.monotonic() > deadline:
                    raise TimeoutError("search time budget exceeded")
                raw.extend(chunk)
                if len(raw)>768*1024:
                    raise ValueError("oversized search response")
    if provider=="web":
        rows = parse_web(bytes(raw))
    elif provider=="github":
        rows = [(r["full_name"],r["html_url"],r.get("description")) for r in json.loads(raw)["items"]]
    else:
        data = json.loads(raw)
        rows = zip(data[1],data[3],data[2])
    results = []
    for title, link, abstract in rows:
        if not title or not isinstance(link,str) or not public_link(link):
            continue
        snippet = re.sub(r"<[^>]{0,200}>", "", abstract or "")
        results.append({"title":title[:200],"url":link,"snippet":snippet[:500]})
        if len(results)==limit:
            break
    return {"provider":provider,"host":urlsplit(url).hostname,"query":query,"results":results}
