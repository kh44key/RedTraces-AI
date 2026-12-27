"""Read-only public IP reports. No scans, submissions or connections to the target."""

import ipaddress
import json
import os
import threading
import time
from datetime import datetime, timezone
from urllib.parse import quote

import requests

IP = {
    "GreyNoise": ("GREYNOISE_API_KEY",),
    "AbuseIPDB": ("ABUSEIPDB_API_KEY",),
    "VirusTotal": ("VIRUSTOTAL_API_KEY", "VT_API_KEY"),
    "AlienVault OTX": ("OTX_API_KEY", "ALIENVAULT_OTX_API_KEY"),
    "RIPEstat": (),
    "Spamhaus DROP": (),
}
URL = {"URLhaus": ("URLHAUS_AUTH_KEY",), "IPQS": ("IPQS_API_KEY",)}
PUBLIC = {"AlienVault OTX", "RIPEstat", "Spamhaus DROP"}
OPTIONS = {"timeout": (4, 8), "allow_redirects": False}
_feeds = {}
_waits = {}
_guard = threading.Lock()


def enabled(key):
    return os.getenv(key, "").lower() in ("1", "true", "yes")


def key_for(name):
    return next(
        (os.environ[k].strip() for k in (IP | URL)[name] if os.getenv(k, "").strip()),
        "",
    )


def configuration():
    return [
        {
            "provider": name,
            "kind": kind,
            "access": "configured"
            if key_for(name)
            else "public"
            if name in PUBLIC and enabled("IOC_PUBLIC_CONTEXT_ENABLED")
            else "disabled"
            if not names
            else "not_configured",
            "setting": names[0] if names else "IOC_PUBLIC_CONTEXT_ENABLED",
            "local": name == "Spamhaus DROP",
        }
        for kind, providers in (("ip", IP), ("url", URL))
        for name, names in providers.items()
    ]


def active(kind, value):
    result = []
    for provider in configuration():
        if provider["kind"] != kind or provider["access"] not in (
            "public",
            "configured",
        ):
            continue
        name = provider["provider"]
        if name == "GreyNoise" and ":" in value:
            continue
        result.append(name)
    return result


def http_failure(status, name):
    if status in (401, 403):
        return "authorization_required"
    if status == 429:
        return "rate_limited"
    if status == 404 and name in ("VirusTotal", "GreyNoise", "AlienVault OTX"):
        return "no_record"
    return "unavailable"


def download_drop(version):
    # Request the full public feed once per IP family. Never send the candidate IP.
    now = time.monotonic()
    with _guard:
        if version in _feeds and now < _feeds[version][0]:
            return _feeds[version][1]
        url = f"https://www.spamhaus.org/drop/drop_v{version}.json"
        response = requests.get(url, **OPTIONS)
        if response.status_code != 200:
            raise ValueError("Feed unavailable")
        lines = [json.loads(s) for s in response.text.splitlines() if s.strip()]
        meta = lines.pop()
        if meta.get("type") != "metadata" or meta["records"] != len(lines) or not lines:
            raise ValueError("Incomplete feed")
        networks = [ipaddress.ip_network(item["cidr"]) for item in lines]
        if any(n.version != version or n.prefixlen == 0 for n in networks):
            raise ValueError("Unexpected IP family")
        stamp = datetime.fromtimestamp(int(meta["timestamp"]), timezone.utc)
        data = (networks, stamp, str(meta["copyright"])[:100])
        age = (datetime.now(timezone.utc) - stamp).total_seconds()
        _feeds[version] = now + (86400 if -3600 <= age <= 172800 else 3600), data
        return data


def drop(value):
    address = ipaddress.ip_address(value)
    ranges, stamp, credit = download_drop(address.version)
    hit = any(address in subnet for subnet in ranges)
    age = (datetime.now(timezone.utc) - stamp).total_seconds()
    status = "stale_snapshot" if age > 48 * 3600 or age < -3600 else "received"
    return {
        "status": status,
        "evidence": {
            "listed": hit,
            "network_count": len(ranges),
            "feed_date": stamp.isoformat(),
            "credit": credit,
            "source": "Spamhaus Project DROP",
        },
    }


def send(name, value, key):
    if name == "GreyNoise":
        return requests.get(
            "https://api.greynoise.io/v3/community/" + value,
            headers={"key": key},
            **OPTIONS,
        )
    if name == "AbuseIPDB":
        return requests.get(
            "https://api.abuseipdb.com/api/v2/check",
            params={"ipAddress": value, "maxAgeInDays": 90},
            headers={"Key": key, "Accept": "application/json"},
            **OPTIONS,
        )
    if name == "VirusTotal":
        return requests.get(
            "https://www.virustotal.com/api/v3/ip_addresses/" + quote(value, safe=":"),
            headers={"x-apikey": key},
            **OPTIONS,
        )
    if name == "AlienVault OTX":
        kind = "IPv4" if ipaddress.ip_address(value).version == 4 else "IPv6"
        return requests.get(
            f"https://otx.alienvault.com/api/v1/indicators/{kind}/{value}/general",
            headers={"X-OTX-API-KEY": key} if key else {},
            **OPTIONS,
        )
    if name == "RIPEstat":
        return requests.get(
            "https://stat.ripe.net/data/network-info/data.json",
            params={"resource": value},
            **OPTIONS,
        )
    if name == "URLhaus":
        return requests.post(
            "https://urlhaus-api.abuse.ch/v1/url/",
            headers={"Auth-Key": key},
            data={"url": value},
            **OPTIONS,
        )
    if name == "IPQS":
        return requests.post(
            "https://www.ipqualityscore.com/api/json/url",
            headers={"IPQS-KEY": key},
            data={"url": value, "fast": "true"},
            **OPTIONS,
        )
    raise ValueError("Unknown provider")


def count(n, maximum=10**9):
    if type(n) is not int or not 0 <= n <= maximum:
        raise ValueError("Invalid count")
    return n


def fields(body, names):
    return {
        k: body[k]
        for k in names.split()
        if type(body.get(k)) in (bool, int, str) and len(str(body[k])) <= 100
    }


def parse(name, body, ip):
    if name == "VirusTotal":
        data = body["data"]
        if data["type"] != "ip_address" or ipaddress.ip_address(
            data["id"]
        ) != ipaddress.ip_address(ip):
            raise ValueError("Wrong report")
        stats = data["attributes"]["last_analysis_stats"]
        evidence = {
            k: count(stats[k])
            for k in ("malicious", "suspicious", "harmless", "undetected")
            if k in stats
        }
        if "malicious" not in evidence:
            raise ValueError("Missing verdict counts")
    elif name == "AbuseIPDB":
        data = body["data"]
        if ipaddress.ip_address(data["ipAddress"]) != ipaddress.ip_address(ip):
            raise ValueError("Wrong report")
        evidence = {
            "abuseConfidenceScore": count(data["abuseConfidenceScore"], 100),
            "totalReports": count(data["totalReports"]),
            **fields(data, "numDistinctUsers lastReportedAt"),
        }
    elif name == "AlienVault OTX":
        if ipaddress.ip_address(body["indicator"]) != ipaddress.ip_address(ip):
            raise ValueError("Wrong report")
        evidence = {
            "pulse_count": count(body["pulse_info"]["count"]),
            **fields(body, "reputation"),
        }
    elif name == "RIPEstat":
        data = body["data"]
        if not data.get("prefix") and data.get("asns") == []:
            return {"status": "no_record"}
        network = ipaddress.ip_network(data["prefix"])
        if ipaddress.ip_address(ip) not in network:
            raise ValueError("Unrelated route")
        evidence = {
            "prefix": str(network),
            "asns": [count(int(n), 2**32 - 1) for n in data["asns"][:10]],
        }
    elif name == "IPQS":
        if body["success"] is not True:
            return {"status": "unavailable"}
        evidence = fields(body, "success unsafe suspicious phishing malware risk_score")
    elif name == "GreyNoise":
        if "ip" in body and ipaddress.ip_address(body["ip"]) != ipaddress.ip_address(ip):
            raise ValueError("Wrong report")
        evidence = fields(body, "noise riot classification last_seen")
        if not evidence:
            raise ValueError("No evidence")
    elif name == "URLhaus":
        if "url" in body and body["url"] != ip:
            raise ValueError("Wrong report")
        if body["query_status"] == "no_results":
            return {"status": "no_record"}
        if body["query_status"] != "ok":
            return {"status": "unavailable"}
        evidence = fields(body, "query_status url_status threat date_added")
    else:
        raise ValueError("Unknown provider")
    return {"status": "received", "evidence": evidence}


def query(name, value):
    if _waits.get(name, 0) > time.monotonic():
        return {"provider": name, "status": "cooldown"}
    try:
        if name == "Spamhaus DROP":
            result = drop(value)
        else:
            response = send(name, value, key_for(name))
            status = response.status_code
            if status != 200:
                result = {"status": http_failure(status, name), "http_status": status}
                if status == 429:
                    wait = str(response.headers.get("Retry-After", ""))
                    _waits[name] = time.monotonic() + max(
                        900, int(wait) if wait.isdecimal() else 3600
                    )
                if status in (401, 403):
                    _waits[name] = time.monotonic() + 1800
            else:
                result = parse(name, response.json(), value)
    except (
        requests.RequestException,
        ValueError,
        TypeError,
        KeyError,
        IndexError,
        OverflowError,
        OSError,
        AttributeError,
    ):
        result = {"status": "unavailable"}
        if name == "Spamhaus DROP":
            _waits[name] = time.monotonic() + 3600
    return {"provider": name, **result}
