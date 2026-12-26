"""Explainable, analyst-entered false-flag hypothesis triage.

This is a transparent heuristic for research triage, not a calibrated probability
and not an actor-attribution engine. Unknown observations contribute no evidence.
"""

from __future__ import annotations

from math import log2
import re
from typing import Any
from datetime import date, datetime, timezone
from urllib.parse import urlparse


SIGNALS: tuple[dict[str, Any], ...] = (
    {"id": "account_provenance", "label": "Account provenance and age", "weight": 0.08, "spoofability": 0.75},
    {"id": "temporal_pattern", "label": "Temporal / posting pattern", "weight": 0.08, "spoofability": 0.65},
    {"id": "language_pattern", "label": "Language / locale consistency", "weight": 0.08, "spoofability": 0.80},
    {"id": "network_overlap", "label": "Infrastructure / network overlap", "weight": 0.18, "spoofability": 0.45},
    {"id": "style_consistency", "label": "Communication-style consistency", "weight": 0.10, "spoofability": 0.85},
    {"id": "claim_evidence", "label": "Claim-to-evidence consistency", "weight": 0.18, "spoofability": 0.55},
    {"id": "cross_platform", "label": "Cross-platform consistency", "weight": 0.15, "spoofability": 0.60},
    {"id": "source_reputation", "label": "Source history / reputation", "weight": 0.15, "spoofability": 0.70},
)

MIN_COVERAGE_FOR_DAMPENING = 0.50
ATTACK_ID = re.compile(r"^T\d{4}(?:\.\d{3})?$")


def _independence_factor(count: int) -> float:
    """Diminishing returns; repeated copies are not independent corroboration."""
    return min(1.0, log2(max(1, count) + 1) / log2(4))


def assess_false_flag(payload: dict[str, Any]) -> dict[str, Any]:
    """Score analyst-entered observations and return a fully explainable result."""
    observations = {item["signal_id"]: item for item in payload["observations"]}
    components: list[dict[str, Any]] = []
    score = 0.0
    coverage = 0.0

    for definition in SIGNALS:
        observation = observations.get(definition["id"], {"direction": "unknown"})
        direction = observation["direction"]
        component = {
            **definition,
            "direction": direction,
            "evidence_strength": observation.get("evidence_strength", 0.0),
            "source_reliability": observation.get("source_reliability", 0.0),
            "independent_sources": observation.get("independent_sources", 0),
            "evidence_refs": observation.get("evidence_refs", []),
            "note": observation.get("note", ""),
            "contribution": 0.0,
        }
        if direction != "unknown":
            coverage += definition["weight"]
        if direction in {"supports_deception", "supports_consistency"}:
            strength = component["evidence_strength"] * component["source_reliability"]
            strength *= _independence_factor(component["independent_sources"])
            strength *= 1.0 - definition["spoofability"]
            contribution = definition["weight"] * strength
            if direction == "supports_consistency":
                contribution *= -1.0
            component["contribution"] = round(contribution, 4)
            score += contribution
        components.append(component)

    score = max(0.0, min(1.0, score))
    coverage = max(0.0, min(1.0, coverage))
    baseline = payload.get("ttp_match_score")
    adjusted = None
    if baseline is not None and coverage >= MIN_COVERAGE_FOR_DAMPENING:
        adjusted = round(baseline * (1.0 - score), 4)

    if coverage < MIN_COVERAGE_FOR_DAMPENING:
        disposition = "insufficient_evidence"
    elif score >= 0.30:
        disposition = "review_deception_hypothesis"
    elif score >= 0.12:
        disposition = "mixed_or_inconclusive"
    else:
        disposition = "no_strong_deception_signal"

    return {
        "assessment_type": "false_flag_hypothesis_triage",
        "score": round(score, 4),
        "score_percent": round(score * 100, 1),
        "evidence_coverage": round(coverage, 4),
        "coverage_percent": round(coverage * 100, 1),
        "disposition": disposition,
        "baseline_ttp_match_score": baseline,
        "proposal_dampened_ttp_score": adjusted,
        "dampening_applied": adjusted is not None,
        "components": components,
        "limitations": [
            "Heuristic triage index; it is not a probability or a validated likelihood ratio.",
            "Social, linguistic, and temporal signals are easy to imitate and may have benign explanations.",
            "Unknown or unavailable signals are not treated as evidence for either hypothesis.",
            "This assessment cannot identify a real person, group, or state actor.",
            "A human analyst must validate source provenance, alternative explanations, and cited evidence.",
        ],
    }


def compare_claim_to_profiles(
    claimed_attack_id: str | None,
    observed_techniques: list[str],
    profiles: list[dict[str, Any]],
    evidence_records: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Compare observed TTP IDs with ATT&CK's public group associations.

    The weighted overlap is a retrieval/consistency aid only. It is not an
    attribution score: ATT&CK technique associations are incomplete, TTPs are
    reusable, and the dataset does not encode exclusivity or likelihoods.
    """
    by_id = {profile["attack_id"].strip().upper(): profile for profile in profiles}
    claimed = by_id.get(claimed_attack_id.strip().upper()) if claimed_attack_id else None
    if claimed_attack_id and not claimed:
        raise ValueError("Unknown or unavailable claimed ATT&CK group")

    observed = {value.strip().upper() for value in observed_techniques}
    if not observed or any(not ATTACK_ID.fullmatch(value) for value in observed):
        raise ValueError("Observed techniques must be valid ATT&CK IDs such as T1059 or T1059.001")
    scoreable_profiles = [profile for profile in profiles if profile.get("techniques")]
    groups = max(1, len(scoreable_profiles))
    frequency: dict[str, int] = {}
    for profile in scoreable_profiles:
        for technique in set(profile.get("techniques", [])):
            frequency[technique] = frequency.get(technique, 0) + 1

    def idf(technique: str) -> float:
        # Weight rarer reported techniques more, without calling them unique.
        return 1.0 + log2((groups + 1) / (frequency.get(technique, 0) + 1))

    quality_weights = {
        "government": 1.0,
        "peer_reviewed": 0.95,
        "vendor_research": 0.85,
        "reputable_media": 0.7,
        "unverified": 0.4,
    }
    evidence_by_technique: dict[str, list[dict[str, Any]]] = {}
    for record in evidence_records or []:
        technique = str(record.get("technique_id", "")).strip().upper()
        if technique not in observed:
            continue
        evidence_by_technique.setdefault(technique, []).append(record)

    def recency(record: dict[str, Any]) -> float:
        raw_date = record.get("observed_date")
        if isinstance(raw_date, datetime):
            observed_date = raw_date.date()
        elif isinstance(raw_date, date):
            observed_date = raw_date
        else:
            try:
                observed_date = date.fromisoformat(str(raw_date))
            except (TypeError, ValueError):
                return 0.5
        age_years = max(0.0, (date.today() - observed_date).days / 365.25)
        return max(0.5, 2 ** (-age_years / 5))

    def evidence_weight(technique: str) -> float:
        records = evidence_by_technique.get(technique, [])
        if not records:
            return 1.0
        return max(
            quality_weights.get(str(record.get("source_quality", "unverified")), 0.4)
            * recency(record)
            for record in records
        )

    def rank(profile: dict[str, Any]) -> dict[str, Any]:
        known = set(profile.get("techniques", []))
        matches = sorted(observed & known)
        observed_weight = sum(idf(technique) * evidence_weight(technique) for technique in observed)
        matched_weight = sum(idf(technique) * evidence_weight(technique) for technique in matches)
        weighted_overlap = matched_weight / observed_weight if observed_weight else 0.0
        return {
            "attack_id": profile["attack_id"],
            "name": profile["name"],
            "source_url": profile["source_url"],
            "profile_technique_count": len(known),
            "matched_techniques": matches,
            "matched_count": len(matches),
            "observed_coverage_percent": round(100 * len(matches) / max(1, len(observed)), 1),
            "weighted_observed_overlap_percent": round(100 * weighted_overlap, 1),
        }

    claim_result = rank(claimed) if claimed and claimed.get("techniques") else None
    ranked_all = [rank(profile) for profile in scoreable_profiles]
    ranked_all.sort(
        key=lambda item: (-item["weighted_observed_overlap_percent"], -item["matched_count"], item["attack_id"]),
    )
    overlapping_profiles = [item for item in ranked_all if item["matched_count"] > 0]
    # Do not manufacture a "best" candidate from one or two common TTPs.
    mapped = observed.intersection(frequency)
    # A single common match plus two undocumented IDs cannot establish a ranking.
    rankable = len(mapped) >= 3
    ranked = overlapping_profiles if rankable else []
    alternatives = [
        item for item in ranked
        if (not claimed or item["attack_id"] != claimed["attack_id"]) and item["matched_count"] > 0
    ][:5]
    if len(observed) < 3 or (overlapping_profiles and not rankable):
        disposition = "insufficient_ttp_evidence"
    elif not ranked:
        disposition = "no_documented_profile_overlap"
    elif not claimed or not claimed.get("techniques"):
        disposition = "candidate_ranking_only"
    elif claim_result and claim_result["matched_count"] == 0:
        disposition = "claim_has_weak_profile_overlap"
    elif claim_result and claim_result["weighted_observed_overlap_percent"] >= 60:
        disposition = "claim_has_profile_overlap"
    elif claim_result and claim_result["weighted_observed_overlap_percent"] >= 25:
        disposition = "mixed_or_inconclusive"
    else:
        disposition = "claim_has_weak_profile_overlap"

    top_margin = None
    if len(ranked) >= 2:
        top_margin = round(
            ranked[0]["weighted_observed_overlap_percent"]
            - ranked[1]["weighted_observed_overlap_percent"],
            1,
        )
    interpretation = (
        "Ranking requires three distinct techniques documented in the group catalog."
        if disposition == "insufficient_ttp_evidence" else
        "No profile in this reference set documents overlap with the entered techniques. This is not evidence that a group was not involved."
        if not ranked else
        "Candidates are ordered by weighted overlap with the entered techniques. This is a source-dependent retrieval aid, not a probability or attribution. Review the evidence and close alternatives."
    )
    if top_margin == 0:
        interpretation += " Multiple groups share the leading score. Display order cannot resolve the tie."
    selected_records = [max(records, key=lambda record: quality_weights.get(str(record.get("source_quality", "unverified")), 0.4) * recency(record)) for records in evidence_by_technique.values() if records]
    source_quality_percent = round(100 * sum(quality_weights.get(str(record.get("source_quality", "unverified")), 0.4) for record in selected_records) / max(1, len(selected_records)))
    recency_percent = round(100 * sum(recency(record) for record in selected_records) / max(1, len(selected_records)))
    source_hosts = {
        urlparse(str(record.get("source_url", ""))).hostname.lower()
        for record in (evidence_records or [])
        if urlparse(str(record.get("source_url", ""))).hostname
    }

    return {
        "assessment_type": "claimed_actor_ttp_consistency",
        "claimed_profile": claim_result,
        "claimed_profile_unmapped": bool(claimed and not claimed.get("techniques")),
        "other_profile_overlaps": alternatives,
        "ranked_profiles": ranked[:10],
        "top_candidate_margin_points": top_margin,
        "unmapped_techniques": sorted(observed - mapped),
        "tied_leaders": [item["attack_id"] for item in ranked
                         if item["weighted_observed_overlap_percent"] == ranked[0]["weighted_observed_overlap_percent"]] if top_margin == 0 else [],
        "evidence_record_count": len(evidence_records or []),
        "source_quality_percent": source_quality_percent,
        "recency_percent": recency_percent,
        "distinct_source_hosts": len(source_hosts),
        "observed_technique_count": len(observed),
        "disposition": disposition,
        "score_is_probability": False,
        "interpretation": interpretation,
        "limitations": [
            "MITRE group technique lists represent publicly reported associations, not complete or exclusive fingerprints.",
            "Techniques are reusable, may be copied or framed, and can be absent from reporting.",
            "ATT&CK group aliases and names may overlap across vendors; review original citations and dates.",
            "The weighted overlap is not a calibrated probability, likelihood ratio, or attribution confidence.",
            "Fewer than three observed techniques are treated as insufficient evidence; analysts should also evaluate infrastructure, chronology, victimology, malware/tooling, and alternative hypotheses.",
        ],
    }
