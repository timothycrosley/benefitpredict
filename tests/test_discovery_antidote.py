import json
import unittest
from unittest.mock import patch

from scripts.discovery_antidote import check_pdf, group_references, plans


def row(pid, document):
    return {
        "plan_id_type": "HIOS-PLAN-ID",
        "plan_id": pid,
        "years": [2027],
        "network": [{"network_tier": "TIERTWO"}, {"network_tier": "TIERONE"}],
        "summary_url": f"https://antidotehealth.com/assets/docs/27/m-27-oh-en-ifp-sbc-{document}-01-s-test-on.pdf",
    }


class TestAntidote(unittest.TestCase):
    def test_url_rotation(self):
        a, b = "31981OH0010010", "31981OH0010020"
        issuer, by_document = plans([row(a, b), row(b, a)], "OH")
        self.assertEqual(by_document[a], (issuer[b]["summary_url"], "01"))
        for bad in (
            [row(a, b)],
            [row(a, b), row(b, b)],
            [row(a, a) | {"years": [2026]}],
        ):
            with self.assertRaises(ValueError):
                plans(bad, "OH")

    @patch("scripts.discovery_antidote.digest", return_value="sha")
    @patch("scripts.discovery_antidote.subprocess.check_output")
    def test_document_must_match(self, read, _):
        pid = "31981OH0010010"
        read.return_value = f"m-27-oh-en-ifp-sbc-{pid}-01-b-standard--on\n01/01/2027-12/31/2027\nAntidote Health Plan of Ohio: Bronze Standard"
        check_pdf("doc", "sha", pid, "01", "Bronze")
        for arg in [
            (pid, "00", "Bronze"),
            (pid, "01", "Gold"),
            ("31981OH0010020", "01", "Bronze"),
        ]:
            with self.assertRaises(ValueError):
                check_pdf("doc", "sha", *arg)

    def test_group_references(self):
        doc = {
            "plan_id_type": "ein",
            "plan_id": "341874064",
            "plan_market_type": "group",
            "plan_name": "Antidote",
            "last_updated_on": "2026-12-01",
            "version": "v2.2.0",
            "provider_references": [
                {
                    "network_name": ["Antidote"],
                    "provider_groups": [{"npi": [0, 1234567890, 1234567890]}],
                }
            ],
            "in_network": [],
        }
        raw = json.dumps(doc).encode()
        self.assertEqual(group_references(raw), (1, {1234567890}))
        for bad in [raw[:50], raw.replace(b'"group"', b'"individual"')]:
            with self.assertRaises(ValueError):
                group_references(bad)
