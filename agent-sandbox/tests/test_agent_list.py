"""Verify list joins without mutating cluster resources."""
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


def sandbox(name, mode='Running'):
    return {'kind': 'Sandbox', 'metadata': {'name': name},
            'spec': {'operatingMode': mode, 'podTemplate': {'spec': {'containers': [{'name': 'goose'}]}}}}


def pod(name, owner=None, waiting=None):
    p = {'kind': 'Pod', 'metadata': {'name': name},
         'spec': {'containers': [{'name': 'goose'}]},
         'status': {'phase': 'Running', 'containerStatuses': [{'ready': not waiting,
                    'state': {'waiting': {'reason': waiting}} if waiting else {'running': {}}}]}}
    if owner:
        p['metadata']['ownerReferences'] = [{'kind': 'Sandbox', 'name': owner}]
    return p


def claim(name, target=None):
    return {'kind': 'SandboxClaim', 'metadata': {'name': name},
            'status': {'sandbox': {'name': target}} if target else {}}


class AgentList(unittest.TestCase):
    def run_list(self, items, fail=False):
        with tempfile.TemporaryDirectory() as tmp:
            tool = Path(tmp) / 'oc'
            tool.write_text('#!/usr/bin/env python3\nimport os, sys\n'
                            'if os.environ["FAIL"] == "1": sys.exit(1)\n'
                            'print(os.environ["LIST_FIXTURE"])\n')
            tool.chmod(0o755)
            p = subprocess.run(['bash', str(ROOT / 'agentctl.sh'), 'list'],
                env=dict(os.environ, PATH=f'{tmp}:{os.environ["PATH"]}', NS='test-agents',
                         LIST_FIXTURE=json.dumps({'items': items}), FAIL='1' if fail else '0'),
                capture_output=True, text=True, timeout=10)
            return p

    def test_claim_and_generated_pod(self):
        p = self.run_list([sandbox('pool-123'), claim('mygoose2', 'pool-123'),
                           pod('generated-pod', owner='pool-123')])
        self.assertEqual(p.returncode, 0, p.stderr)
        rows = [line.split() for line in p.stdout.splitlines()]
        self.assertEqual(rows[0], ['CLAIM', 'AGENT', 'SANDBOX', 'POD', 'READY', 'STATUS'])
        self.assertEqual(rows[1], ['mygoose2', 'goose', 'pool-123', 'generated-pod', '1/1', 'Running'])
        self.assertEqual(len(rows), 2)

    def test_standalone_suspended_pending_and_other_pods(self):
        p = self.run_list([sandbox('standalone'), pod('standalone', waiting='CrashLoopBackOff'),
                           sandbox('paused', mode='Suspended'), claim('waiting'),
                           claim('binding', 'not-created-yet'), pod('webui')])
        self.assertEqual(p.returncode, 0, p.stderr)
        rows = [line.split() for line in p.stdout.splitlines()]
        for expected in [
            ['-', 'goose', 'standalone', 'standalone', '0/1', 'CrashLoopBackOff'],
            ['-', 'goose', 'paused', '-', '-', 'Suspended'],
            ['waiting', '-', '-', '-', '-', 'Pending'],
            ['binding', '-', 'not-created-yet', '-', '-', 'Pending'],
            ['-', 'goose', '-', 'webui', '1/1', 'Running'],
        ]:
            self.assertIn(expected, rows)

    def test_empty_and_api_failure(self):
        p = self.run_list([])
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(len(p.stdout.splitlines()), 1)
        p = self.run_list([], fail=True)
        self.assertNotEqual(p.returncode, 0)
        self.assertEqual(p.stdout, '')


if __name__ == '__main__':
    unittest.main()
