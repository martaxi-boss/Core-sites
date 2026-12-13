import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import {resolveLanguage,localizedPath,validateLanguageRouting} from "../adapters/language-policy.mjs";
const {policy,cases,paths}=JSON.parse(readFileSync(new URL("../examples/language-routing-vectors.json",import.meta.url),"utf8"));
for(const [path,country,language,source,prefix,base_path,cache_control,enabled=true] of cases){
 assert.deepEqual(resolveLanguage({...policy,enabled},path,country),{language,source,prefix,base_path,cache_control},path);
}
for(const [prefix,path,expected] of paths)assert.equal(localizedPath(policy,prefix,path),expected);
for(const changes of [{fallback_language:"xx"},{country_languages:{ca:"fr"}},{country_languages:{"CA\n":"fr"}},{locale_prefixes:{"/en/":"en\n","/fr/":"fr"}},{country_languages:{CA:"xx"}},
 {locale_prefixes:{"/en/":"en","/en/us/":"en"}},{locale_prefixes:{"/":"en"}},
 {public_paths:["//foreign.invalid"]},{public_prefixes:["/"]},{public_paths:["/en/catalog"]},
 {public_paths:["/","/accueil"]},{excluded_prefixes:null},{localized_home_paths:{"/fr/":"/it/start"}},
 {enabled:1},{unknown_key:true}]){
 assert.throws(()=>validateLanguageRouting({...policy,...changes}));
}
const other={...policy,default_language:"ja",fallback_language:"en",country_languages:{JP:"ja"},locale_prefixes:{"/ja/":"ja","/en/":"en"},localized_home_paths:{}};
assert.equal(resolveLanguage(other,"/catalog","JP").language,"ja");
assert.equal(resolveLanguage(policy,"/catalog","JP").language,"en");
console.log("UNIVERSAL_LANGUAGE_CONTRACT=PASS shared offline Python/JS vectors");
