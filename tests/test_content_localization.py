import copy
import json
from pathlib import Path
import tempfile
import unittest

from growth_engine.content_localization import (
    reconcile, localize_content, source_hash, snapshot_hash, translate_label,
    validate_content_localization,
)
from growth_engine.localization_refresh import refresh_file
from growth_engine.profiles import load_config, validate_site

PROFILE = {"mode":"translated_overlay","source_language":"pt-PT",
           "target_languages":["es","en","fr","de"],
           "fields":{"name":500,"description":12000},"max_items":300}
SITE, ENGINE = "example", "approved-fixture-v1"


def item(i, desc="Descrição 20 cm"):
    return {"id":str(i),"text":{"name":"Artigo Marca","description":desc},"protected":["Marca"]}


class LocalizationTests(unittest.TestCase):
    def setUp(self):
        self.calls = 0
        self.profile = copy.deepcopy(PROFILE)

    def translate(self, text, source, target):
        self.calls += 1
        return {"text":target+" "+text,"review_required":False}

    def reconcile(self, records, previous=None, translator=None, **kw):
        return reconcile(self.profile,SITE,ENGINE,records,previous or {},translator or self.translate,**kw)

    def test_record_context_and_additive_validator(self):
        records=[item(1),item(2)]
        records[1]["protected"]=["Other"]
        original=copy.deepcopy(records)
        seen=[]
        def record_adapter(record,source,target):
            seen.append((record["id"],tuple(record["protected"]),source,target))
            translated={field:target+" "+text for field,text in record["text"].items()}
            # The callback sees only a private copy of the projected record.
            record["text"]["name"]="mutated"
            record["protected"].clear()
            return {"text":translated,"review_required":target=="fr"}
        def accept(record,pair,language):
            allowed=not (record["id"]=="2" and language=="de")
            record["text"]["name"]="mutated"
            pair["name"]="mutated"
            return allowed
        cache, report=reconcile(PROFILE,SITE,ENGINE,records,{},None,max_attempts=8,
                                translate_record=record_adapter,accept_pair=accept)
        self.assertEqual(records,original)
        self.assertEqual(len(seen),8)
        self.assertIn(("1",("Marca",),"pt-PT","en"),seen)
        self.assertIn(("2",("Other",),"pt-PT","en"),seen)
        self.assertEqual(report["available"],5)
        self.assertEqual(cache["reviewRequired"],[["1","fr"],["2","fr"]])
        self.assertEqual(localize_content(PROFILE,SITE,ENGINE,records[0],"en",cache,
                                          accept_pair=accept)["text"]["name"],"en Artigo Marca")
        self.assertEqual(localize_content(PROFILE,SITE,ENGINE,records[0],"en",cache,
                                          accept_pair=lambda *_:False)["language"],"pt-PT")
        # A cached pair that no longer passes an additive rule is not reused.
        updated, report=reconcile(PROFILE,SITE,ENGINE,records,cache,None,max_attempts=1,
                                  can_continue=lambda:False,translate_record=record_adapter,
                                  accept_pair=lambda record,pair,lang:lang!="en")
        self.assertEqual(report["reused"],3)
        self.assertNotIn("en",updated["entries"]["1"]["translations"])
        with self.assertRaises(ValueError):
            reconcile(PROFILE,SITE,ENGINE,records,{},self.translate,translate_record=record_adapter)

    def test_record_adapter_cannot_override_core_integrity(self):
        def damaged(record,source,target):
            return {"text":{"name":"Other","description":"Wrong 99 cm"},"review_required":False}
        cache, report=reconcile(PROFILE,SITE,ENGINE,[item(1)],{},None,
                                translate_record=damaged,accept_pair=lambda *_:True)
        self.assertEqual(report["available"],0)
        self.assertEqual(report["pending"],4)

    def test_bulk_replace_reuse_and_remove(self):
        records=[item(i) for i in range(1,301)]
        original=copy.deepcopy(records)
        cache, report=self.reconcile(records,max_attempts=1200)
        self.assertEqual(self.calls,2400)
        self.assertEqual(report["available"],1200)
        self.assertEqual(records,original)
        cache, report=self.reconcile([item(i) for i in range(151,451)],cache,max_attempts=1200)
        self.assertEqual(report["reused"],600)
        self.assertEqual(self.calls,3600)
        self.assertEqual(set(cache["entries"]),{str(i) for i in range(151,451)})
        cache, report=self.reconcile([item(i) for i in range(151,301)],cache,max_attempts=1200)
        self.assertEqual(report["reused"],600)
        self.assertEqual(self.calls,3600)
        self.assertEqual(len(cache["entries"]),150)

    def test_failed_pairs_do_not_block_and_retry_fairly(self):
        def translator(text, source, target):
            return {"text":target+" "+text,"review_required":target=="fr"}
        cache, report=self.reconcile([item(1),item(2)],translator=translator,max_attempts=8)
        self.assertEqual(report["available"],6)
        self.assertEqual(report["pending"],2)
        self.assertEqual(cache["reviewRequired"],[["1","fr"],["2","fr"]])
        cache, report=self.reconcile([item(1),item(2)],cache,max_attempts=1)
        self.assertEqual(report["available"],7)
        self.assertEqual(report["reused"],6)
        cache, report=self.reconcile([item(1),item(2)],cache,max_attempts=1)
        self.assertEqual(report["available"],8)
        self.assertEqual(cache["reviewRequired"],[])

    def test_reader_rejects_stale_wrong_site_engine_and_drift(self):
        source=item(1)
        cache,_=self.reconcile([source])
        good=localize_content(self.profile,SITE,ENGINE,source,"en",cache)
        self.assertEqual(good["language"],"en")
        self.assertEqual(good["text"]["description"],"en Descrição 20 cm")
        for site,engine,record in [("other",ENGINE,source),(SITE,"new-model",source),
                                   (SITE,ENGINE,item(1,"Nova descrição 20 cm"))]:
            self.assertEqual(localize_content(self.profile,site,engine,record,"en",cache)["language"],"pt-PT")
        cache["entries"]["1"]["translations"]["en"]["description"]="Bad 99 cm"
        self.assertEqual(localize_content(self.profile,SITE,ENGINE,source,"en",cache)["language"],"pt-PT")
        cache["entries"]["1"]["translations"]["de"]["name"]="Other"
        self.assertEqual(localize_content(self.profile,SITE,ENGINE,source,"de",cache)["language"],"pt-PT")

    def test_review_flag_cannot_be_bypassed_by_cached_pair(self):
        source=item(1)
        cache,_=self.reconcile([source])
        cache["reviewRequired"]=[["1","en"]]
        self.assertEqual(localize_content(self.profile,SITE,ENGINE,source,"en",cache)["language"],"pt-PT")
        before=self.calls
        cache, report=self.reconcile([source],cache,max_attempts=1)
        self.assertEqual(report["reused"],3)
        self.assertEqual(self.calls,before+2)
        self.assertEqual(cache["reviewRequired"],[])
        cache["reviewRequired"]=[["1","unknown"]]
        self.assertEqual(localize_content(self.profile,SITE,ENGINE,source,"en",cache)["language"],"pt-PT")

    def test_config_projection_and_curated_labels(self):
        path=Path(__file__).resolve().parents[1]/"examples/site-config.example.json"
        self.assertEqual(len(load_config(path)),2)
        for field in ("affiliate_url","price","stock","brand","password","image"):
            bad={**PROFILE,"fields":{field:500}}
            with self.assertRaises(ValueError):
                validate_content_localization(bad)
        with self.assertRaises(ValueError):
            snapshot_hash(PROFILE,[item(1),item(1)])
        with self.assertRaises(ValueError):
            snapshot_hash(PROFILE,[{**item(1),"price":5}])
        self.assertEqual(translate_label("Ver","en",{"Ver":{"en":"View"}}),"View")
        self.assertEqual(translate_label("Other","en",{"Ver":{"en":"View"}}),"Other")
        preserved={**PROFILE,"mode":"preserve_source"}
        cache,_=self.reconcile([item(1)])
        self.assertEqual(localize_content(preserved,SITE,ENGINE,item(1),"en",cache)["language"],"pt-PT")
        with self.assertRaises(ValueError):
            reconcile(preserved,SITE,ENGINE,[item(1)],{},self.translate)

    def test_file_worker_source_change_corrupt_cache_and_private_mode(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"source.json"
            sidecar=path.with_name(path.name+".translations.json")
            def write(records,complete=True):
                path.write_text(json.dumps({"schema":1,"site":SITE,"complete":complete,"records":records}),encoding="utf-8")
            write([item(1),item(2)])
            source_bytes=path.read_bytes()
            report=refresh_file(PROFILE,SITE,ENGINE,path,self.translate,max_attempts=8)
            self.assertEqual(report["status"],"complete")
            self.assertEqual(sidecar.stat().st_mode & 0o777,0o600)
            self.assertEqual(path.read_bytes(),source_bytes)
            original=sidecar.read_bytes()
            report=refresh_file(PROFILE,SITE,ENGINE,path,self.translate)
            self.assertEqual(report["attempted"],0)
            self.assertEqual(sidecar.read_bytes(),original)
            write([item(2),item(3)])
            def change(text,source,target):
                write([item(3),item(4)])
                return self.translate(text,source,target)
            self.assertEqual(refresh_file(PROFILE,SITE,ENGINE,path,change)["status"],"source_changed")
            self.assertEqual(sidecar.read_bytes(),original)
            sidecar.write_text("{bad",encoding="utf-8")
            self.assertEqual(refresh_file(PROFILE,SITE,ENGINE,path,self.translate)["status"],"complete")
            original=sidecar.read_bytes()
            write([],False)
            with self.assertRaises(ValueError):
                refresh_file(PROFILE,SITE,ENGINE,path,self.translate)
            self.assertEqual(sidecar.read_bytes(),original)
            write([],True)
            self.assertEqual(refresh_file(PROFILE,SITE,ENGINE,path,self.translate)["available"],0)
            self.assertEqual(json.loads(sidecar.read_text())["entries"],{})

    def test_file_worker_refuses_symlink_sidecar(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"source.json"
            path.write_text(json.dumps({"schema":1,"site":SITE,"complete":True,"records":[item(1)]}))
            target=Path(tmp)/"unrelated"
            target.write_text("unchanged")
            path.with_name(path.name+".translations.json").symlink_to(target)
            with self.assertRaises(ValueError):
                refresh_file(PROFILE,SITE,ENGINE,path,self.translate)
            self.assertEqual(target.read_text(),"unchanged")

if __name__=="__main__":
    unittest.main()
