import json, tempfile, zipfile, plistlib, unittest
from pathlib import Path
from unittest.mock import patch
from core import Engine, EngineError, app_records, parse_json, inspect_ipa, redact

class CoreTests(unittest.TestCase):
    def test_json(self):
        self.assertEqual(parse_json('noise\n{"success":true}\n'),[{'success':True}])
    def test_app_records(self):
        rows=[{'apps':[{'id':123,'name':'App','bundleID':'example.app','version':'1.0'},{'id':123}]}]
        self.assertEqual(app_records(rows),[('123','App','example.app','1.0')])
    def test_auth(self):
        e=Engine()
        with patch.object(e,'run',return_value=[{'success':True}]) as run:
            self.assertEqual(e.login('test','secret'),'ok')
            self.assertIn('secret',run.call_args.args[1])
        with patch.object(e,'run',return_value=[{'needs_2fa':True}]): self.assertEqual(e.login('test','secret'),'2fa')
        with patch.object(e,'run',return_value=[]):
            with self.assertRaises(EngineError):e.login('test','secret')
    def test_ipa(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'x.ipa'
            with zipfile.ZipFile(p,'w') as z:z.writestr('Payload/Test.app/Info.plist',plistlib.dumps({'CFBundleName':'Test','CFBundleIdentifier':'example.test','CFBundleShortVersionString':'1.2'}))
            self.assertEqual(inspect_ipa(p)[:3],('Test','example.test','1.2'))
            p.write_bytes(b'bad')
            with self.assertRaises(EngineError):inspect_ipa(p)
    def test_validation(self):
        with self.assertRaises(EngineError):Engine().download('--flag','out.ipa')
    def test_redaction(self):
        self.assertNotIn('secret',redact('password secret https://example.org/private',('secret',)))
    def test_pagination(self):
        e=Engine()
        with patch.object(e,'run',side_effect=[[{'apps':[{'id':1}],'count':1,'totalCount':2}],[{'apps':[{'id':2}],'count':1,'totalCount':2}]]):
            self.assertEqual([x[0] for x in e.apps()],['1','2'])
    def test_process_credentials(self):
        e=Engine()
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'ipatool-bridge.exe';p.touch()
            with patch('core.engine_path',return_value=p),patch('core.passphrase',return_value='local-key'),patch('core.subprocess.Popen') as spawn:
                proc=spawn.return_value;proc.communicate.return_value=(b'{"success":true}\n',b'');proc.returncode=0
                self.assertEqual(e.login('user','private-password'),'ok')
                self.assertEqual(spawn.call_args.args[0],[str(p)])
                self.assertIn('private-password',json.loads(proc.communicate.call_args.args[0]))

if __name__=='__main__':unittest.main()
