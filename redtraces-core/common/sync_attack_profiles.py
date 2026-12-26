"""Build a sourced group catalog from MITRE ATT&CK v20 workbooks.

Enterprise, Mobile, and ICS profiles are merged by their global ATT&CK group ID.
This avoids double-counting cross-domain groups while retaining domain-specific
public technique mappings. Groups with no mapped techniques remain listed but
cannot produce a positive technique overlap.
"""

from __future__ import annotations

import json
import argparse
import re
import urllib.request
import xml.etree.ElementTree as ET
import zipfile
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path


VERSION = "20.0"
DOMAINS = {
    "Enterprise": f"https://attack.mitre.org/docs/attack-excel-files/v{VERSION}/enterprise-attack/enterprise-attack-v{VERSION}-groups.xlsx",
    "Mobile": f"https://attack.mitre.org/docs/attack-excel-files/v{VERSION}/mobile-attack/mobile-attack-v{VERSION}-groups.xlsx",
    "ICS": f"https://attack.mitre.org/docs/attack-excel-files/v{VERSION}/ics-attack/ics-attack-v{VERSION}-groups.xlsx",
}
OUTPUT = Path(__file__).with_name("attack_group_profiles.json")
STAGING = Path(__file__).with_name(".attack-groups-source.xlsx")
NAMESPACE = {
    "m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main",
    "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
    "p": "http://schemas.openxmlformats.org/package/2006/relationships",
}
CELL_REF = re.compile(r"^([A-Z]+)\d+$")


def _download(url: str) -> None:
    print(f"Downloading {url} ...", flush=True)
    request = urllib.request.Request(url, headers={"User-Agent": "RedTraces-ATTACK-profile-sync/2.0"})
    with urllib.request.urlopen(request, timeout=240) as response, STAGING.open("wb") as target:
        target.write(response.read())


def _column_index(reference: str) -> int:
    letters = CELL_REF.match(reference).group(1)  # type: ignore[union-attr]
    value = 0
    for character in letters:
        value = value * 26 + ord(character) - ord("A") + 1
    return value - 1


def _sheets(archive: zipfile.ZipFile) -> dict[str, str]:
    workbook = ET.fromstring(archive.read("xl/workbook.xml"))
    relationships = ET.fromstring(archive.read("xl/_rels/workbook.xml.rels"))
    targets = {entry.attrib["Id"]: entry.attrib["Target"] for entry in relationships.findall("p:Relationship", NAMESPACE)}
    return {
        sheet.attrib["name"]: "xl/" + targets[sheet.attrib["{" + NAMESPACE["r"] + "}id"]].lstrip("/")
        for sheet in workbook.findall("m:sheets/m:sheet", NAMESPACE)
    }


def _rows(archive: zipfile.ZipFile, sheet_path: str, shared: list[str]) -> list[list[str]]:
    root = ET.fromstring(archive.read(sheet_path))
    output: list[list[str]] = []
    for row in root.findall("m:sheetData/m:row", NAMESPACE):
        values: list[str] = []
        for cell in row.findall("m:c", NAMESPACE):
            index = _column_index(cell.attrib["r"])
            while len(values) <= index:
                values.append("")
            value = cell.find("m:v", NAMESPACE)
            if value is None:
                continue
            raw = value.text or ""
            values[index] = shared[int(raw)] if cell.attrib.get("t") == "s" else raw
        output.append(values)
    return output


def _table(archive: zipfile.ZipFile, path: str, shared: list[str]) -> list[dict[str, str]]:
    rows = _rows(archive, path, shared)
    if not rows:
        return []
    headers = rows[0]
    return [
        {headers[index]: value for index, value in enumerate(row) if index < len(headers) and headers[index]}
        for row in rows[1:]
        if any(row)
    ]


def build() -> dict:
    profile_by_id: dict[str, dict] = {}
    technique_evidence: dict[str, dict[str, dict]] = defaultdict(dict)

    for domain, url in DOMAINS.items():
        _download(url)
        try:
            with zipfile.ZipFile(STAGING) as archive:
                shared_root = ET.fromstring(archive.read("xl/sharedStrings.xml"))
                shared = ["".join(text.text or "" for text in item.findall(".//m:t", NAMESPACE)) for item in shared_root.findall("m:si", NAMESPACE)]
                sheets = _sheets(archive)
                groups = _table(archive, sheets["groups"], shared)
                mappings = _table(archive, sheets["techniques used"], shared)
        finally:
            STAGING.unlink(missing_ok=True)

        for group in groups:
            attack_id = group.get("ID", "")
            if not re.fullmatch(r"G\d{4}", attack_id):
                continue
            profile = profile_by_id.setdefault(attack_id, {
                "attack_id": attack_id,
                "stix_id": group.get("STIX ID", ""),
                "name": group.get("name", "Unknown group"),
                "associated_names": [],
                "description": group.get("description", ""),
                "source_url": group.get("url", f"https://attack.mitre.org/groups/{attack_id}/"),
                "modified": group.get("last modified", ""),
                "domains": [],
            })
            if domain not in profile["domains"]:
                profile["domains"].append(domain)
            if not profile.get("description") and group.get("description"):
                profile["description"] = group["description"]
            for alias in group.get("associated groups", "").split(","):
                alias = alias.strip()
                if alias and alias != profile["name"] and alias not in profile["associated_names"]:
                    profile["associated_names"].append(alias)

        for mapping in mappings:
            attack_id = mapping.get("source ID", "")
            technique_id = mapping.get("target ID", "")
            if (
                attack_id not in profile_by_id
                or mapping.get("mapping type") != "uses"
                or mapping.get("source type") != "group"
                or mapping.get("target type") != "technique"
                or not re.fullmatch(r"T\d{4}(?:\.\d{3})?", technique_id)
            ):
                continue
            entry = technique_evidence[attack_id].setdefault(technique_id, {
                "id": technique_id,
                "name": mapping.get("target name", ""),
                "url": "https://attack.mitre.org/techniques/" + technique_id.replace(".", "/") + "/",
                "reported_behavior": mapping.get("mapping description", "") or "Public ATT&CK uses relationship; consult the source report for case-specific evidence.",
                "domain": domain,
            })
            if domain not in entry["domain"].split(", "):
                entry["domain"] += ", " + domain

    profiles = []
    for attack_id, profile in profile_by_id.items():
        evidence = sorted(technique_evidence.get(attack_id, {}).values(), key=lambda row: (int(row["id"][1:].split(".")[0]), row["id"]))
        profile["domains"].sort()
        profile["associated_names"].sort(key=str.casefold)
        profile["technique_evidence"] = evidence
        profile["techniques"] = [row["id"] for row in evidence]
        profile["technique_count"] = len(evidence)
        profile["profile_basis"] = f"MITRE ATT&CK v{VERSION} public group-to-technique uses relationships across {', '.join(profile['domains'])}"
        profile["caveat"] = "Reported associations are incomplete, non-exclusive, and do not prove attribution. Profiles without mapped techniques are listed for reference but cannot score a positive technique overlap."
        profiles.append(profile)

    profiles.sort(key=lambda item: (-item["technique_count"], item["name"].casefold(), item["attack_id"]))
    if len(profiles) < 180 or len({item["attack_id"] for item in profiles}) != len(profiles):
        raise RuntimeError(f"Expected at least 180 unique ATT&CK groups; found {len(profiles)}")

    return {
        "version": VERSION,
        "domains": sorted(DOMAINS),
        "source": f"MITRE ATT&CK v{VERSION} Groups and Techniques Used workbooks: Enterprise, Mobile, and ICS",
        "source_url": "https://attack.mitre.org/resources/attack-data-and-tools/",
        "source_urls": DOMAINS,
        "license": "CC BY 4.0; cite MITRE ATT&CK",
        "selection_rule": "All unique intrusion-set profiles with a public ATT&CK group ID across Enterprise, Mobile, and ICS; shared groups are merged by ATT&CK ID. Profiles without public technique mappings are retained but cannot produce positive technique overlap.",
        "ranking_caveat": "ATT&CK includes state-linked, financially motivated, and other tracked intrusion sets; ordering measures public documentation coverage only, not capability, severity, identity, or attribution confidence.",
        "retrieved_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "profiles": profiles,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="download pinned workbooks and fail if the committed catalog differs")
    args = parser.parse_args()
    artifact = build()
    if args.check:
        current = json.loads(OUTPUT.read_text(encoding="utf-8")) if OUTPUT.exists() else {}
        artifact.pop("retrieved_at_utc", None)
        current.pop("retrieved_at_utc", None)
        if artifact != current:
            raise SystemExit("Pinned ATT&CK source data differs from committed catalog; review and regenerate the catalog.")
        print(f"Catalog matches pinned ATT&CK v{VERSION}: {len(artifact['profiles'])} unique profiles")
    else:
        artifact["retrieved_at_utc"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
        OUTPUT.write_text(json.dumps(artifact, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"Wrote {len(artifact['profiles'])} unique profiles to {OUTPUT}")
    print(f"Profiles with TTP mappings: {sum(bool(item['techniques']) for item in artifact['profiles'])}")
    print(f"Domains: {', '.join(DOMAINS)} · ATT&CK v{VERSION}")
