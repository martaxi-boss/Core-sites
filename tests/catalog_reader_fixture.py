import json
from growth_engine.catalog_translation import plan_candidates,apply_results,candidate_pair,pair_hash,build_approved
from growth_engine.content_localization import source_hash,profile_hash

p={"mode":"translated_overlay","source_language":"en","target_languages":["fr"],"fields":{"name":500},"max_items":300}
r={"id":"example","text":{"name":"Brand 20"},"protected":["Brand"]}
site,engine="example","adapter:1"
cache,jobs,_=plan_candidates(p,site,engine,[r])
cache=apply_results(cache,jobs,[{"id":j["id"],"text":"Marque Brand 20"} for j in jobs])
pair=candidate_pair(p,site,engine,r,"fr",cache)
manifest={"schema":1,"site":site,"engine":engine,"profileHash":profile_hash(p),"production_authorized":True,"reviewedBy":"synthetic",
 "approvals":[{"id":r["id"],"language":"fr","sourceHash":source_hash(p,r),"candidateHash":pair_hash(pair),"targetHash":pair_hash(pair),"decision":"approved","reviewedFields":["name"]}]}
approved,_=build_approved(p,site,engine,[r],cache,manifest)
print(json.dumps({"profile":p,"record":r,"site":site,"engine":engine,"cache":cache,"approved":approved}))
