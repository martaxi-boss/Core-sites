// Framework-neutral ESM equivalent of the Python policy; no dependencies.
// Use a trusted server-resolved country only, never raw visitor headers.
const countryCode = /^[A-Z]{2}$(?![\s\S])/;
const languageTag = /^[A-Za-z]{2,3}(?:-[A-Za-z0-9]{2,8})*$(?![\s\S])/;
const keys = ["enabled","default_language","fallback_language","country_languages","locale_prefixes","public_paths","public_prefixes","excluded_prefixes","localized_home_paths"];
const required = keys.slice(0,7);
const record = value => value !== null && typeof value === "object" && !Array.isArray(value);
const validLanguage = value => typeof value === "string" && value.length <= 40 && languageTag.test(value);
export const safePath = value => typeof value === "string" && value.length >= 1 && Array.from(value).length <= 2048 &&
  value.startsWith("/") && !value.includes("//") && !/[?#%\\\x00-\x20\x7f]/u.test(value) &&
  !value.split("/").some(part => part === "." || part === "..");
const prefixPath = value => safePath(value) && value !== "/" && value.endsWith("/");
const own = (value,key) => Object.hasOwn(value,key);
const list = (value,test,max) => Array.isArray(value) && value.length <= max &&
  value.every(test) && new Set(value).size === value.length;
const excluded = (policy,path) => (policy.excluded_prefixes ?? []).some(p=>path===p.slice(0,-1)||path.startsWith(p));
const isPublic = (policy,path) => !excluded(policy,path) &&
  (policy.public_paths.includes(path)||policy.public_prefixes.some(p=>path.startsWith(p)));
export function validateLanguageRouting(policy){
  if(!record(policy)||required.some(k=>!own(policy,k))||Object.keys(policy).some(k=>!keys.includes(k))||
     typeof policy.enabled!=="boolean")throw new Error("Invalid language routing policy");
  const prefixes=policy.locale_prefixes,countries=policy.country_languages;
  if(!record(prefixes)||Object.keys(prefixes).length<1||Object.keys(prefixes).length>40||
     Object.entries(prefixes).some(([p,l])=>!prefixPath(p)||!validLanguage(l)))throw new Error("Invalid language prefixes");
  const ps=Object.keys(prefixes);
  if(ps.some(a=>ps.some(b=>a!==b&&b.startsWith(a))))throw new Error("Overlapping locale prefixes");
  const langs=new Set(Object.values(prefixes));
  if(new Set([...langs].map(l=>l.toLowerCase())).size!==langs.size||
     !["default_language","fallback_language"].every(k=>validLanguage(policy[k])&&langs.has(policy[k])))
     throw new Error("Invalid language defaults");
  if(!record(countries)||Object.keys(countries).length>249||
     Object.entries(countries).some(([c,l])=>!countryCode.test(c)||!validLanguage(l)||!langs.has(l)))
     throw new Error("Invalid country mapping");
  if(!list(policy.public_paths,safePath,200)||!list(policy.public_prefixes,prefixPath,80)||
     !list(own(policy,"excluded_prefixes")?policy.excluded_prefixes:[],prefixPath,80)||
     (!policy.public_paths.length&&!policy.public_prefixes.length))throw new Error("Invalid public routes");
  if([...policy.public_paths,...policy.public_prefixes].some(p=>ps.some(prefix=>p.startsWith(prefix))))
     throw new Error("Public base routes contain locale prefixes");
  const homes=own(policy,"localized_home_paths")?policy.localized_home_paths:{};
  if(!record(homes)||Object.keys(homes).some(p=>!own(prefixes,p))||
     Object.entries(homes).some(([p,path])=>!safePath(path)||!path.startsWith(p))||
     (Object.keys(homes).length&&!policy.public_paths.includes("/")))throw new Error("Invalid localized homes");
  for(const [p,path] of Object.entries(homes)){
    const rest="/"+path.slice(p.length);
    if((rest!=="/"&&isPublic(policy,rest))||excluded(policy,path))throw new Error("Conflicting localized home");
  }
  return policy;
}
const unmanaged=()=>({language:null,source:"unmanaged",prefix:null,base_path:null,cache_control:null});
export function resolveLanguage(policy,path,country=null){
  validateLanguageRouting(policy);
  if(!safePath(path)||excluded(policy,path))return unmanaged();
  for(const [prefix,language] of Object.entries(policy.locale_prefixes)){
    if(!path.startsWith(prefix))continue;
    const root=path===(policy.localized_home_paths??{})[prefix]?"/":"/"+path.slice(prefix.length);
    if(!isPublic(policy,root))return unmanaged();
    return {language,source:"explicit",prefix,base_path:root,cache_control:policy.enabled?"private, no-store":null};
  }
  if(!isPublic(policy,path))return unmanaged();
  if(!policy.enabled)return {language:policy.default_language,source:"default",prefix:null,base_path:path,cache_control:null};
  const language=typeof country==="string"&&countryCode.test(country)&&own(policy.country_languages,country)
    ?policy.country_languages[country]:policy.fallback_language;
  return {language,source:"geo",prefix:null,base_path:path,cache_control:"private, no-store"};
}
export function localizedPath(policy,prefix,path){
  validateLanguageRouting(policy);
  if(typeof prefix!=="string"||!own(policy.locale_prefixes,prefix)||!safePath(path)||!isPublic(policy,path))return path;
  const result=path==="/"?((policy.localized_home_paths??{})[prefix]??prefix):prefix+path.slice(1);
  return excluded(policy,result)?path:result;
}
