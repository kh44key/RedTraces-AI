"""Read-only local check of the Telegram connector, score policy and forwarded records.

Reports only counts. It does not query Telegram directly, join channels or send posts to a model.
"""

import json
import re
from urllib.request import HTTPRedirectHandler, ProxyHandler, build_opener


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


opener = build_opener(ProxyHandler({}), NoRedirect())


def get(path, port=8200):
    with opener.open(f"http://127.0.0.1:{port}{path}", timeout=90) as response:
        return json.load(response)


def history(direct, fence=None):
    cursor = fence
    records = {}
    while True:
        if direct:
            query = "/leaks?limit=5000"
            if cursor is not None:
                query += f"&before_id={cursor}"
            rows = get(query, 8101)
            after = rows[-1]["id"] if len(rows) == 5000 else None
        else:
            query = "/api/telegram/collector-history"
            if cursor is not None:
                query += f"?before_id={cursor}"
            page = get(query)
            rows, after = page["items"], page["next_id"]
        for row in rows:
            current = row["id"]
            if (
                type(current) is not int
                or current <= 0
                or (cursor is not None and current >= cursor)
            ):
                raise RuntimeError("Non-decreasing cursor")
            cursor = current
            meta = row.get("metadata") or {}
            records[current] = (meta.get("forward_origin"), meta.get("ai_relevance"))
        if after is None:
            return records
        if not rows or after != cursor:
            raise RuntimeError("Unexpected next cursor")


def verify():
    # Freeze the high-water mark so new arrivals cannot invalidate the comparison.
    direct = history(True)
    proxied = history(False, max(direct, default=0) + 1)
    if direct != proxied:
        raise RuntimeError("Forwarding evidence or AI verdicts differ across APIs")
    visible = hidden = tagged = 0
    for origin, ai in direct.values():
        if origin:
            if origin.get("status") == "hidden_or_unavailable":
                if origin.get("channel_id") or origin.get("message_id"):
                    raise RuntimeError("Hidden source leaked its ID")
                hidden += 1
            elif re.fullmatch(r"[1-9]\d*", str(origin.get("channel_id"))):
                visible += 1
            else:
                raise RuntimeError("Unrecognized forward reference")
        if ai:
            if ai.get("profile") != "v4" or ai.get("label") not in (
                "relevant",
                "low_relevance",
                "not_evaluated",
                "unavailable",
            ):
                raise RuntimeError("Invalid local relevance tag")
            tagged += ai["label"] in ("relevant", "low_relevance")
    results = [r for r in get("/source-assessments") if r.get("policy") == "public-cti-v1"]
    for row in results:
        if row.get("state") == "Monitoring" and not all(
            row.get(k) for k in ("member_verified", "tracked", "qualified")
        ):
            raise RuntimeError("Unverified monitoring status")
        if row.get("joined_now") and not (row.get("member_verified") and row.get("join_requested")):
            raise RuntimeError("Unverified membership")
        if not (
            0 <= row["relevant"] <= row["ai_relevant"] <= row["evaluated"] <= row["posts"] <= 20
        ):
            raise RuntimeError("Impossible score counts")
    return dict(
        session_online=any(
            r.get("active") and r.get("status") == "online" for r in get("/accounts")
        ),
        saved_checks=len(results),
        saved_memberships=sum(r["member_verified"] for r in results),
        assessed_posts=sum(r["posts"] for r in results),
        scored=sum(r["evaluated"] for r in results),
        passed_both=sum(r["relevant"] for r in results),
        collector_rows=len(direct),
        api_rows=len(proxied),
        matching_evidence=True,
        visible=visible,
        hidden=hidden,
        no_reference=len(direct) - visible - hidden,
        scored_rows=tagged,
        other_store=get("/api/messages?platform=telegram&limit=1")["total"],
    )


if __name__ == "__main__":
    print(json.dumps(verify()))
