"""Read-only, bounded IOC reputation and network context."""

import ipaddress
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from urllib.parse import unquote, urlsplit

import requests  # noqa: F401
from common.ioc_providers import active, configuration, query

_POOL = ThreadPoolExecutor(max_workers=4, thread_name_prefix="ioc-evidence")
_PRIVATE_PATH = re.compile(
    r"(?:^|/)(?:\+[^/]+|joinchat|invite|invites|webhooks?|hooks?|"
    r"bot\d+:[^/]+|reset[-_]?password|access[-_]?token|api[-_]?key)(?:/|$)",
    re.IGNORECASE,
)


def validate_observable(kind: str, value: str) -> str:
    value = value.strip()
    if not value or len(value) > 2048 or re.search(r"[\s\\\x00-\x1f]", value):
        raise ValueError(
            "Provide one public IP address or URL of at most 2048 characters"
        )
    if kind == "ip":
        if "%" in value:
            raise ValueError("Scoped addresses are private")
        ip = ipaddress.ip_address(value)
        if (
            not ip.is_global
            or ip.is_multicast
            or ip.is_reserved
            or ip.is_loopback
            or ip.is_link_local
        ):
            raise ValueError("Only public unicast addresses can be shared")
        return str(ip)
    if kind != "url":
        raise ValueError("Supported types are ip and url")
    parsed = urlsplit(value)
    # urlsplit defers validation of a malformed or out-of-range port.
    port = parsed.port
    if (
        parsed.scheme not in ("http", "https")
        or not parsed.hostname
        or parsed.username is not None
        or parsed.password is not None
        or "%" in parsed.netloc
        or port == 0
        or parsed.netloc.endswith(":")
        or parsed.query
        or parsed.fragment
    ):
        raise ValueError(
            "Provide a public HTTP(S) URL without credentials, query or fragment"
        )
    host = parsed.hostname.lower().rstrip(".")
    # An invitation or webhook can carry a secret in the path, even without a query.
    path = unquote(unquote(parsed.path))
    if (
        _PRIVATE_PATH.search(path)
        or any(c in path for c in ("%", "\\", "?", "#"))
        or host in ("discord.gg", "hooks.slack.com", "hooks.zapier.com")
    ):
        raise ValueError("Do not submit invite links, tokens or webhook URLs")
    try:
        ipaddress.ip_address(host)
    except ValueError:
        if not re.fullmatch(
            r"(?:[a-z0-9][a-z0-9-]*\.)+[a-z]{2,63}", host
        ) or host.endswith(
            (
                ".local",
                ".lan",
                ".internal",
                ".onion",
                ".localhost",
                ".invalid",
                ".test",
                ".home.arpa",
            )
        ):
            raise ValueError("Private or invalid host")
    else:
        validate_observable("ip", host)
    return value


def positive_signals(results):
    reasons = []
    for item in results:
        if item["status"] != "received":
            continue
        evidence = item.get("evidence", {})
        name = item["provider"]
        if (
            name == "AbuseIPDB"
            and evidence.get("abuseConfidenceScore", 0) >= 75
            and evidence.get("totalReports", 0) > 0
        ):
            reasons.append(
                "AbuseIPDB reports abuse confidence of at least 75 with reports"
            )
        if name == "VirusTotal" and evidence.get("malicious", 0) >= 2:
            reasons.append("Two or more VirusTotal engines reported malicious activity")
        if name == "Spamhaus DROP" and evidence.get("listed") is True:
            reasons.append("Address is in a current Spamhaus DROP range")
        if name == "URLhaus" and evidence.get("query_status") == "ok":
            reasons.append("URLhaus reports a matching URL")
        if (
            name == "IPQS"
            and evidence.get("success") is True
            and any(evidence.get(k) is True for k in ("unsafe", "phishing", "malware"))
        ):
            reasons.append("IPQS reports an unsafe, phishing, or malware signal")
        if name == "GreyNoise" and evidence.get("classification") == "malicious":
            reasons.append("GreyNoise classifies the IP as malicious")
    return reasons


def latest_signals(lookups, now):
    """Use the latest conclusive report per provider from newest-first history."""
    reports = {}
    for row in lookups:
        if (now - row.created_at).total_seconds() >= 86400:
            continue
        for item in row.result.get("providers", []):
            if item.get("status") not in ("received", "no_record"):
                continue
            name = item.get("provider")
            if name == "Spamhaus DROP":
                try:
                    stamp = datetime.fromisoformat(item["evidence"]["feed_date"])
                    if not -3600 <= (now - stamp).total_seconds() <= 172800:
                        continue
                except (ValueError, TypeError, KeyError):
                    continue
            reports.setdefault(row.observable, {}).setdefault(name, item)
    return {key: positive_signals(values.values()) for key, values in reports.items()}


def lookup(kind: str, value: str, local_only: bool = False) -> dict:
    value = validate_observable(kind, value)
    selected = active(kind, value)
    if local_only:
        selected = [name for name in selected if name == "Spamhaus DROP"]
    jobs = {name: _POOL.submit(query, name, value) for name in selected}
    results = []
    for config in configuration():
        if config["kind"] != kind:
            continue
        name = config["provider"]
        if name in jobs:
            results.append(jobs[name].result())
        else:
            state = config["access"]
            results.append(
                {
                    "provider": name,
                    "status": state
                    if state in ("not_configured", "disabled")
                    else "manual_only" if local_only else "unsupported",
                }
            )
    signals = positive_signals(results)
    return {
        "observable_type": kind,
        "observable": value,
        "checked_at": datetime.now(timezone.utc).isoformat(),
        "providers": results,
        "triage_score": min(100, len(signals) * 40) if signals else None,
        "score_policy": "40 points per positive provider, capped at 100, not a probability",
        "score_reasons": signals,
        "assessment": "Review provider evidence before taking action. Pulse counts and routing data are context only.",
    }
