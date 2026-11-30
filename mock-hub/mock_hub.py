#!/usr/bin/env python3
"""Standalone, deterministic frontend API simulator; NOT an OpenHealth security component."""
import argparse
import json
import os
import re
import tempfile
import urllib.error
import urllib.request
from pathlib import Path
import threading
import time
from datetime import datetime, timezone
from hashlib import sha256
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit, parse_qs

from mode1b_sim import simulate_request

# Optional bridge to the REAL Hal runtime. All KYO/ECT/admission decisions
# in this process remain simulated, and are never transmitted as credentials.
HAL_SERVICE_URL = os.getenv("HAL_SERVICE_URL", "").strip().rstrip("/")


def call_real_hal(path, payload):
    if not HAL_SERVICE_URL:
        raise RuntimeError("hal_service_not_configured")
    request = urllib.request.Request(
        HAL_SERVICE_URL + path,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=180) as response:
        result = json.load(response)
    if not isinstance(result, dict):
        raise ValueError("invalid_hal_response")
    return result


DEFAULT_RUN_ID = 'local-pathmnist-ab-001'
# KYO organizations are separate from registered Flower clients and ECT holders.
HOSPITALS = ('hospital-a', 'hospital-b')
TRAINING_CLIENTS = {
    'AB_BASE': ('org://HospitalA', 'org://HospitalB'),
    'MODE1A': ('org://HospitalA', 'org://HospitalB', 'org://HospitalC'),
}

DEFAULT_HOLDERS = {
    'Audrey': ('org://HospitalA', 'human', ['ab', 'mode1a', 'mode1b']),
    'Bob': ('org://HospitalB', 'human', ['ab', 'mode1a', 'mode1b']),
    'Charlie': ('org://HospitalC', 'human', ['mode1a']),
    'Hal': ('agent://Hal', 'agent', ['mode1b']),
}


def stamp():
    return datetime.now(timezone.utc).isoformat()


class MockState:
    """Durable *simulated* governance context, scoped to one mock run ID.

    The file contains NO real credentials or signed admission evidence.
    Writes are atomic. An incompatible or corrupt persisted state raises
    an error instead of silently resetting permissions.
    """

    def __init__(self, run_id, state_file=None):
        self.lock = threading.RLock()
        self.run_id = run_id
        self.state_file = Path(state_file) if state_file else None
        self.bind = None
        self.approvals = set()
        self.envelope = None
        self.selected = None
        self.ects = set()
        self.config = None
        self.status = 'waiting'
        self.start_time = None
        self.events = []
        self.decision_count = 0
        self.bind_count = 0
        if self.state_file and self.state_file.exists():
            self.restore()

    def snapshot(self):
        return {
            'version': 1,
            'run_id': self.run_id,
            'bind': self.bind,
            'approvals': sorted(self.approvals),
            'envelope': self.envelope,
            'selected': self.selected,
            'ects': sorted(self.ects),
            'config': self.config,
            'status': self.status,
            'start_time': self.start_time,
            'events': self.events[-500:],
            'decision_count': self.decision_count,
            'bind_count': self.bind_count,
        }

    def persist(self):
        if self.state_file is None:
            return
        destination = self.state_file
        destination.parent.mkdir(parents=True, exist_ok=True)
        tmp = None
        try:
            fd, tmp = tempfile.mkstemp(prefix='.mock-state-', dir=destination.parent)
            with os.fdopen(fd, 'w', encoding='utf-8') as handle:
                json.dump(self.snapshot(), handle, sort_keys=True, separators=(',', ':'))
                handle.flush()
                os.fsync(handle.fileno())
            # Both Docker users (UID 65534 and host UID with GID 65534) may
            # reload the state after switching OpenAI/Bedrock providers.
            os.chmod(tmp, 0o660)
            os.replace(tmp, destination)
            tmp = None
            fd = os.open(destination.parent, os.O_RDONLY | os.O_DIRECTORY)
            try:
                os.fsync(fd)
            finally:
                os.close(fd)
        finally:
            if tmp is not None:
                os.unlink(tmp)

    def restore(self):
        try:
            with self.state_file.open('r', encoding='utf-8') as handle:
                data = json.load(handle)
            if data.get('version') != 1 or data.get('run_id') != self.run_id:
                raise ValueError('incompatible mock state')
            if data['status'] not in ('waiting', 'running', 'completed', 'stopped'):
                raise ValueError('invalid mock status')
            if data['selected'] not in (None, data['envelope']):
                raise ValueError('envelope mismatch')
            if not set(data['ects']).issubset(DEFAULT_HOLDERS):
                raise ValueError('invalid mock holders')
            if not set(data['approvals']).issubset(HOSPITALS):
                raise ValueError('invalid mock approvals')
            for field in ('decision_count', 'bind_count'):
                if type(data[field]) is not int or data[field] < 0:
                    raise ValueError('invalid mock counters')
            if data['status'] in ('running', 'completed'):
                if not isinstance(data['config'], dict) or not isinstance(data['start_time'], (int, float)):
                    raise ValueError('missing simulated training evidence')
            if not isinstance(data['events'], list):
                raise ValueError('invalid event trail')
            self.bind = data['bind']
            self.approvals = set(data['approvals'])
            self.envelope = data['envelope']
            self.selected = data['selected']
            self.ects = set(data['ects'])
            self.config = data['config']
            self.status = data['status']
            self.start_time = data['start_time']
            self.events = data['events'][-500:]
            self.decision_count = data['decision_count']
            self.bind_count = data['bind_count']
        except (ValueError, TypeError, KeyError, OSError) as exc:
            raise RuntimeError(
                f'Invalid mock state at {self.state_file}; explicit reset required'
            ) from exc
        self.progress()

    def event(self, event_type, **fields):
        self.events.append({'timestamp': stamp(), 'event_type': event_type, **fields})
        self.events = self.events[-500:]
        self.persist()

    def progress(self):
        if self.status != 'running':
            return
        # One simulated training round per second, independent of poll frequency.
        elapsed = int(time.time() - self.start_time)
        if elapsed >= self.config['rounds']:
            self.status = 'completed'
            self.event('training_completed', run_id=self.run_id)

    def rounds_done(self):
        if self.status == 'waiting':
            return 0
        if self.status == 'completed':
            return self.config['rounds']
        return min(self.config['rounds'], int(time.time() - self.start_time))

    def can_start(self):
        return bool(
            self.config and self.selected and self.status == 'waiting'
            and len(self.registered_clients()) >= self.config['min_clients']
        )

    def registered_clients(self):
        # Deterministic simulated Flower registrations, independent of holder ECTs.
        if not self.selected:
            return []
        phase = self.config['phase'] if self.config else 'AB_BASE'
        return list(TRAINING_CLIENTS[phase])

    def model_id(self):
        return 'mock-model-' + self.run_id if self.start_time is not None else None


class Handler(BaseHTTPRequestHandler):
    state = None
    server_version = 'OpenHealthMockHub/0.1'

    def json_response(self, status, obj):
        data = json.dumps(obj).encode('utf-8')
        self.send_response(status)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(data)))
        self.send_header('Cache-Control', 'no-store')
        self.end_headers()
        self.wfile.write(data)

    def fail(self, code, detail):
        self.json_response(code, {'detail': detail})

    def payload(self):
        try:
            n = int(self.headers.get('Content-Length', '0'))
            if n > 65536 or n < 0:
                raise ValueError('body size')
            raw = self.rfile.read(n)
            data = json.loads(raw) if raw else {}
            if not isinstance(data, dict):
                raise ValueError('object required')
            return data
        except (ValueError, UnicodeError):
            self.fail(400, 'Invalid JSON object')
            return None

    def required(self, obj, names):
        missing = [x for x in names if x not in obj]
        if missing:
            self.fail(422, [{'loc': ['body', x], 'msg': 'Field required', 'type': 'missing'} for x in missing])
            return False
        return True

    def do_GET(self):
        url = urlsplit(self.path)
        path = url.path.removeprefix('/api')
        s = self.state
        with s.lock:
            s.progress()
            if path == '/administration/boundary':
                self.json_response(200, {
                    'envelopes': ([{'envelope_id': s.envelope,'status': 'bound','bound': True,'expiry': None,
                                     'model_available': s.status == 'completed','model_run_id': s.model_id(),}] if s.envelope else []),
                    'holders': [
                                {
                                    'principal': principal,
                                    'organization': organization,
                                    'organization_id': organization,
                                    'actor_type': 'mock',  # Prevents real browser-key enrollment in the test dashboard.
                                    'actor_status': 'active',
                                    'enrolled': True,
                                    'ect_status': 'ready' if principal in s.ects else 'missing',
                                    'can_mint': bool(s.selected),
                                    'modes': modes,
                                }
                                for principal, (organization, actor_type, modes)
                                in DEFAULT_HOLDERS.items()],            
                    'inference_actors': [
                        {'principal': principal, 'modes': modes}
                        for principal, (_, _, modes) in DEFAULT_HOLDERS.items()
                    ],
                    'selected_envelope_id': s.selected
                })
                return
            m = re.fullmatch(r'/experiments/([^/]+)(?:/(status|metrics|events))?', path)
            if not m:
                self.fail(404, 'Unknown endpoint')
                return
            run_id, resource = m.groups()
            if run_id != s.run_id:
                self.fail(404, 'Run id mismatch')
                return
            if resource == 'status':
                cfg = s.config or {}
                registered = s.registered_clients()
                self.json_response(200, {'status': s.status, 'active_envelope_id': s.selected,
                    'backend_bound': bool(s.selected), 'registered_clients': registered,
                    'registered_client_count': len(registered), 'min_clients': cfg.get('min_clients', 2),
                    'model_run_id': s.model_id(), 'can_start': s.can_start()})
            elif resource is None:
                self.json_response(200, {'experiment_config': s.config or {},
                                         'participants': {'participants': [
                                             {'org_id': h, 'label': h, 'enabled': True, 'partition': i}
                                             for i, h in enumerate(s.registered_clients())]}})
            elif resource == 'metrics':
                metrics = [{'round': str(i), 'accuracy': f'{min(.99, .65 + i * .04):.3f}',
                            'train_accuracy': f'{min(.99, .70 + i * .04):.3f}',
                            'loss': f'{1/(i+1):.3f}', 'train_loss': f'{.8/(i+1):.3f}'}
                           for i in range(1, s.rounds_done() + 1)]
                self.json_response(200, {'model_run_id': s.model_id(), 'metrics': metrics})
            else:
                try:
                    limit = max(0, min(500, int(parse_qs(url.query).get('limit', ['150'])[0])))
                except ValueError:
                    self.fail(400, 'Invalid limit')
                    return
                self.json_response(200, {'events': s.events[-limit:] if limit else []})

    def do_POST(self):
        path = urlsplit(self.path).path.removeprefix('/api')
        data = self.payload()
        if data is None:
            return
        s = self.state
        if path == '/mode1b/agent/request':
            # Snapshot under lock, run the external model outside it. This keeps
            # dashboard polling responsive and prevents model control of admissions.
            with s.lock:
                s.progress()
                ids = []
                for _ in range(4):
                    s.decision_count += 1
                    ids.append(f'mock-decision-{s.decision_count:04d}')
                s.persist()
                snapshot = {
                    'selected': s.selected,
                    'status': s.status,
                    'ects': frozenset(s.ects),
                    'model_id': s.model_id(),
                    'decision_ids': ids,
                }
            try:
                if HAL_SERVICE_URL:
                    status, result, audits = simulate_request(
                        data, snapshot,
                        hal_decider=lambda payload: call_real_hal("/decide", payload),
                        hal_blur_fn=lambda b64: call_real_hal(
                            "/tools/blur", {"image_b64": b64}
                        ),
                    )
                else:
                    status, result, audits = simulate_request(data, snapshot)
            except (urllib.error.URLError, OSError, ValueError, RuntimeError) as exc:
                # Never expose provider errors, prompts or credentials over HTTP.
                self.fail(502, "hal_service_unavailable")
                return
            with s.lock:
                # A KYO reset or entitlement change during reasoning invalidates
                # the pending release. No outdated governed value can escape.
                if (s.selected != snapshot['selected'] or
                    frozenset(s.ects) != snapshot['ects'] or
                    s.model_id() != snapshot['model_id']):
                    self.fail(409, 'mock_governance_context_changed')
                    return
                for audit in audits:
                    s.event(**audit)
            self.json_response(status, result)
            return
        with s.lock:
            s.progress()
            if path == '/administration/kyo/binds':
                s.bind_count += 1
                s.bind = f'mock-bind-{s.bind_count:03d}'
                s.approvals.clear()
                s.envelope = None
                s.selected = None
                s.ects.clear()
                s.config = None
                s.status = 'waiting'
                s.start_time = None
                s.event('kyo_bind_created', bind_id=s.bind)
                self.json_response(200, {'bind_id': s.bind, 'policy_hash': sha256(s.bind.encode()).hexdigest()})
                return
            m = re.fullmatch(r'/administration/kyo/(hospital-a|hospital-b)/approve', path)
            if m:
                if not self.required(data, ('bind_id', 'code')):
                    return
                hospital = m.group(1)
                if not s.bind or data['bind_id'] != s.bind:
                    self.fail(409, 'Unknown or inactive bind')
                    return
                if not re.fullmatch(r'\d{6}', str(data['code'])):
                    self.fail(400, 'Code must contain six digits (mock does not validate issuer secrets)')
                    return
                if s.envelope or hospital in s.approvals:
                    self.fail(409, 'Hospital already approved this bind')
                    return
                s.approvals.add(hospital)
                result = {'organization': {'hospital-a': 'org://HospitalA', 'hospital-b': 'org://HospitalB'}[hospital], 'admin_cn': f'mock-admin-{hospital}', 'approval': {}}
                s.event('kyo_approved', organization=hospital)
                if len(s.approvals) == len(HOSPITALS):
                    s.envelope = f'mock-envelope-{s.bind_count:03d}'
                    result['approval']['envelope_id'] = s.envelope
                    s.event('envelope_bound', envelope_id=s.envelope)
                self.json_response(200, result)
                return
            m = re.fullmatch(r'/administration/envelopes/([^/]+)/select', path)
            if m:
                if m.group(1) != s.envelope or not s.envelope:
                    self.fail(404, 'Envelope not found')
                    return
                s.selected = s.envelope
                s.event('envelope_selected', envelope_id=s.selected)
                self.json_response(200, {'selected_envelope_id': s.selected})
                return
            m = re.fullmatch(r'/administration/holders/([^/]+)/mint-ect', path)
            if m:
                if not self.required(data, ('envelope_id',)):
                    return
                principal = m.group(1)
                if principal not in DEFAULT_HOLDERS:
                    self.fail(404, 'Unknown mock holder')
                elif not s.selected or data['envelope_id'] != s.selected:
                    self.fail(409, 'Select the bound envelope before minting ECT')
                else:
                    s.ects.add(principal)
                    s.event('ect_minted', principal=principal)
                    self.json_response(200, {'principal': principal, 'envelope_id': s.selected, 'ect_status': 'ready'})
                return
            if path == '/experiments/initialise':
                fields = ('run_id', 'dataset', 'dataset_subset', 'phase', 'rounds', 'min_clients', 'local_epochs')
                if not self.required(data, fields):
                    return
                if data['run_id'] != s.run_id:
                    self.fail(404, 'Run id mismatch')
                elif data['phase'] not in ('AB_BASE', 'MODE1A'):
                    self.fail(400, 'Invalid phase')
                elif any(type(data[k]) is not int or data[k] < 1 for k in ('rounds', 'min_clients', 'local_epochs')):
                    self.fail(400, 'rounds, min_clients, local_epochs must be positive integers')
                elif data['min_clients'] > len(TRAINING_CLIENTS[data['phase']]):
                    self.fail(400, 'min_clients exceeds simulated hospitals')
                elif not s.selected:
                    self.fail(409, 'No selected envelope')
                elif s.status == 'running':
                    self.fail(409, 'Training in progress')
                else:
                    s.config = {k: data[k] for k in fields}
                    s.status = 'waiting'
                    s.start_time = None
                    s.event('experiment_initialised', run_id=s.run_id)
                    self.json_response(200, {'run_id': s.run_id, 'status': s.status, 'can_start': s.can_start()})
                return
            m = re.fullmatch(r'/experiments/([^/]+)/start', path)
            if m:
                if m.group(1) != s.run_id:
                    self.fail(404, 'Run id mismatch')
                elif not s.can_start():
                    self.fail(409, 'Training preconditions not met')
                else:
                    s.status = 'running'
                    s.start_time = time.time()
                    s.event('training_started', run_id=s.run_id)
                    self.json_response(200, {'status': 'running', 'model_run_id': s.model_id()})
                return
            if path in ('/user/inference', '/mode1b/inference'):
                actor_field = 'principal'
                if not self.required(data, (actor_field, 'envelope_id', 'requested_tissue', 'topk')):
                    return
                actor = data[actor_field]
                if type(data['topk']) is not int or data['topk'] < 1:
                    self.fail(400, 'topk must be a positive integer')
                    return
                if path == '/mode1b/inference' and actor != 'Hal':
                    self.fail(403, 'Mode1B inference reserved for Hal')
                    return
                if actor not in DEFAULT_HOLDERS:
                    self.fail(400, 'Unknown mock principal')
                    return
                s.decision_count += 1
                allow = actor in s.ects and s.selected == data['envelope_id'] and s.status == 'completed'
                admission = {'allow': allow, 'reason': 'mock_policy_allow' if allow else 'mock_preconditions_unmet',
                             'decision_id': f'mock-decision-{s.decision_count:04d}'}
                if path.endswith('/agent/request'):
                    allow = allow and 'Hal' in s.ects
                    admission['allow'] = allow
                    admission['reason'] = 'mock_policy_allow' if allow else 'mock_preconditions_unmet'
                prediction = {'topk': [], 'requested_tissue': data['requested_tissue']} if allow else None
                result = {'admission': admission, 'executed': allow,
                          'model_run_id': s.model_id() if allow else None, 'prediction': prediction}
                if path.endswith('/agent/request'):
                    result['source_admission'] = admission
                    result['agent_decision'] = {'action': 'no_transform' if allow else 'refuse',
                                                'reason': admission['reason']}
                s.event('inference_decision', principal=actor, allow=allow)
                self.json_response(200, result)
                return
            self.fail(404, 'Unknown endpoint')


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--host', default='127.0.0.1')
    p.add_argument('--port', type=int, default=18080)
    p.add_argument('--run-id', default=DEFAULT_RUN_ID)
    p.add_argument('--state-file', default=os.getenv('MOCK_STATE_FILE'))
    args = p.parse_args()
    Handler.state = MockState(args.run_id, state_file=args.state_file)
    server = ThreadingHTTPServer((args.host, args.port), Handler)
    print(f'Mock Hub on http://{args.host}:{args.port}, run_id={args.run_id}', flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == '__main__':
    main()
