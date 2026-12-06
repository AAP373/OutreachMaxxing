"""Company web domains found inside our own data — the evidence used to decide whether two
company names are the same organisation (never the names alone).

Sources, strongest first:
  crm_website   CRM 'website' column                                  (strong)
  logo_domain   domain embedded in a logo-service URL chosen when the
                drive/CRM row was created (clearbit, unavatar, Google /
                DuckDuckGo favicons, logo.dev)                        (medium)
  email_domain  work e-mail domain of >= 2 different contacts listed
                under the company (one e-mail could be an agency)      (medium)
Free-mail and hosting domains are ignored.
"""
from __future__ import annotations

import re
from collections import defaultdict
from urllib.parse import parse_qs, urlparse

FREEMAIL = {"gmail.com", "yahoo.com", "yahoo.co.in", "outlook.com", "hotmail.com", "rediffmail.com", "icloud.com",
            "live.com", "protonmail.com", "aol.com", "ymail.com", "msn.com", "zoho.com", "proton.me", "mail.com"}
HOSTING = {"github.io", "wixsite.com", "blogspot.com", "wordpress.com", "linkedin.com", "google.com", "gstatic.com",
           "googleusercontent.com", "wikimedia.org", "twimg.com", "licdn.com", "facebook.com", "notion.site",
           "vercel.app", "netlify.app", "herokuapp.com"}
TWO_LEVEL = {"co.in", "co.uk", "com.au", "co.jp", "com.sg", "co.za", "com.br", "net.in", "org.in", "ac.in", "edu.in",
             "co.nz", "com.my", "com.cn", "gov.in"}


def registrable(host: str | None) -> str | None:
    if not host:
        return None
    host = host.lower().strip().strip(".")
    host = re.sub(r"^www\d?\.", "", host)
    host = host.split(":")[0]
    if not re.fullmatch(r"[a-z0-9.-]+\.[a-z]{2,}", host):
        return None
    parts = host.split(".")
    dom = ".".join(parts[-3:]) if ".".join(parts[-2:]) in TWO_LEVEL and len(parts) >= 3 else ".".join(parts[-2:])
    if dom in FREEMAIL or dom in HOSTING:
        return None
    return dom


def from_logo_url(url: str | None) -> str | None:
    if not url:
        return None
    try:
        u = urlparse(url.strip())
    except ValueError:
        return None
    host = u.netloc.lower()
    if host in ("logo.clearbit.com", "unavatar.io", "img.logo.dev"):
        return registrable(u.path.strip("/").split("/")[0].split("?")[0])
    if host.endswith("google.com") and u.path.startswith("/s2/favicons"):
        return registrable((parse_qs(u.query).get("domain") or [None])[0])
    if host == "icons.duckduckgo.com":
        m = re.search(r"/ip\d/([^/]+?)\.ico", u.path)
        return registrable(m.group(1)) if m else None
    return None


def from_website(url: str | None) -> str | None:
    if not url:
        return None
    url = url.strip()
    if "://" not in url:
        url = "http://" + url
    try:
        return registrable(urlparse(url).netloc)
    except ValueError:
        return None


def from_email(email: str | None) -> str | None:
    if not email or "@" not in str(email):
        return None
    return registrable(str(email).strip().split("@")[-1].strip(" >);,"))


def label_related(domain: str, key: str) -> bool:
    """Does the domain's name part plausibly belong to this company key? (tcs.com ~ tcs,
    marvelltechnology.com ~ marvell, ti.com !~ citibank)"""
    if not domain or not key:
        return False
    label = domain.split(".")[0].replace("-", "")
    if len(label) <= 3:
        return key.startswith(label) and len(key) <= len(label) + 6
    return key.startswith(label[:5]) or label.startswith(key[:5]) or label in key or key in label


class DomainEvidence:
    def __init__(self):
        self.ev = defaultdict(lambda: defaultdict(set))   # key -> domain -> {source tags}
        self.email_people = defaultdict(lambda: defaultdict(set))
        self.dropped = []   # (key, domain, source, reason)

    def add(self, key, domain, source):
        if not (key and domain):
            return
        if source == "logo_domain" and not label_related(domain, key):
            # portal logos are sometimes placeholders reused for unrelated companies (e.g. ti.com, ge.com)
            self.dropped.append((key, domain, source, "logo domain does not match company name"))
            return
        self.ev[key][domain].add(source)

    def add_email(self, key, email, person):
        email = email if isinstance(email, str) else None
        d = from_email(email)
        if key and d:
            who = person if isinstance(person, str) and person.strip() else email
            self.email_people[key][d].add(who.strip().lower())

    def finalize(self):
        for key, doms in self.email_people.items():
            for d, people in doms.items():
                if len(people) >= 2:
                    self.ev[key][d].add(f"email_domain x{len(people)}")
        return {k: {d: sorted(s) for d, s in v.items()} for k, v in self.ev.items()}

    @staticmethod
    def strength(sources) -> str:
        s = " ".join(sources)
        if "crm_website" in s or ("logo_domain" in s and "email_domain" in s):
            return "strong"
        return "medium"
