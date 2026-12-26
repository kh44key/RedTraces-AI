"""Explicit, on-demand third-party observable lookups; never fetch the observable."""
import ipaddress
import os
from datetime import datetime, timezone
from urllib.parse import urlsplit

import requests


def validate_observable(kind: str, value: str) -> str:
    value = value.strip()
    if not value or len(value) > 2048:
        raise ValueError("Provide an IP address or URL of at most 2048 characters")
    if kind == "ip":
        ip = ipaddress.ip_address(value)
        if not ip.is_global:
            raise ValueError("Only public IP addresses can be shared with providers")
        return str(ip)
    if kind != "url":
        raise ValueError("Supported types are ip and url")
    parsed = urlsplit(value)
    if parsed.scheme not in ("http", "https") or not parsed.hostname or parsed.username or parsed.password:
        raise ValueError("Provide a public HTTP(S) URL without credentials")
    host = parsed.hostname.lower().rstrip('.')
    if '.' not in host or host.endswith(('.local', '.internal', '.onion', '.localhost')):
        raise ValueError("Private, local and onion addresses cannot be sent to providers")
    try:
        ip = ipaddress.ip_address(host)
        if not ip.is_global:
            raise ValueError("Private IP addresses cannot be sent to providers")
    except ValueError as exc:
        if 'cannot be sent' in str(exc):
            raise
    return value


def lookup(kind: str, value: str) -> dict:
    value = validate_observable(kind, value)
    checked = datetime.now(timezone.utc).isoformat()
    results = []
    providers = ([('GreyNoise', os.getenv('GREYNOISE_API_KEY', ''))] if kind == 'ip' else
                 [('URLhaus', os.getenv('URLHAUS_AUTH_KEY', '')), ('IPQS', os.getenv('IPQS_API_KEY', ''))])
    for name, key in providers:
        if not key:
            results.append({'provider': name, 'status': 'not_configured'})
            continue
        try:
            if name == 'GreyNoise':
                response = requests.get('https://api.greynoise.io/v3/community/' + value, headers={'key': key}, timeout=8, allow_redirects=False)
            elif name == 'URLhaus':
                response = requests.post('https://urlhaus-api.abuse.ch/v1/url/', headers={'Auth-Key': key}, data={'url': value}, timeout=8, allow_redirects=False)
            else:
                response = requests.post('https://www.ipqualityscore.com/api/json/url', headers={'IPQS-KEY': key}, data={'url': value, 'fast': 'true'}, timeout=8, allow_redirects=False)
            if response.status_code == 404:
                results.append({'provider': name, 'status': 'no_record'})
            elif response.status_code == 429:
                results.append({'provider': name, 'status': 'rate_limited'})
            elif not response.ok:
                results.append({'provider': name, 'status': 'unavailable', 'http_status': response.status_code})
            else:
                body = response.json()
                fields = {'GreyNoise': ('noise', 'riot', 'classification', 'last_seen', 'link'),
                          'URLhaus': ('query_status', 'url_status', 'threat', 'date_added', 'urlhaus_reference'),
                          'IPQS': ('success', 'unsafe', 'suspicious', 'phishing', 'malware', 'risk_score')}
                results.append({'provider': name, 'status': 'received', 'evidence': {k: body[k] for k in fields[name] if k in body}})
        except (requests.RequestException, ValueError):
            results.append({'provider': name, 'status': 'unavailable'})
    signals = []
    for item in results:
        evidence = item.get('evidence', {})
        if item['provider'] == 'URLhaus' and evidence.get('query_status') == 'ok':
            signals.append('URLhaus reports a matching URL')
        if item['provider'] == 'IPQS' and evidence.get('success') is True and any(evidence.get(k) is True for k in ('unsafe', 'phishing', 'malware')):
            signals.append('IPQS reports an unsafe, phishing, or malware signal')
        if item['provider'] == 'GreyNoise' and evidence.get('classification') == 'malicious':
            signals.append('GreyNoise classifies the IP as malicious')
    # A triage signal, not a calibrated probability. Providers may share sources.
    score = min(100, len(signals) * 40) if signals else None
    return {'observable_type': kind, 'observable': value, 'checked_at': checked, 'providers': results,
            'triage_score': score, 'score_policy': 'v1: 40 points per provider reporting a positive signal, capped at 100; not a probability', 'score_reasons': signals,
            'assessment': 'Unverified: provider context requires analyst review; missing results are not evidence of safety.'}
