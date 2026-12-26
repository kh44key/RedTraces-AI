"""Deterministic CTI relevance and observable extraction; not maliciousness verdicts."""
import ipaddress
import re
from urllib.parse import urlsplit

CONTEXT = re.compile(r"\b(?:malware|ransomware|phishing|botnet|infostealer|vulnerabilit\w*|exploits?|cyberattack\w*|data\s+(?:breach|leak)|zero.day|remote\s+code\s+execution|threat\s+(?:actor|intelligence)|credential\s+(?:theft|steal\w*)|CVE-\d{4}-\d{4,})\b", re.I)

def relevant(text):
    return bool(CONTEXT.search(text or ""))

def extract(text):
    text = re.sub(r"hxxps?://", lambda m: "https://" if m[0].startswith("hxxps") else "http://", text or "", flags=re.I)
    text = text.replace("[.]", ".").replace("(.)", ".")
    urls = sorted(set(u.rstrip(".,;:!?)\"]}") for u in re.findall(r"https?://[^\s<>]+", text, re.I)))
    domains = set()
    ipv4 = set()
    for url in urls:
        try:
            host = urlsplit(url).hostname
            if host:
                try: ipv4.add(str(ipaddress.IPv4Address(host)))
                except ValueError: domains.add(host.lower())
        except ValueError: pass
    for candidate in re.findall(r"\b(?:\d{1,3}\.){3}\d{1,3}\b", text):
        try: ipv4.add(str(ipaddress.IPv4Address(candidate)))
        except ValueError: pass
    return {"URL": urls, "Domain": sorted(domains), "IPv4": sorted(ipv4),
            "SHA-256": sorted(set(re.findall(r"\b[0-9a-fA-F]{64}\b", text))),
            "Email": sorted(set(re.findall(r"\b[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}\b", text))),
            "CVE": sorted(set(re.findall(r"\bCVE-\d{4}-\d{4,}\b", text, re.I)))}
