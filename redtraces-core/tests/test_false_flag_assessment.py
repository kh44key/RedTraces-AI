import json
from pathlib import Path

from common.false_flag import SIGNALS, assess_false_flag, compare_claim_to_profiles


def _observation(signal_id, direction, *, strength=1.0, reliability=1.0, sources=3):
    return {
        "signal_id": signal_id,
        "direction": direction,
        "evidence_strength": strength,
        "source_reliability": reliability,
        "independent_sources": sources,
        "evidence_refs": ["public-report-1"],
        "note": "Reviewed in source context",
    }


def test_unknown_observations_do_not_create_risk_or_coverage():
    result = assess_false_flag({"observations": [], "ttp_match_score": 0.8})
    assert result["score"] == 0
    assert result["coverage_percent"] == 0
    assert result["disposition"] == "insufficient_evidence"
    assert result["proposal_dampened_ttp_score"] is None


def test_high_spoofability_signal_has_lower_effect_than_network_overlap():
    style = assess_false_flag({"observations": [_observation("style_consistency", "supports_deception")]})
    network = assess_false_flag({"observations": [_observation("network_overlap", "supports_deception")]})
    assert network["score"] > style["score"]


def test_consistency_evidence_offsets_deception_evidence():
    supports = assess_false_flag({"observations": [_observation("network_overlap", "supports_deception")]})
    balanced = assess_false_flag({"observations": [
        _observation("network_overlap", "supports_deception"),
        _observation("claim_evidence", "supports_consistency"),
    ]})
    assert balanced["score"] < supports["score"]


def test_proposal_dampening_requires_half_weighted_coverage():
    result = assess_false_flag({
        "observations": [
            _observation(signal["id"], "inconclusive")
            for signal in SIGNALS
            if signal["id"] in {"network_overlap", "claim_evidence", "cross_platform", "source_reputation"}
        ],
        "ttp_match_score": 0.8,
    })
    assert result["coverage_percent"] >= 50
    assert result["dampening_applied"] is True
    assert result["proposal_dampened_ttp_score"] == 0.8


def test_repeated_signal_entries_are_not_needed_for_coverage():
    result = assess_false_flag({"observations": [
        _observation("account_provenance", "inconclusive"),
        _observation("temporal_pattern", "inconclusive"),
    ]})
    assert result["coverage_percent"] == 16.0
    assert result["score"] == 0


def test_claim_consistency_uses_public_profile_overlap_and_abstains_on_thin_ttps():
    profiles = [
        {"attack_id": "G0001", "name": "Claimed Group", "source_url": "https://attack.mitre.org/groups/G0001/", "techniques": ["T1059", "T1566", "T1071"]},
        {"attack_id": "G0002", "name": "Other Group", "source_url": "https://attack.mitre.org/groups/G0002/", "techniques": ["T1059", "T1105", "T1071"]},
        {"attack_id": "G0003", "name": "Third Group", "source_url": "https://attack.mitre.org/groups/G0003/", "techniques": ["T1204", "T1027"]},
    ]
    thin = compare_claim_to_profiles("G0001", ["T1059", "T1566"], profiles)
    assert thin["disposition"] == "insufficient_ttp_evidence"
    assert thin["score_is_probability"] is False
    assert thin["ranked_profiles"] == []
    result = compare_claim_to_profiles("G0001", ["T1059", "T1566", "T1204"], profiles)
    assert result["claimed_profile"]["matched_count"] == 2
    assert {item["name"] for item in result["other_profile_overlaps"]} >= {"Other Group", "Third Group"}
    assert result["ranked_profiles"][0]["attack_id"] == "G0001"
    assert result["top_candidate_margin_points"] is not None
    assert "not a probability or attribution" in result["interpretation"]


def test_no_profile_overlap_abstains_instead_of_returning_zero_score_tie():
    profiles = [
        {"attack_id": "G0001", "name": "Mapped", "source_url": "https://attack.mitre.org/groups/G0001/", "techniques": ["T1059", "T1566"]},
        {"attack_id": "G0002", "name": "Other", "source_url": "https://attack.mitre.org/groups/G0002/", "techniques": ["T1105"]},
    ]
    result = compare_claim_to_profiles("G0001", ["T1001", "T1002", "T1003"], profiles)
    assert result["disposition"] == "no_documented_profile_overlap"
    assert result["ranked_profiles"] == []
    assert result["other_profile_overlaps"] == []
    assert "not evidence that a group was not involved" in result["interpretation"]


def test_unclaimed_case_ranks_candidates_but_never_returns_attribution():
    profiles = [
        {"attack_id": "G0001", "name": "Mapped A", "source_url": "https://attack.mitre.org/groups/G0001/", "techniques": ["T1059", "T1566", "T1071"]},
        {"attack_id": "G0002", "name": "Mapped B", "source_url": "https://attack.mitre.org/groups/G0002/", "techniques": ["T1059", "T1105"]},
        {"attack_id": "G0003", "name": "Lookup only", "source_url": "https://attack.mitre.org/groups/G0003/", "techniques": []},
    ]
    result = compare_claim_to_profiles(None, ["T1059", "T1566", "T1071"], profiles)
    assert result["disposition"] == "candidate_ranking_only"
    assert result["claimed_profile"] is None
    assert result["ranked_profiles"][0]["attack_id"] == "G0001"
    reference_only = compare_claim_to_profiles("G0003", ["T1059", "T1566", "T1071"], profiles)
    assert reference_only["claimed_profile"] is None
    assert reference_only["claimed_profile_unmapped"] is True


def test_source_quality_and_host_diversity_are_explained_metrics():
    profiles = [
        {"attack_id": "G0001", "name": "Mapped A", "source_url": "https://attack.mitre.org/groups/G0001/", "techniques": ["T1059", "T1566", "T1071"]},
        {"attack_id": "G0002", "name": "Mapped B", "source_url": "https://attack.mitre.org/groups/G0002/", "techniques": ["T1059", "T1105"]},
    ]
    records = [
        {"technique_id": "T1059", "source_url": "https://cisa.gov/report", "source_quality": "government", "observed_date": "2026-01-01"},
        {"technique_id": "T1566", "source_url": "https://vendor.example/report", "source_quality": "vendor_research", "observed_date": "2026-01-01"},
        {"technique_id": "T1071", "source_url": "https://cisa.gov/advisory", "source_quality": "government", "observed_date": "2026-01-01"},
    ]
    result = compare_claim_to_profiles("G0001", ["T1059", "T1566", "T1071"], profiles, records)
    assert result["evidence_record_count"] == 3
    assert result["distinct_source_hosts"] == 2
    assert result["source_quality_percent"] > 80
    assert result["recency_percent"] > 85


def test_unmapped_reference_profiles_are_not_ranked_as_candidates():
    profiles = [
        {"attack_id": "G0001", "name": "Mapped", "source_url": "https://attack.mitre.org/groups/G0001/", "techniques": ["T1059", "T1566", "T1071"]},
        {"attack_id": "G0002", "name": "Lookup only", "source_url": "https://attack.mitre.org/groups/G0002/", "techniques": []},
    ]
    result = compare_claim_to_profiles("G0001", ["T1059", "T1566", "T1071"], profiles)
    assert [item["attack_id"] for item in result["other_profile_overlaps"]] == []


def test_attack_reference_has_unique_sourced_profiles():
    catalog_path = Path(__file__).parents[1] / "common" / "attack_group_profiles.json"
    catalog = json.loads(catalog_path.read_text(encoding="utf-8"))
    profiles = catalog["profiles"]
    assert len(profiles) == 182
    assert len({profile["attack_id"] for profile in profiles}) == len(profiles)
    assert all("attack.mitre.org/groups/" in profile["source_url"] for profile in profiles)
    assert "ATT&CK" in catalog["selection_rule"]
    assert sum(bool(profile["techniques"]) for profile in profiles) == 180
    assert catalog["version"] == "20.0"
    assert set(catalog["domains"]) == {"Enterprise", "ICS", "Mobile"}
    assert {"G1058", "G1059"}.issubset({profile["attack_id"] for profile in profiles})
    assert all(profile["techniques"] for profile in profiles if profile["attack_id"] in {"G1058", "G1059"})
