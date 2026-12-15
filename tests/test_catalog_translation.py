import copy
import unittest
from growth_engine.catalog_integration import installation_plan
from growth_engine.catalog_translation import (
    plan_candidates, batches, apply_results, candidate_pair, pair_hash,
    build_approved, read_approved, review_queue, split_text,
)
from growth_engine.content_localization import source_hash, profile_hash

PROFILE = {"mode":"translated_overlay","source_language":"en","target_languages":["fr","de"],
           "fields":{"name":500,"description":12000},"max_items":300}
SITE, ENGINE = "example", "adapter:1"
RECORD = {"id":"item-1","text":{"name":"Brand 20","description":"Length 20 cm."},"protected":["Brand"]}
MANIFEST = {"schema":1,"catalog_source":"external","multilingual":True,"translate_catalog":True,
            "translation_adapter":"google-languageapp","activation":"prepared"}

class CatalogTests(unittest.TestCase):
    def plan(self, records=None, previous=None):
        return plan_candidates(PROFILE,SITE,ENGINE,records if records is not None else [RECORD],previous)

    def complete(self):
        cache,jobs,_ = self.plan()
        return apply_results(cache,jobs,[{"id":j["id"],"text":"Text "+j["text"]} for j in jobs])

    def approval(self, cache):
        approvals = []
        for lang in PROFILE["target_languages"]:
            pair = candidate_pair(PROFILE,SITE,ENGINE,RECORD,lang,cache)
            approvals.append({"id":RECORD["id"],"language":lang,"sourceHash":source_hash(PROFILE,RECORD),
                "candidateHash":pair_hash(pair),"targetHash":pair_hash(pair),"decision":"approved",
                "reviewedFields":sorted(PROFILE["fields"])})
        return {"schema":1,"site":SITE,"engine":ENGINE,"profileHash":profile_hash(PROFILE),
                "production_authorized":True,"reviewedBy":"synthetic reviewer","approvals":approvals}

    def test_selective_activation(self):
        self.assertFalse(installation_plan()["translation_selected"])
        plan = installation_plan(MANIFEST,PROFILE)
        self.assertTrue(plan["translation_selected"])
        self.assertFalse(plan["provider_calls_permitted"])
        self.assertFalse(plan["production_authorized"])
        for bad in ({"catalog_source":"none"},{"multilingual":False},{"translate_catalog":False}):
            with self.assertRaises(ValueError):
                installation_plan({**MANIFEST,**bad},PROFILE)
        self.assertTrue(installation_plan({**MANIFEST,"activation":"candidates"},PROFILE)["provider_calls_permitted"])
        self.assertFalse(installation_plan({**MANIFEST,"activation":"production"},PROFILE)["production_authorized"])
        off = {**MANIFEST,"translate_catalog":False,"translation_adapter":None,"activation":"disabled"}
        self.assertIn("source_refresh",installation_plan(off)["modules"])
        self.assertNotIn("catalog_candidates",installation_plan(off)["modules"])

    def test_checkpoint_and_field_reuse(self):
        cache,jobs,_ = self.plan()
        self.assertEqual(len(jobs),4)
        one = apply_results(cache,jobs,[{"id":jobs[0]["id"],"text":jobs[0]["text"]}])
        self.assertEqual(len(self.plan(previous=one)[1]),3)
        cache = self.complete()
        self.assertEqual(len(self.plan(previous=cache)[1]),0)
        changed = copy.deepcopy(RECORD)
        changed["text"]["description"] = "Length 30 cm."
        self.assertEqual({j["field"] for j in self.plan([changed],cache)[1]},{"description"})
        self.assertEqual(len(self.plan([changed],cache)[1]),2)
        self.assertEqual(self.plan([],cache)[0]["entries"],{})
        self.assertEqual(len(plan_candidates(PROFILE,"other",ENGINE,[RECORD],cache)[1]),4)

    def test_candidate_not_public(self):
        cache = self.complete()
        self.assertEqual(read_approved(PROFILE,SITE,ENGINE,RECORD,"fr",cache)["language"],"en")
        self.assertEqual(len(review_queue(PROFILE,SITE,ENGINE,[RECORD],cache)),2)
        with self.assertRaises(ValueError):
            build_approved(PROFILE,SITE,ENGINE,[RECORD],cache,None)
        with self.assertRaises(ValueError):
            build_approved(PROFILE,SITE,ENGINE,[RECORD],cache,None,require_complete=False)
        approval = self.approval(cache)
        stale = copy.deepcopy(approval)
        stale["approvals"][0]["targetHash"] = "invalid"
        with self.assertRaises(ValueError):
            build_approved(PROFILE,SITE,ENGINE,[RECORD],cache,stale)
        overlay,report = build_approved(PROFILE,SITE,ENGINE,[RECORD],cache,approval)
        self.assertEqual(report["approved"],2)
        self.assertEqual(read_approved(PROFILE,SITE,ENGINE,RECORD,"fr",overlay)["language"],"fr")
        self.assertEqual(review_queue(PROFILE,SITE,ENGINE,[RECORD],cache,overlay),[])
        again,report = build_approved(PROFILE,SITE,ENGINE,[RECORD],cache,None,overlay,require_complete=False)
        self.assertEqual(report["reused"],2)
        changed = copy.deepcopy(RECORD)
        changed["text"]["description"] = "Length 30 cm."
        next_cache = self.plan([changed],cache)[0]
        next_overlay,report = build_approved(PROFILE,SITE,ENGINE,[changed],next_cache,None,again,require_complete=False)
        self.assertEqual(report["pending"],2)
        self.assertEqual(read_approved(PROFILE,SITE,ENGINE,changed,"fr",next_overlay)["language"],"en")

    def test_response_and_split(self):
        cache,jobs,_ = self.plan()
        with self.assertRaises(ValueError):
            apply_results(cache,jobs,[{"id":"unknown","text":"Text"}])
        with self.assertRaises(ValueError):
            apply_results(cache,jobs,[{"id":jobs[0]["id"],"text":"Text"}]*2)
        text = ("A complete sentence. "*300).strip()
        parts = split_text(text,[])
        self.assertEqual("".join(parts),text)
        self.assertTrue(all(len(p)<=5000 for p in parts))
        with self.assertRaises(ValueError):
            split_text("a"*5001,[])
        self.assertEqual(len(list(batches(jobs,max_items=1))),4)

if __name__ == "__main__":
    unittest.main()
