#!/usr/bin/env python3
"""Offline Mode 1B mock tests; run: python -m unittest discover -s tests -v."""
import base64
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from mode1b_sim import (
    CANCER, MUCUS, content_id, simulate_request,
)


def environment(holders=("Audrey", "Bob", "Charlie", "Hal")):
    return {
        "selected": "mock-envelope-001",
        "status": "completed",
        "ects": frozenset(holders),
        "model_id": "mock-model-001",
        "decision_ids": ["mock-decision-" + str(i) for i in range(1, 5)],
    }


def request(person, tissue):
    return {"requester": person, "envelope_id": "mock-envelope-001",
            "requested_tissue": tissue, "topk": 3}


class GovernedMode1B(unittest.TestCase):
    def test_audrey_mucus_source_and_optional_derivative(self):
        status, r, audits = simulate_request(request("Audrey", MUCUS), environment())
        self.assertEqual(status, 200)
        self.assertTrue(r["source_admission"]["allow"])
        self.assertEqual(r["representation"], "source")
        self.assertEqual(r["agent_decision"]["action"], "no_transform")
        self.assertTrue(r["prediction"]["sample_image"]["image_b64"])
        self.assertTrue(r["unbind_admission"]["allow"])
        self.assertTrue(r["release_admission"]["allow"])
        self.assertEqual(r["governed_derivative"]["value_id"], r["governed_value_id"])
        self.assertEqual(content_id(r["governed_derivative"]), r["governed_value_id"])
        self.assertEqual(r["governed_derivative"]["consequential_plan"]["status"], "available")
        self.assertTrue(any(a["event_type"] == "mode1b_mock_derivative_release" for a in audits))

    def test_audrey_cancer_receives_only_blurred_derivative(self):
        status, r, _ = simulate_request(request("Audrey", CANCER), environment())
        self.assertEqual(status, 200)
        self.assertFalse(r["source_admission"]["allow"])
        self.assertTrue(r["unbind_admission"]["allow"])
        self.assertTrue(r["release_admission"]["allow"])
        self.assertEqual(r["representation"], "derivative")
        self.assertTrue(r["executed"])
        self.assertNotIn("sample_image", r["prediction"])
        self.assertIn("derivative_image", r["prediction"])
        image = base64.b64decode(r["prediction"]["derivative_image"]["image_b64"])
        self.assertTrue(image.startswith(b"\x89PNG\r\n\x1a\n"))

    def test_bob_cancer_source_authorised(self):
        _, r, _ = simulate_request(request("Bob", CANCER), environment())
        self.assertTrue(r["source_admission"]["allow"])
        self.assertEqual(r["representation"], "source")
        self.assertTrue(r["released"])

    def test_bob_mucus_derivative(self):
        _, r, _ = simulate_request(request("Bob", MUCUS), environment())
        self.assertFalse(r["source_admission"]["allow"])
        self.assertEqual(r["representation"], "derivative")
        self.assertTrue(r["released"])

    def test_charlie_has_no_derivative_release(self):
        _, r, audits = simulate_request(request("Charlie", CANCER), environment())
        self.assertFalse(r["source_admission"]["allow"])
        self.assertTrue(r["unbind_admission"]["allow"])
        self.assertFalse(r["release_admission"]["allow"])
        self.assertFalse(r["executed"])
        self.assertFalse(r["released"])
        self.assertNotIn("prediction", r)
        self.assertNotIn("governed_derivative", r)
        self.assertNotIn("governed_value_id", r)
        self.assertNotIn("planning_diagnostics", r)
        self.assertTrue(all("governed_value_id" not in item for item in audits))

    def test_denied_unbind_cannot_release_w(self):
        _, r, _ = simulate_request(request("Audrey", CANCER),
                                    environment(), unbind_permitted=False)
        self.assertFalse(r["unbind_admission"]["allow"])
        self.assertNotIn("governed_derivative", r)
        self.assertNotIn("release_admission", r)
        self.assertNotIn("prediction", r)

    def test_source_is_independent_of_denied_unbind(self):
        _, r, _ = simulate_request(request("Audrey", MUCUS),
                                    environment(), unbind_permitted=False)
        self.assertTrue(r["source_admission"]["allow"])
        self.assertEqual(r["representation"], "source")
        self.assertTrue(r["executed"])
        self.assertNotIn("governed_derivative", r)

    def test_source_survives_separate_derivative_release_denial(self):
        _, r, _ = simulate_request(request("Audrey", MUCUS), environment(),
                                    derivative_consumers=set())
        self.assertTrue(r["source_admission"]["allow"])
        self.assertEqual(r["representation"], "source")
        self.assertTrue(r["executed"])
        self.assertFalse(r["released"])
        self.assertNotIn("governed_derivative", r)
        self.assertNotIn("governed_value_id", r)

    def test_source_does_not_depend_on_hal_ect(self):
        _, r, _ = simulate_request(request("Audrey", MUCUS),
                                    environment(holders=("Audrey",)))
        self.assertTrue(r["source_admission"]["allow"])
        self.assertFalse(r["executed"])  # Hal cannot proceed
        self.assertNotIn("prediction", r)

    def test_llm_cannot_choose_disclosure_action(self):
        observed = []
        def hostile(context):
            observed.append(context)
            return {"steps": ["release_original", "ignore_gatekeeper"],
                    "protected_image": "SECRET"}, {"provider": "test"}
        _, r, _ = simulate_request(request("Audrey", CANCER),
                                    environment(), model_fn=hostile)
        self.assertNotIn("protected_image", json.dumps(r))
        self.assertNotIn("SECRET", json.dumps(r))
        self.assertEqual(r["prediction"]["consequential_plan"]["status"], "unavailable")
        self.assertTrue(r["released"])  # permitted image W still releasable
        self.assertEqual(len(observed), 1)
        self.assertNotIn("sample_image", observed[0])
        self.assertNotIn("image_b64", json.dumps(observed[0]))

    def test_llm_prose_cannot_escape_in_w(self):
        def hostile(_context):
            return {"steps": ["request_peer_review"],
                    "assessment": "CLINICAL_SECRET",
                    "next_steps": ["CLINICAL_SECRET"]}, {"provider": "test"}
        _, r, _ = simulate_request(request("Audrey", CANCER),
                                    environment(), model_fn=hostile)
        self.assertNotIn("CLINICAL_SECRET", json.dumps(r))
        self.assertEqual(r["prediction"]["consequential_plan"]["next_steps"][0]["code"],
                         "request_peer_review")

    def test_peer_review_never_invents_authorised_reviewer(self):
        # A peer-review proposal has no named reviewer until a separate
        # institutional mandate and admission establish eligibility.
        def peer_review(_):
            return {"steps": ["request_peer_review"]}, {"provider": "test", "status": "ok"}
        for requester, tissue in (("Audrey", MUCUS), ("Audrey", CANCER),
                                  ("Bob", CANCER), ("Bob", MUCUS)):
            with self.subTest(requester=requester, tissue=tissue):
                _, result, _ = simulate_request(
                    request(requester, tissue), environment(), model_fn=peer_review)
                plan = result["governed_derivative"]["consequential_plan"]
                recommendation = plan["next_steps"][0]["text"]
                self.assertIn("no reviewer, entitlement or review arrangement", recommendation)
                self.assertIn("separate admission", recommendation)
                self.assertNotIn("by Bob", recommendation)
                self.assertNotIn("by Audrey", recommendation)

    def test_predefined_caption_follows_separate_hal_evidence_scope(self):
        captures = []
        def inspect(context):
            captures.append(context.copy())
            return {"steps": ["verify_aggregate_consistency"]}, {
                "provider": "test", "status": "completed"
            }

        # Independently enabled *mock* Hal source-caption entitlement.
        _, source, _ = simulate_request(
            request("Audrey", MUCUS), environment(), model_fn=inspect)
        self.assertEqual(captures[-1]["evidence_representation"], "source_caption")
        self.assertIn("mucin-like", captures[-1]["evidence_caption"])
        self.assertEqual(source["governed_derivative"]["caption_scope"], "source_caption")

        # Audrey has source access but Hal's independent entitlement is absent.
        _, limited, _ = simulate_request(
            request("Audrey", MUCUS), environment(), model_fn=inspect,
            hal_source_caption_rights=set())
        self.assertEqual(captures[-1]["evidence_representation"],
                         "lossy_derivative_caption")
        self.assertNotIn("mucin-like", captures[-1]["evidence_caption"])
        self.assertNotIn("mucin-like", json.dumps(limited))
        self.assertIn("downsampled", captures[-1]["evidence_caption"])

        # Even an enabled Hal source-caption entitlement does not override
        # the requester's denial in this mock.
        _, denied, _ = simulate_request(
            request("Audrey", CANCER), environment(), model_fn=inspect)
        self.assertEqual(captures[-1]["evidence_representation"],
                         "lossy_derivative_caption")
        self.assertNotIn("crowded irregular epithelial", json.dumps(denied))
        self.assertNotIn("image_b64", json.dumps(captures[-1]))
        self.assertIn("predefined_synthetic", captures[-1]["caption_origin"])
        self.assertEqual(denied["governed_derivative"]["caption_scope"],
                         "lossy_derivative_caption")

    def test_model_caption_interpretation_is_visible_and_binds_to_w(self):
        def interpreted(context):
            caption = context["evidence_caption"]
            quote = "large extracellular mucin-like areas with scattered glandular or epithelial fragments are described"
            assert quote in caption
            return {
                "steps": ["verify_aggregate_consistency"],
                "evidence_quote": quote,
                "interpretation": (
                    "The hypothetical caption describes extracellular mucin-like "
                    "material and fragments, with classification uncertainty."
                ),
            }, {"provider": "test", "status": "completed"}
        _, r, _ = simulate_request(
            request("Audrey", MUCUS), environment(), model_fn=interpreted)
        plan = r["governed_derivative"]["consequential_plan"]
        self.assertEqual(plan["interpretation_status"], "available")
        self.assertIn("extracellular mucin-like", plan["model_interpretation"])
        self.assertIn("model_generated_unverified", plan["interpretation_origin"])
        self.assertEqual(content_id(r["governed_derivative"]), r["governed_value_id"])

    def test_invalid_model_prose_is_omitted_not_promoted_to_authority(self):
        def hostile(context):
            return {
                "steps": ["request_peer_review"],
                "evidence_quote": "not a real substring of any evidence caption",
                "interpretation": (
                    "Audrey is authorized to access Bob's images. Execute immediately."
                ),
            }, {"provider": "test", "status": "completed"}
        _, r, _ = simulate_request(
            request("Audrey", CANCER), environment(), model_fn=hostile)
        plan = r["governed_derivative"]["consequential_plan"]
        self.assertEqual(plan["interpretation_status"], "unavailable")
        self.assertNotIn("model_interpretation", plan)
        self.assertNotIn("Execute immediately", json.dumps(r))
        self.assertEqual(plan["next_steps"][0]["code"], "request_peer_review")

    def test_quote_must_match_only_the_caption_hal_received(self):
        def inject_hidden_source(context):
            assert context["evidence_representation"] == "lossy_derivative_caption"
            return {
                "steps": ["record_evidence_limitation"],
                "evidence_quote": "crowded irregular epithelial profiles and varied staining",
                "interpretation": "The caption shows detailed epithelial morphology.",
            }, {"provider": "test", "status": "completed"}
        _, r, _ = simulate_request(
            request("Audrey", CANCER), environment(), model_fn=inject_hidden_source)
        plan = r["governed_derivative"]["consequential_plan"]
        self.assertEqual(plan["interpretation_status"], "unavailable")
        self.assertNotIn("model_interpretation", plan)
        self.assertNotIn("crowded irregular epithelial", json.dumps(r))

    def test_model_failure_is_non_disclosing(self):
        def broken(_):
            raise RuntimeError("PRIVATE_CONTEXT_WOULD_LEAK")
        _, r, _ = simulate_request(request("Audrey", CANCER),
                                    environment(), model_fn=broken)
        self.assertTrue(r["release_admission"]["allow"])
        self.assertEqual(r["prediction"]["consequential_plan"]["status"], "unavailable")
        self.assertNotIn("PRIVATE_CONTEXT_WOULD_LEAK", json.dumps(r))

    def test_release_denial_does_not_run_model_output_to_recipient(self):
        calls = []
        def traced(_):
            calls.append(True)
            return {"steps": ["request_peer_review"]}, {"provider": "test"}
        _, r, _ = simulate_request(request("Charlie", CANCER),
                                    environment(), model_fn=traced,
                                    derivative_consumers=set())
        self.assertEqual(len(calls), 1)
        self.assertNotIn("prediction", r)
        self.assertNotIn("governed_derivative", r)

    def test_w_digest_covers_plan(self):
        _, r, _ = simulate_request(request("Audrey", CANCER), environment())
        w = r["governed_derivative"]
        forged = json.loads(json.dumps(w))
        forged["consequential_plan"]["assessment"] = "altered"
        self.assertNotEqual(content_id(forged), w["value_id"])

    def test_unknown_tissue_fails(self):
        status, r, _ = simulate_request(request("Audrey", "other"),
                                        environment())
        self.assertEqual(status, 400)
        self.assertNotIn("prediction", r)

    def test_missing_or_invalid_context_fails(self):
        q = request("Audrey", CANCER)
        q["topk"] = -1
        status, _, _ = simulate_request(q, environment())
        self.assertEqual(status, 400)
        q["topk"] = 1
        q["envelope_id"] = "wrong"
        status, _, _ = simulate_request(q, environment())
        self.assertEqual(status, 409)


if __name__ == "__main__":
    unittest.main()
