// Public approved-overlay reader; never expose a candidate checkpoint.
import {localizeContent} from "./content-localization.mjs";
export function readApprovedCatalog(profile, site, engine, record, language, overlay, acceptPair=null){
 const approved = overlay?.mode === "reviewed-catalog-overlay-v1"
   && overlay?.production_authorized === true && overlay?.initial_full_approval === true;
 return localizeContent(profile,site,engine,record,language,approved?overlay:null,acceptPair);
}
