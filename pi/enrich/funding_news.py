"""Recent funding from Indian startup news RSS (Entrackr, Inc42). No key needed.

Writes funding_recent=yes (+ headline and link) only when a headline contains the
company's name as a whole word AND a funding verb. Absence of news writes nothing:
"not in the feed" is not the same as "not funded".
"""
from __future__ import annotations

import re
import xml.etree.ElementTree as ET

from ._http import get_text

FEEDS = {"Entrackr": "https://entrackr.com/feed/", "Inc42": "https://inc42.com/feed/"}
VERBS = re.compile(r"\b(raises?|raised|secures?|bags?|funding|series [a-f]|seed round|pre-series)\b", re.I)


def available():
    return True


def latest_items(errors=None):
    items = []
    for src, url in FEEDS.items():
        try:
            root = ET.fromstring(get_text(url))
        except Exception as e:
            if errors is not None:
                errors.append(f"{src} feed: {e}")
            continue
        for it in root.iter("item"):
            items.append({"src": src, "title": (it.findtext("title") or "").strip(),
                          "link": it.findtext("link"), "date": it.findtext("pubDate")})
    return items


def match(items, companies: dict[str, str]):
    """companies: key -> display name"""
    out = []
    for it in items:
        if not VERBS.search(it["title"]):
            continue
        for key, name in companies.items():
            if len(name) < 4:
                continue
            if re.search(rf"\b{re.escape(name)}\b", it["title"], re.I):
                out.append({"company": name, "field": "funding_recent", "value": "yes", "source": it["src"],
                            "url": it["link"]})
                out.append({"company": name, "field": "funding_note", "value": it["title"][:200],
                            "source": it["src"], "url": it["link"]})
    return out
