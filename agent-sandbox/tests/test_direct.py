"""Direct routing CLI contracts using JSON responses from a fake oc."""
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
MOCK = r'''#!/usr/bin/env python3
import json, os, sys
args=sys.argv[1:]
s=os.environ.get('SCENARIO','')
with open(os.environ['CALL_LOG'],'a') as f: f.write(json.dumps(args)+'\n')
if 'apply' in args:
    with open(os.environ['MANIFEST_LOG'],'w') as f: f.write(sys.stdin.read())
    sys.exit(0)
if 'get' not in args: sys.exit(0)
i=args.index('get'); kind=args[i+1]; name=args[i+2]
if kind=='sandboxclaim':
    if name=='mywork-agent':
        print(json.dumps({'status': {} if s=='unbound' else {'sandbox': {'name':'pool-abc123'}}}))
    sys.exit(0)
if kind=='sandbox': print(json.dumps({'metadata': {'uid':'sandbox-uid'}})); sys.exit(0)
if kind=='service' and not name.startswith('direct-'):
    print(json.dumps({'metadata': {'ownerReferences': [{'kind':'Sandbox','uid':'sandbox-uid'}]},
       'spec': {'selector': {} if s=='empty-selector' else {'agents.x-k8s.io/sandbox-name-hash':'123abc'}}}))
    sys.exit(0)
if kind in ('service','route') and s in ('foreign','existing'):
    print(json.dumps({'metadata': {'labels': {'app.kubernetes.io/managed-by':
          'someone-else' if s=='foreign' else 'agent-direct-cli'}},
          'spec': {'host':'preserved.apps.example.com','path':'/old'}}))
elif kind=='route' and '--ignore-not-found' not in args:
    print(json.dumps({'spec': {'host':'direct-test.apps.example.com'}}))
'''


class DirectScripts(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path=Path(self.tmp.name)
        oc=self.path/'oc'; oc.write_text(MOCK); oc.chmod(0o755)
        self.env=dict(os.environ, PATH=f'{self.path}:{os.environ["PATH"]}', NS='agents',
                      CALL_LOG=str(self.path/'calls'), MANIFEST_LOG=str(self.path/'manifest'))

    def run_cli(self, *args, scenario=''):
        return subprocess.run(['bash',str(ROOT/'agent-direct.sh'),*args],
            env=dict(self.env,SCENARIO=scenario),capture_output=True,text=True,timeout=10)

    def calls(self):
        return [json.loads(x) for x in (self.path/'calls').read_text().splitlines()]

    def test_claim_manifest_and_gc(self):
        p=self.run_cli('create','mywork-agent','--name','work','--dry-run')
        self.assertEqual(p.returncode,0,p.stderr)
        svc,route=json.loads(p.stdout)['items']
        self.assertEqual(svc['metadata']['name'],'direct-work')
        self.assertEqual(svc['spec']['selector'],{'agents.x-k8s.io/sandbox-name-hash':'123abc'})
        self.assertEqual(svc['spec']['ports'][0]['targetPort'],7681)
        self.assertEqual(route['spec']['to']['name'],'direct-work')
        self.assertEqual(route['metadata']['ownerReferences'][0]['name'],'pool-abc123')
        self.assertEqual(route['metadata']['ownerReferences'][0]['uid'],'sandbox-uid')
        self.assertFalse(any('apply' in args for args in self.calls()))

    def test_path_mode(self):
        p=self.run_cli('create','mysandbox','--port','8080','--host','agents.apps.example.com',
                       '--path','/myagent1','--dry-run')
        self.assertEqual(p.returncode,0,p.stderr)
        svc,route=json.loads(p.stdout)['items']
        self.assertEqual(svc['spec']['ports'][0]['port'],8080)
        self.assertEqual(route['spec']['path'],'/myagent1')
        self.assertEqual(route['spec']['host'],'agents.apps.example.com')
        self.assertEqual(route['metadata']['annotations']['haproxy.router.openshift.io/rewrite-target'],'/')

    def test_foreign_resources_protected(self):
        for cmd in ('create','delete'):
            p=self.run_cli(cmd,'mysandbox',scenario='foreign')
            self.assertNotEqual(p.returncode,0)
            self.assertIn('not managed by this CLI',p.stderr)
        self.assertFalse(any('apply' in args or 'delete' in args for args in self.calls()))

    def test_delete_without_sandbox(self):
        p=self.run_cli('delete','old-agent','--dry-run')
        self.assertEqual(p.returncode,0,p.stderr)
        calls=self.calls()
        deletes=[args for args in calls if 'delete' in args]
        self.assertEqual(len(deletes),2)
        self.assertTrue(all('--dry-run=client' in args for args in deletes))
        self.assertFalse(any('sandboxclaim' in args or 'sandbox' in args for args in calls))

    def test_unbound_claim(self):
        p=self.run_cli('create','mywork-agent',scenario='unbound')
        self.assertNotEqual(p.returncode,0)
        self.assertIn('not yet bound',p.stderr)

    def test_selector_required(self):
        p=self.run_cli('create','mysandbox',scenario='empty-selector')
        self.assertNotEqual(p.returncode,0)
        self.assertIn('no pod selector',p.stderr)
        self.assertFalse(any('apply' in args for args in self.calls()))

    def test_repeat_create_preserves_url(self):
        p=self.run_cli('create','mysandbox',scenario='existing')
        self.assertEqual(p.returncode,0,p.stderr)
        route=json.loads((self.path/'manifest').read_text())['items'][1]
        self.assertEqual(route['spec']['host'],'preserved.apps.example.com')
        self.assertEqual(route['spec']['path'],'/old')
        self.assertEqual(p.stdout.strip(),'https://preserved.apps.example.com/old/')

    def test_invalid_options(self):
        for args in [('create','mysandbox','--path','/agent'),
                     ('create','mysandbox','--port','0'),
                     ('create','mysandbox','--host','bad..host'),
                     ('create','mysandbox','--name','a'*57),
                     ('create','mysandbox','--host','agents.example.com','--path','/../agent')]:
            p=self.run_cli(*args)
            self.assertNotEqual(p.returncode,0,p.stdout)


if __name__=='__main__': unittest.main()
