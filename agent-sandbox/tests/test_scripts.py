"""Exercise shell command behavior against a fake oc/curl; never contact a cluster."""
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
MOCK = r'''#!/usr/bin/env python3
import json, os, sys
from pathlib import Path
args = sys.argv[1:]
with open(os.environ['CALL_LOG'], 'a') as log:
    log.write(json.dumps([Path(sys.argv[0]).name, args]) + '\n')
s = os.environ.get('SCENARIO', '')
a = ' '.join(args)
if Path(sys.argv[0]).name == 'curl':
    print(json.dumps(args)); sys.exit(0)
if 'apply' in args:
    data = sys.stdin.read()
    with open(os.environ['MANIFEST_LOG'], 'a') as log: log.write(data + '\n')
    sys.exit(0)
if 'subscriptions.operators.coreos.com' in args:
    if s == 'existing': print('openshift-operators')
    sys.exit(0)
if 'operatorgroups.operators.coreos.com' in args: sys.exit(0)
if 'get' in args and 'route' in args:
    if 'managed-by' in a:
        if s == 'foreign': print('someone-else')
        elif s != 'absent': print('agent-routes-cli')
    elif 'spec.tls.termination' in a: print('edge')
    elif 'spec.host' in a:
        if s != 'absent': print('agents.apps.example.com')
    elif '-o' in args and args[args.index('-o')+1] == 'name':
        if s != 'absent': print('route/agent-sandbox-router')
    sys.exit(0)
if 'get' in args and 'sandboxclaim' in args:
    if 'mywork-agent' in args:
        if 'status.sandbox.name' in a:
            if s != 'unbound': print('pool-abc123')
        else: print('sandboxclaim/mywork-agent')
    sys.exit(0)
if 'spec.ports' in a:
    print('9090' if s == 'wrong-port' else '8080'); sys.exit(0)
if 'endpointslice' in args and 'jsonpath' in a:
    if s != 'no-endpoints': print('10.0.0.1')
    sys.exit(0)
'''


class Scripts(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name)
        for name in ('oc', 'curl'):
            tool = self.path / name
            tool.write_text(MOCK)
            tool.chmod(0o755)
        self.env = dict(os.environ, PATH=f'{self.path}:{os.environ["PATH"]}',
                        CALL_LOG=str(self.path / 'calls'),
                        MANIFEST_LOG=str(self.path / 'manifests'))
        for key in ('NS', 'OPERATOR_NS', 'ROUTE_NAME', 'ANTHROPIC_API_KEY',
                    'OPENAI_API_KEY', 'GEMINI_API_KEY', 'OPENROUTER_API_KEY'):
            self.env.pop(key, None)

    def run_script(self, *args, scenario='', script='agent-routes.sh', **env):
        return subprocess.run(['bash', str(ROOT / script), *args],
                              env=dict(self.env, SCENARIO=scenario, **env),
                              capture_output=True, text=True, timeout=15)

    def calls(self):
        return [json.loads(line) for line in (self.path / 'calls').read_text().splitlines()]

    def test_claim_curl(self):
        p = self.run_script('curl', 'mywork-agent', '--port', '8080', '--', '/api', '--max-time', '2')
        self.assertEqual(p.returncode, 0, p.stderr)
        args = json.loads(p.stdout)
        for expected in ('X-Sandbox-ID: pool-abc123', 'X-Sandbox-Namespace: agents',
                         'X-Sandbox-Port: 8080', 'https://agents.apps.example.com/api', '--max-time'):
            self.assertIn(expected, args)

    def test_standalone_show(self):
        p = self.run_script('show', 'goose-dev', NS='work')
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn('Sandbox: goose-dev', p.stdout)
        self.assertIn('Namespace: work', p.stdout)
        self.assertIn('X-Sandbox-Port: 7681', p.stdout)

    def test_unbound_claim(self):
        p = self.run_script('show', 'mywork-agent', scenario='unbound')
        self.assertNotEqual(p.returncode, 0)
        self.assertIn('not yet bound', p.stderr)

    def test_expose_dry_run(self):
        p = self.run_script('expose', '--dry-run', scenario='absent')
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn('insecureEdgeTerminationPolicy: Redirect', p.stdout)
        self.assertNotIn('  host:', p.stdout)
        self.assertFalse(any('apply' in args for _, args in self.calls()))

    def test_expose_preserves_host(self):
        p = self.run_script('expose')
        self.assertEqual(p.returncode, 0, p.stderr)
        data = (self.path / 'manifests').read_text()
        self.assertIn('host: agents.apps.example.com', data)
        self.assertIn('name: sandbox-router-svc', data)

    def test_foreign_route_protected(self):
        for cmd in ('expose', 'unexpose'):
            p = self.run_script(cmd, scenario='foreign')
            self.assertNotEqual(p.returncode, 0)
            self.assertIn('not managed by this CLI', p.stderr)
        self.assertFalse(any('apply' in args or 'delete' in args for _, args in self.calls()))

    def test_invalid_inputs(self):
        for args in (('show', 'goose-dev', '--port', '65536'),
                     ('show', '../bad'), ('expose', '--host', 'bad..example.com')):
            self.assertNotEqual(self.run_script(*args).returncode, 0)

    def test_setup_prerequisites(self):
        p = self.run_script('install', script='setup.sh')
        self.assertEqual(p.returncode, 0, p.stderr)
        calls = self.calls()
        text = json.dumps(calls)
        for expected in ('sandboxclaims.extensions.agents.x-k8s.io',
                         'sandboxtemplates.extensions.agents.x-k8s.io',
                         'deployment/sandbox-router-deployment', 'endpointslice'):
            self.assertIn(expected, text)
        data = (self.path / 'manifests').read_text()
        self.assertIn('kind: OperatorGroup', data)
        self.assertIn('namespace: agent-sandbox-system', data)
        self.assertNotIn('kind: Deployment', data)
        self.assertNotIn('kind: Service\n', data)

    def test_setup_prevents_duplicate(self):
        p = self.run_script('install', script='setup.sh', scenario='existing')
        self.assertNotEqual(p.returncode, 0)
        self.assertIn('refusing a duplicate', p.stderr)
        self.assertFalse(any('apply' in args for _, args in self.calls()))

    def test_setup_existing_namespace(self):
        p = self.run_script('install', script='setup.sh', scenario='existing',
                            OPERATOR_NS='openshift-operators')
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertNotIn('kind: Subscription', (self.path / 'manifests').read_text())

    def test_setup_missing_endpoint_times_out(self):
        p = self.run_script('install', script='setup.sh', scenario='no-endpoints', INSTALL_TIMEOUT='1')
        self.assertNotEqual(p.returncode, 0)
        self.assertIn('Timed out waiting for ready router endpoints', p.stderr)

    def test_setup_wrong_port(self):
        p = self.run_script('install', script='setup.sh', scenario='wrong-port')
        self.assertNotEqual(p.returncode, 0)
        self.assertIn('expected port 8080', p.stderr)


if __name__ == '__main__':
    unittest.main()
