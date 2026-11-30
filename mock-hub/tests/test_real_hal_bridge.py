"""Offline checks of the real-Hal bridge using a stubbed /decide and /tools/blur.

No credentials, AWS calls, actual patient images or genuine admissions.
"""
import base64
import sys
import unittest
from hashlib import sha256
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import mode1b_sim as sim


def state():
    return {
        "selected": "mock-envelope-001",
        "status": "completed",
        "ects": frozenset(("Audrey", "Bob", "Charlie", "Hal")),
        "model_id": "mock-model-001",
        "decision_ids": [f"mock-decision-{i}" for i in range(1, 5)],
    }


def req(requester, tissue):
    return {"requester": requester, "envelope_id": "mock-envelope-001",
            "requested_tissue": tissue, "topk": 3}


def fake_blur(image_b64):
    # Stub the response structure returned by real /tools/blur, not its pixels.
    data = base64.b64decode(image_b64)
    return {"image_b64": image_b64, "mime_type": "image/png",
            "width": 28, "height": 28, "sha256": sha256(data).hexdigest()}


class HalBridgeTest(unittest.TestCase):
    def test_source_allowed_uses_hal_without_derivative(self):
        offered = []
        def decide(payload):
            offered.append(payload)
            return {"action": "no_transform", "model": "bedrock-test",
                    "fallback": False, "advisory_plan": {"status": "available"}}
        status, result, _ = sim.simulate_request(
            req("Audrey", sim.MUCUS), state(),
            hal_decider=decide, hal_blur_fn=fake_blur)
        self.assertEqual(status, 200)
        self.assertEqual(offered[0]["available_actions"], ["no_transform"])
        self.assertTrue(offered[0]["requester_context"]["source_representation_authorized"])
        self.assertEqual(result["representation"], "source")
        self.assertNotIn("governed_derivative", result)
        self.assertNotIn("unbind_admission", result)
        self.assertEqual(result["agent_decision"]["model"], "bedrock-test")

    def test_source_denied_executes_bounded_real_hal_blur(self):
        offered = []
        def decide(payload):
            offered.append(payload)
            return {"action": "blur_image", "model": "bedrock-test",
                    "fallback": False, "advisory_plan": {"status": "available"}}
        status, result, _ = sim.simulate_request(
            req("Audrey", sim.CANCER), state(),
            hal_decider=decide, hal_blur_fn=fake_blur)
        self.assertEqual(status, 200)
        self.assertEqual(offered[0]["available_actions"], ["blur_image", "refuse"])
        self.assertNotIn("image_b64", str(offered[0]))
        self.assertEqual(result["representation"], "derivative")
        self.assertTrue(result["release_admission"]["allow"])
        self.assertEqual(result["agent_decision"]["action"], "blur_image")

    def test_unoffered_action_fails_before_derivation(self):
        touched = []
        def decide(_):
            return {"action": "no_transform", "advisory_plan": {"status": "available"}}
        def blur(_):
            touched.append(True)
        status, result, _ = sim.simulate_request(
            req("Audrey", sim.CANCER), state(),
            hal_decider=decide, hal_blur_fn=blur)
        self.assertEqual(status, 502)
        self.assertEqual(result["detail"], "hal_decision_invalid")
        self.assertFalse(touched)

    def test_release_deny_hides_plan_and_w(self):
        def decide(_):
            return {"action": "blur_image", "model": "bedrock-test",
                    "advisory_plan": {"status": "available", "assessment": "example"}}
        status, result, _ = sim.simulate_request(
            req("Charlie", sim.CANCER), state(), hal_decider=decide,
            hal_blur_fn=fake_blur)
        self.assertEqual(status, 200)
        self.assertFalse(result["release_admission"]["allow"])
        self.assertNotIn("advisory_plan", result["agent_decision"])
        for field in ("prediction", "governed_derivative", "governed_value_id"):
            self.assertNotIn(field, result)


if __name__ == "__main__":
    unittest.main()
