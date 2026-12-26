"""Shared cyber-threat-intelligence keyword configuration."""

from __future__ import annotations

import os
from collections.abc import Iterable

DEFAULT_CTI_KEYWORDS = (
    "confidentiality,integrity,availability,zero trust,defense in depth,"
    "least privilege,malware,ransomware,phishing,ddos,distributed denial of service,"
    "zero-day,zero day,0day,apt,advanced persistent threat,sqli,sql injection,"
    "xss,cross-site scripting,botnet,cryptojacking,firewall,waf,web application firewall,"
    "soc,siem,soar,edr,xdr,iam,identity and access management,mfa,multi-factor authentication,"
    "sso,single sign-on,vpn,ztna,ids,ips,dlp,data loss prevention,encryption,hashing,pki,"
    "ssl,tls,penetration testing,pentest,cve,vulnerability,exploit,threat hunting,"
    "patch management,incident response,digital forensics,business continuity,"
    "cybersecurity,cyber security,threat intelligence,cyber threat intelligence,"
    "indicator of compromise,ioc,ttp,mitre attack,security advisory,security bulletin,"
    "data breach,data leak,credential theft,credential stuffing,initial access,"
    "access broker,infostealer,stealer,command and control,c2,exfiltration,"
    "lateral movement,privilege escalation,persistence,supply chain attack,"
    "cloud security,container security,kubernetes security,incident report,security incident,"
    "business email compromise,bec,malicious domain,malicious url,malicious ip,hash"
)


def env_flag(name: str, default: bool = False) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def cti_keywords() -> tuple[str, ...]:
    raw = os.getenv("CTI_KEYWORDS", "").strip() or DEFAULT_CTI_KEYWORDS
    return tuple(
        dict.fromkeys(keyword.strip().casefold() for keyword in raw.split(",") if keyword.strip())
    )


def matches_cti_keywords(
    values: Iterable[object], keywords: tuple[str, ...] | None = None
) -> bool:
    configured = keywords or cti_keywords()
    haystack = " ".join(str(value) for value in values if value is not None).casefold()
    return any(keyword in haystack for keyword in configured)
