"""Tiny HTTP helper: JSON GET/POST with retries, no third-party dependency."""
from __future__ import annotations

import json
import time
import urllib.parse
import urllib.request


def get_json(url, params=None, headers=None, retries=2, timeout=30):
    if params:
        url = url + ("&" if "?" in url else "?") + urllib.parse.urlencode(params)
    return _call(urllib.request.Request(url, headers=headers or {}), retries, timeout)


def post_json(url, body, headers=None, retries=2, timeout=30):
    h = {"Content-Type": "application/json", **(headers or {})}
    req = urllib.request.Request(url, data=json.dumps(body).encode(), headers=h, method="POST")
    return _call(req, retries, timeout)


def get_text(url, headers=None, retries=2, timeout=30):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (placement-intel)", **(headers or {})})
    for i in range(retries + 1):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read().decode("utf-8", "replace")
        except Exception:
            if i == retries:
                raise
            time.sleep(2 * (i + 1))


def _call(req, retries, timeout):
    for i in range(retries + 1):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return json.loads(r.read().decode("utf-8"))
        except Exception:
            if i == retries:
                raise
            time.sleep(2 * (i + 1))
