"""One isolated run of the supplied module against approved public bulletins.

Mount the reviewed ZIP's standalone and redtraces-core folders at /module,
an empty local output directory at /results, and pass the existing collector's
configured_targets() as JSON over stdin. The runner never publishes raw data.
"""

import hashlib
import json
import re
import sqlite3
import sys
import threading
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urlsplit

import requests

sys.path.insert(0, "/module/standalone")
import run_onion_cti as module

OUTPUT = Path("/results")
DB = OUTPUT / "approved.sqlite"
save_row = module.save_finding_sqlite
lock = threading.Lock()


def save_summary(path, row):
    # No forum forwarding, message text, credentials, source addresses or personal fields.
    code = hashlib.sha256(row["source_domain"].encode()).hexdigest()
    safe = dict(
        content_sha256=row["content_sha256"],
        source_domain=code,
        onion_url=None,
        author=None,
        title=None,
        body="[redacted]",
        posted_at=None,
        discovered_via=["configured"],
        source_type="public_bulletin",
        collected_at_utc=row["collected_at_utc"],
        category=row["category"],
        severity=row["severity"],
        relevance_score=row["relevance_score"],
        cves=[],
        sector_claims=[],
        access_types=[],
        victim_hints=[],
        iocs={},
        ioc_count=row["ioc_count"],
    )
    with lock:
        return save_row(path, safe)


class LandingPage:
    """The archive receives HTML in memory only. Restrict it to one approved URL."""

    def __init__(self, url):
        self.url = url
        self.used = False
        self.outcome = "unavailable"

    def get(self, url, timeout):
        if self.used or url != self.url:
            raise requests.RequestException("Blocked")
        self.used = True
        with requests.Session() as client:
            client.trust_env = False
            client.proxies = dict.fromkeys(("http", "https"), "socks5h://redtraces-tor:9050")
            client.headers["User-Agent"] = "RedTracesUniversity/1.0 (public security bulletins)"
            with client.get(url, timeout=timeout, stream=True, allow_redirects=False) as r:
                if r.status_code != 200:
                    self.outcome = (
                        "restricted" if r.status_code in (401, 403, 429) else "other_http"
                    )
                    raise requests.RequestException("HTTP refused")
                if (
                    r.headers.get("Content-Type", "").split(";")[0].strip().lower() != "text/html"
                    or "attachment" in r.headers.get("Content-Disposition", "").lower()
                ):
                    self.outcome = "blocked_format"
                    raise requests.RequestException("HTML only")
                buf = bytearray()
                for chunk in r.iter_content(16384):
                    buf.extend(chunk)
                    if len(buf) > 2000000:
                        self.outcome = "oversize"
                        raise requests.RequestException("Page too large")
                page = requests.Response()
                page._content = bytes(buf)
                page.encoding = r.encoding or "utf-8"
                page.status_code = 200
                self.outcome = "html"
                return page


def collect(url):
    reader = LandingPage(url)
    domain = urlsplit(url).hostname
    seed = module.OnionSeed(
        url=url,
        domain=domain,
        name="public bulletin",
        source_type="manual",
        discovered_via=["configured"],
        manual=True,
    )
    stats = module.crawl_and_analyze_seed(
        reader, seed, db_path=DB, max_pages=1, max_depth=0, request_timeout=22, metadata_only=True
    )
    return Counter(
        {
            reader.outcome: 1,
            "attempted": 1,
            "gated": stats["gated_pages"],
            "parsed": stats["raw_posts_parsed"],
            "new": stats["accepted_new"],
            "duplicate": stats["duplicates_skipped"],
            "filtered": sum(stats["filtered_out"].values()),
        }
    )


def main():
    urls = json.load(sys.stdin)
    if not isinstance(urls, list) or not urls:
        raise ValueError("Missing approved URLs")
    by_domain = {}
    for url in urls:
        if not re.fullmatch(r"https?://[a-z2-7]{56}\.onion(?:/[a-z0-9._~/-]*)?", url, re.IGNORECASE) or set(
            urlsplit(url).path.split("/")
        ) & {".", ".."}:
            raise ValueError("Invalid public URL")
        by_domain.setdefault(urlsplit(url).hostname, url)
    module.init_sqlite(DB)
    module.save_finding_sqlite = save_summary
    counts = Counter(approved=len(urls), domains=len(by_domain))
    with ThreadPoolExecutor(max_workers=3) as pool:
        for result in pool.map(collect, by_domain.values()):
            counts.update(result)
            if counts["attempted"] % 5 == 0:
                print(json.dumps(counts), flush=True)
    with sqlite3.connect(DB) as conn:
        counts["stored"] = conn.execute("select count(*) from cti_findings").fetchone()[0]
        sensitive = conn.execute("""select count(*) from cti_findings where body!='[redacted]'
            or author is not null or onion_url is not null or title is not null
            or length(source_domain)!=64 or iocs_json!='{}' or victim_hints_json!='[]'""").fetchone()[
            0
        ]
    if sensitive or counts["attempted"] != len(by_domain):
        raise RuntimeError("Output verification failed")
    (OUTPUT / "summary.json").write_text(json.dumps(counts, indent=2), encoding="utf8")
    print(json.dumps(counts))


if __name__ == "__main__":
    main()
