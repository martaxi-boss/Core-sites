"""Generate a synthetic Python overlay for the JavaScript parity test."""
import json

from growth_engine.content_localization import reconcile, profile_hash, source_hash

profile={"mode":"translated_overlay","source_language":"pt-PT","target_languages":["en","fr"],
         "fields":{"title":500,"description":12000},"max_items":300}
record={"id":"example-1","text":{"title":"Marca 📦","description":"Medição 12,5 cm; peça ٣ mm."},"protected":["Marca"]}
def translate(text,source,target):
    return {"text":target+" "+text.replace("12,5","12.5"),"review_required":target=="fr"}
overlay,report=reconcile(profile,"example","fixture-v1",[record],{},translate)
assert report["available"]==1 and report["review_required"]==1
print(json.dumps({"profile":profile,"record":record,"overlay":overlay,
                  "profileHash":profile_hash(profile),"sourceHash":source_hash(profile,record)},ensure_ascii=False))
