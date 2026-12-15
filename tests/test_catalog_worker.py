import copy
import hashlib
import hmac
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from growth_engine.catalog_translation import plan_candidates
from growth_engine.catalog_worker import refresh_candidates, publish_reviewed, write_review_queue
from growth_engine.google_languageapp import signed_request, parse_response, _validate_url
from test_catalog_translation import PROFILE, SITE, ENGINE, RECORD, MANIFEST

class WorkerTests(unittest.TestCase):
    def test_signed_protocol(self):
        _,jobs,_ = plan_candidates(PROFILE,SITE,ENGINE,[RECORD])
        envelope = json.loads(signed_request("a"*64,jobs,{"en":"en","fr":"fr","de":"de"},1234))
        payload = json.loads(envelope["payload"])
        self.assertEqual(envelope["signature"],hmac.new(("a"*64).encode(),envelope["payload"].encode(),hashlib.sha256).hexdigest())
        self.assertEqual(set(payload["items"][0]),{"id","source","lang","text"})
        with self.assertRaises(ValueError):
            signed_request("a"*64,jobs,{"en":"en"},1234)
        _validate_url("https://script.google.com/macros/s/example/exec")
        for url in ("http://script.google.com/macros/s/example/exec","https://example.invalid/macros/s/example/exec"):
            with self.assertRaises(ValueError):
                _validate_url(url)
        result = [{"id":jobs[0]["id"],"text":"Candidate"}]
        raw = json.dumps({"ok":True,"interrupted":True,"results":result}).encode()
        self.assertEqual(parse_response(raw,jobs),result)
        raw = json.dumps({"ok":True,"interrupted":False,"results":result}).encode()
        with self.assertRaises(ValueError):
            parse_response(raw,jobs)

    @unittest.skipUnless(shutil.which("node"), "Node is needed for the offline endpoint test")
    def test_endpoint(self):
        subprocess.run(["node",str(Path(__file__).with_name("catalog-google-protocol.test.cjs"))],check=True,capture_output=True)

    @unittest.skipUnless(shutil.which("node"), "Node is needed for the offline reader test")
    def test_public_node_reader(self):
        import sys
        fixture = subprocess.check_output([sys.executable,str(Path(__file__).with_name("catalog_reader_fixture.py"))], env={**__import__("os").environ,"PYTHONPATH":str(Path(__file__).resolve().parents[1])})
        subprocess.run(["node",str(Path(__file__).with_name("catalog-reader.test.mjs"))],input=fixture,check=True,capture_output=True)

    def test_worker_stages_and_never_implicitly_publishes(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder).resolve()
            source,candidates,review,approved,queue=[root/name for name in ("source.json","candidates.json","review.json","approved.json","queue.json")]
            source.write_text(json.dumps({"schema":1,"site":SITE,"complete":True,"records":[RECORD]}),encoding="utf-8")
            original=source.read_bytes()
            calls=[]
            def provider(batch):
                calls.append(len(batch))
                return [{"id":j["id"],"text":j["text"]} for j in batch]
            self.assertEqual(refresh_candidates(MANIFEST,PROFILE,SITE,ENGINE,source,candidates,provider)["status"],"disabled")
            self.assertFalse(candidates.exists())
            enabled={**MANIFEST,"activation":"candidates"}
            report=refresh_candidates(enabled,PROFILE,SITE,ENGINE,source,candidates,provider)
            self.assertEqual(report["saved_segments"],4)
            self.assertEqual(refresh_candidates(enabled,PROFILE,SITE,ENGINE,source,candidates,provider)["provider_calls"],0)
            self.assertEqual(calls,[4])
            self.assertFalse(approved.exists())
            self.assertEqual(write_review_queue(PROFILE,SITE,ENGINE,source,candidates,approved,queue)["pending_review"],2)
            with self.assertRaises(ValueError):
                publish_reviewed(enabled,PROFILE,SITE,ENGINE,source,candidates,review,approved,confirm=True)
            with self.assertRaises(ValueError):
                publish_reviewed({**enabled,"activation":"production"},PROFILE,SITE,ENGINE,source,candidates,review,approved,confirm=True)
            self.assertFalse(approved.exists())
            self.assertEqual(source.read_bytes(),original)

if __name__=="__main__":
    unittest.main()
