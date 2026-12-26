"""Shared, local keyword vocabulary for public security bulletin collection."""
import re

GROUPS = {
    "Regional": "NADRA|Air University",
    "Intelligence": "CTI|cyberspace|cybersecurity|cybercrime|cybernetics|cyberterrorism|cyberwar|darknet|espionage|piracy|stalking|defacement",
    "Network": "internet|network|intranet|extranet|firewall|VPN|SSL|TLS|HTTPS|SSH|PKI|DNS|IP address|MAC address|DHCP|TCP/IP|OSI model|air gap|firmware",
    "Privacy": "encryption|cryptography|decryption|hashing|identity theft|data breach",
    "Malware": "fileless malware|malware|ransomware|spyware|adware|trojan|virus|worm|rootkit|keylogger|botnet|cryptojacking|scareware|backdoor",
    "Incidents": "APT|zero-day|vulnerability|exploit|attack vector|phishing|spear phishing|social engineering|spoofing|MITM|DDoS|DoS|brute force|SQL injection|XSS|code injection|clickjacking|DNS exfiltration|SIM swapping|sniffing|spam|privilege escalation",
    "Defence": "honeypot|sandbox|SIEM|SOAR|SOC|EDR|DLP|IAM|IPS|IDS|WAF|MFA|2FA|FIDO|authentication|authorization|patch management|penetration testing|incident response|threat hunting|digital forensics|zero trust|endpoint security|cloud security|hacker|sysadmin|telemetry|bot",
}
def term_pattern(term):
    value=re.escape(term).replace(r"\ ", r"[\s_-]+").replace(r"\-", r"[\s_-]?")
    if term=="vulnerability":return r"vulnerabilit(?:y|ies)"
    if term=="virus":return r"virus(?:es)?"
    if term=="IP address" or term=="MAC address":return value+"(?:es)?"
    if term=="cybersecurity":return r"cyber[\s_-]?security"
    if term=="Air University":return r"air[\s_-]*university"
    if term in ("DoS","IDS","IPS","SOAR","IAM","APT","SOC"):return "(?-i:"+value+")"
    if term in ("exploit","hacker","bot","firewall","worm","rootkit","keylogger","trojan","network","honeypot","botnet","sysadmin"):return value+"s?"
    return value

def compile_group(items):
    return re.compile(r"(?<![^\W_])(?:"+"|".join(map(term_pattern,items))+r")(?![^\W_])",re.I)
PATTERNS=[(group,compile_group(terms.split('|'))) for group,terms in GROUPS.items()]
TERMS=[(term,compile_group([term])) for items in GROUPS.values() for term in items.split('|')]
LINK=re.compile(r"(?:https?://|www\.|t\.me/)\S+",re.I)

def topic(text,primary=()):
    value=LINK.sub(" ",text)
    for group,pattern in [*primary,*PATTERNS]:
        if pattern.search(value):return group
    return None
