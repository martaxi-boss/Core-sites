// Server-side Node adapter. No network, DOM, URL rewriting or model loading.
import {createHash} from "node:crypto";
const own=(o,k)=>Object.hasOwn(o,k);
const record=v=>!!v&&typeof v==="object"&&!Array.isArray(v);
const keys=(v,expected)=>record(v)&&Object.keys(v).length===expected.length&&expected.every(k=>own(v,k));
const full=(re,v)=>typeof v==="string"&&v.match(re)?.[0]===v;
const siteRe=/^[a-z0-9][a-z0-9-]{0,39}$/;
const idRe=/^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$/;
const engineRe=/^[A-Za-z0-9][A-Za-z0-9_.:-]{0,199}$/;
const languageRe=/^[A-Za-z]{2,3}(?:-[A-Za-z0-9]{2,8})*$/;
const forbidden=new Set("id url uri href link affiliate tracking image price currency stock sku brand supplier seller inventory availability secret token password credential checkout payment email ip phone prototype constructor".split(" "));
const tag=v=>full(languageRe,v)&&v.length<=40;
const field=v=>full(/^[a-z][a-z0-9_]{0,39}$/,v)&&!v.split("_").some(x=>forbidden.has(x));
const exact=full;
const invalidText=/[\u0000-\u0008\u000b\u000c\u000e-\u001f\u007f<>]/;
function hasLoneSurrogate(value){
 for(let i=0;i<value.length;i++){
  const n=value.charCodeAt(i);
  if(n>=0xd800&&n<=0xdbff){
   if(i+1>=value.length)return true;
   const next=value.charCodeAt(++i);if(next<0xdc00||next>0xdfff)return true;
  }else if(n>=0xdc00&&n<=0xdfff)return true;
 }
 return false;
}
const text=(v,max)=>typeof v==="string"&&v.trim().length>0&&v.length<=max&&!invalidText.test(v)&&!hasLoneSurrogate(v);
const digest=v=>createHash("sha256").update(JSON.stringify(v),"utf8").digest("hex");
const sortedEntries=v=>Object.keys(v).sort().map(k=>[k,v[k]]);
export function validateContentLocalization(p){
 if(!keys(p,["mode","source_language","target_languages","fields","max_items"])
    ||!["preserve_source","translated_overlay"].includes(p.mode)||!tag(p.source_language))throw Error("Invalid content localization policy");
 const t=p.target_languages;
 if(!Array.isArray(t)||t.length<1||t.length>20||!t.every(tag)
    ||new Set(t.map(v=>v.toLowerCase())).size!==t.length||t.some(v=>v.toLowerCase()===p.source_language.toLowerCase()))throw Error("Invalid target languages");
 if(!record(p.fields)||Object.keys(p.fields).length<1||Object.keys(p.fields).length>12
    ||!Object.entries(p.fields).every(([k,v])=>field(k)&&Number.isInteger(v)&&v>=1&&v<=20000))throw Error("Invalid public text fields");
 if(!Number.isInteger(p.max_items)||p.max_items<1||p.max_items>2000||p.max_items*t.length>12000)throw Error("Invalid work cap");
 return p;
}
export function profileHash(p){
 validateContentLocalization(p);
 return digest([p.mode,p.source_language,[...p.target_languages].sort(),sortedEntries(p.fields),p.max_items]);
}
function validateRecord(p,r){
 if(!keys(r,["id","text","protected"])||!exact(idRe,r.id)||["constructor","prototype"].includes(r.id)
    ||!keys(r.text,Object.keys(p.fields))||!Object.entries(p.fields).every(([k,v])=>text(r.text[k],v))
    ||!Array.isArray(r.protected)||r.protected.length>32||!r.protected.every(v=>text(v,300))
    ||new Set(r.protected).size!==r.protected.length)throw Error("Invalid projected text record");
}
export function sourceHash(p,r){
 validateRecord(p,r);
 return digest([r.id,sortedEntries(r.text),r.protected]);
}
const nums=s=>(s.match(/\p{Nd}+(?:[.,]\p{Nd}+)*/gu)||[]).map(v=>v.replaceAll(",","."));
function validPair(p,r,pair){
 if(!keys(pair,Object.keys(p.fields)))return false;
 return Object.entries(p.fields).every(([k,limit])=>text(pair[k],limit)
  &&JSON.stringify(nums(r.text[k]))===JSON.stringify(nums(pair[k]))
  &&r.protected.every(term=>!r.text[k].includes(term)||pair[k].includes(term)));
}
function reviewKeys(p,overlay){
 const list=overlay.reviewRequired;
 if(!Array.isArray(list)||list.length>12000)return null;
 const result=new Set();
 for(const item of list){
  if(!Array.isArray(item)||item.length!==2||!exact(idRe,item[0])||!p.target_languages.includes(item[1]))return null;
  result.add(JSON.stringify(item));
 }
 return result.size===list.length?result:null;
}
export function localizeContent(p,site,engine,r,language,overlay,acceptPair=null){
 if(acceptPair!==null&&typeof acceptPair!=="function")throw Error("Invalid local acceptance adapter");
 validateContentLocalization(p);validateRecord(p,r);
 if(!exact(siteRe,site)||!exact(engineRe,engine))throw Error("Invalid localization context");
 const original={text:{...r.text},language:p.source_language};
 if(p.mode!=="translated_overlay"||!p.target_languages.includes(language)||!record(overlay)
    ||overlay.schema!==1||overlay.site!==site||overlay.engine!==engine||overlay.profileHash!==profileHash(p)
    ||!record(overlay.entries)||!own(overlay.entries,r.id))return original;
 const reviews=reviewKeys(p,overlay);
 if(reviews===null||reviews.has(JSON.stringify([r.id,language])))return original;
 const row=overlay.entries[r.id];
 if(!record(row)||row.sourceHash!==sourceHash(p,r)||!record(row.translations)||!own(row.translations,language))return original;
 const pair=row.translations[language];
 if(!validPair(p,r,pair))return original;
 if(acceptPair!==null){
  try{
   if(acceptPair({id:r.id,text:{...r.text},protected:[...r.protected]},{...pair},language)!==true)return original;
  }catch{return original;}
 }
 return {text:{...pair},language};
}
export function translateLabel(source,language,dictionary){
 if(typeof source!=="string"||!record(dictionary)||!own(dictionary,source))return source;
 const entry=dictionary[source],result=record(entry)&&own(entry,language)?entry[language]:null;
 return text(result,20000)?result:source;
}
