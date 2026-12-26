"""Offline regression checks. No network or persistent database writes."""
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch
import uuid
import yaml
from fastapi import HTTPException
from api.triage import validate_change,make_rule,deployment_ready,compute,observations
from common.triage import extract,evidence_row,rank,catalog

NOW=datetime.now(timezone.utc)
def message(name="a",text="Phishing emails identified by the security team",days=0):
    return SimpleNamespace(id=uuid.uuid4(),platform="reddit",source=name,raw_text=text,
        metadata_={"iocs":{"domains":["evidence.invalid","github.com"],"ipv4":["127.0.0.1"]}},
        posted_at=NOW-timedelta(days=days),collected_at=NOW)

class TriageTest(TestCase):
    def test_catalog(self):
        self.assertGreater(len(catalog()[0]),500)
        actors,hits=extract("APT29 used PowerShell. Report references T1566.002 and T9999.")
        self.assertTrue(any(e["kind"]=="actor" for e in actors))
        self.assertEqual({h["id"] for h in hits},{"T1059.001","T1566.002"})

    def test_no_inference_from_identity_or_negation(self):
        self.assertEqual(extract("APT29 did not use phishing emails.")[1],[])

    def test_protect_metadata(self):
        m=message()
        m.platform="darkweb"
        self.assertIsNone(evidence_row(m))
        m.platform="reddit"
        m.metadata_["redacted"]=True
        self.assertIsNone(evidence_row(m))

    def test_duplicates_are_not_independent(self):
        a,b=message(),message("b")
        indexed,_=compute([a,b],{},NOW,{})
        self.assertFalse(indexed[str(a.id)]["links"])

    def test_quality_recency_and_shared_signal(self):
        a=evidence_row(message())
        b=evidence_row(message("b","Other report on the same endpoint"))
        c=evidence_row(message("c","Report one year ago",365))
        rank([a,b,c],{"evidence.invalid":["positive"]},{"a":10},NOW)
        self.assertEqual(a["links"],[b["id"]])
        self.assertEqual(a["points"]["source"],10)
        self.assertEqual(a["points"]["reputation"],15)
        self.assertEqual(c["points"]["recency"],0)
        self.assertEqual(a["shared"],["evidence.invalid"])

    def test_reuse_index_and_recalculate_priority(self):
        m=message()
        old,base=compute([m],{},NOW,{})
        new,_=compute([m],{},NOW+timedelta(days=200),base)
        self.assertGreater(old[str(m.id)]["score"],new[str(m.id)]["score"])

    def test_rule_constrained_to_evidence(self):
        row=evidence_row(message())
        with self.assertRaises(HTTPException):
            make_rule(row,"unrelated.invalid")
        rule=yaml.safe_load(make_rule(row,"evidence.invalid"))
        self.assertEqual(rule["status"],"experimental")

    def test_export_is_not_a_maliciousness_verdict(self):
        from stix2 import parse
        row=evidence_row(message("private-source-never-export"))
        row["observables"]+=["CVE-2024-12345","a"*64]
        bundle=parse(observations(row))
        self.assertEqual({o.type for o in bundle.objects},{"file","domain-name","observed-data","note"})
        self.assertNotIn(row["source"],bundle.serialize())

    def test_four_eyes(self):
        for old,action in [("propose","approve"),("link","verify")]:
            prior=SimpleNamespace(state=old,actor_id="A")
            with self.assertRaises(HTTPException):
                validate_change(action,prior,"A","admin")
            with self.assertRaises(HTTPException):
                validate_change(action,prior,"B","analyst")
            validate_change(action,prior,"B","reviewer")

    def test_no_auto_deployment(self):
        with patch.dict("os.environ",{"REDTRACES_AUTH_ENABLED":"false","CTI_DEPLOY_ENABLED":"true"}):
            self.assertFalse(deployment_ready())
            with self.assertRaises(HTTPException):
                validate_change("deploy",SimpleNamespace(state="approve",actor_id="A"),"B","admin")
        with self.assertRaises(HTTPException):
            validate_change("deploy",None,"A","admin")
