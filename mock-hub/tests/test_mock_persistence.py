"""Mock restart stability; no real credential or cryptographic state persisted."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from mock_hub import MockState


class MockPersistenceTests(unittest.TestCase):
    def test_restart_preserves_envelope_ects_training_and_audit(self):
        with tempfile.TemporaryDirectory() as directory:
            f = Path(directory) / 'state.json'
            s = MockState('local-pathmnist-ab-001', f)
            s.bind = 'mock-bind-001'
            s.bind_count = 1
            s.approvals = {'hospital-a', 'hospital-b'}
            s.envelope = s.selected = 'mock-envelope-001'
            s.ects = {'Audrey', 'Bob', 'Hal'}
            s.config = {'phase': 'AB_BASE', 'rounds': 1, 'min_clients': 2}
            s.status = 'completed'
            s.start_time = 1795827600.0
            s.decision_count = 17
            s.event('mock_training_completed')
            restored = MockState('local-pathmnist-ab-001', f)
            self.assertEqual(restored.selected, s.selected)
            self.assertEqual(restored.ects, s.ects)
            self.assertEqual(restored.status, 'completed')
            self.assertEqual(restored.model_id(), s.model_id())
            self.assertEqual(restored.decision_count, 17)
            self.assertEqual(restored.events[-1]['event_type'], 'mock_training_completed')

    def test_running_training_resumes_using_wall_clock(self):
        import time
        with tempfile.TemporaryDirectory() as directory:
            f = Path(directory) / 'state.json'
            s = MockState('local-pathmnist-ab-001', f)
            s.config = {'phase': 'AB_BASE', 'rounds': 1, 'min_clients': 2}
            s.status = 'running'
            s.start_time = time.time() - 5
            s.persist()
            restarted = MockState('local-pathmnist-ab-001', f)
            self.assertEqual(restarted.status, 'completed')

    def test_different_run_or_corrupt_file_fails_closed(self):
        with tempfile.TemporaryDirectory() as directory:
            f = Path(directory) / 'state.json'
            s = MockState('run-one', f)
            s.event('saved')
            with self.assertRaises(RuntimeError):
                MockState('run-two', f)
            f.write_text('{"version":99}', encoding='utf-8')
            with self.assertRaises(RuntimeError):
                MockState('run-one', f)

    def test_state_does_not_contain_model_credentials(self):
        with tempfile.TemporaryDirectory() as directory:
            f = Path(directory) / 'state.json'
            s = MockState('local-pathmnist-ab-001', f)
            s.event('saved')
            content = f.read_text()
            self.assertNotIn('OPENAI_API_KEY', content)
            self.assertNotIn('AWS_SECRET_ACCESS_KEY', content)


if __name__ == '__main__':
    unittest.main()
