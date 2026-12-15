// Optional, independently deployed translation endpoint. No live catalogue or credentials.
// Required Script Properties: TRANSLATION_SECRET (64 hex), TRANSLATION_PAIRS
// (JSON array of source>target language pairs), TRANSLATION_MAX_CALLS (1..4000).
// Set a conservative cap within the actual provider/account quotas.
const LANG_CODE = /^[a-z]{2,3}(?:-[A-Za-z0-9]{2,8})?$/;
const WINDOW_MS = 86400000;
const MAX_SKEW = 300000;

function reply_(data) {
  return ContentService.createTextOutput(JSON.stringify(data))
    .setMimeType(ContentService.MimeType.JSON);
}
function hex_(bytes) {
  return bytes.map(b => ('0' + (b & 255).toString(16)).slice(-2)).join('');
}
function equal_(a, b) {
  if (typeof a !== 'string' || a.length !== b.length) return false;
  let diff = 0;
  for (let i = 0; i < a.length; i++) diff |= a.charCodeAt(i) ^ b.charCodeAt(i);
  return diff === 0;
}
function doGet() { return reply_({ok: false, error: 'POST_REQUIRED'}); }
function doPost(e) {
  const start = Date.now();
  const p = PropertiesService.getScriptProperties();
  const secret = p.getProperty('TRANSLATION_SECRET');
  if (!secret || !/^[0-9a-f]{64}$/.test(secret)) return reply_({ok:false,error:'NOT_CONFIGURED'});
  let req, pairs, maxCalls;
  try {
    pairs = JSON.parse(p.getProperty('TRANSLATION_PAIRS') || 'null');
    const cap = p.getProperty('TRANSLATION_MAX_CALLS');
    if (!cap || !/^[1-9][0-9]{0,3}$/.test(cap)) throw Error('config');
    maxCalls = Number(cap);
    if (maxCalls > 4000 || !Array.isArray(pairs) || !pairs.length || pairs.length > 200 ||
        new Set(pairs).size !== pairs.length || pairs.some(pair => typeof pair !== 'string' || pair.split('>').length !== 2 || !pair.split('>').every(code => LANG_CODE.test(code)) || pair.split('>')[0] === pair.split('>')[1])) throw Error('config');
    const raw = e && e.postData && e.postData.contents;
    if (!raw || raw.length > 100000) throw Error('size');
    const envelope = JSON.parse(raw);
    if (typeof envelope.payload !== 'string' || !/^[0-9a-f]{64}$/.test(envelope.signature)) throw Error('auth');
    const expected = hex_(Utilities.computeHmacSha256Signature(envelope.payload, secret, Utilities.Charset.UTF_8));
    if (!equal_(envelope.signature, expected)) throw Error('auth');
    req = JSON.parse(envelope.payload);
    if (!Number.isSafeInteger(req.timestamp) || Math.abs(Date.now()-req.timestamp)>MAX_SKEW ||
        !Array.isArray(req.items) || req.items.length<1 || req.items.length>12) throw Error('format');
    const ids = new Set(); let chars=0;
    for (const item of req.items) {
      if (!item || typeof item.id !== 'string' || !/^[0-9a-f]{64}$/.test(item.id) || ids.has(item.id) ||
          typeof item.source !== 'string' || typeof item.lang !== 'string' || !pairs.includes(item.source+'>'+item.lang) || typeof item.text !== 'string' || !item.text.trim() || item.text.length>5000) throw Error('item');
      ids.add(item.id); chars+=item.text.length;
    }
    if (chars>20000) throw Error('batch');
  } catch (_) { return reply_({ok:false,error:'INVALID_REQUEST'}); }
  const lock=LockService.getScriptLock();
  if (!lock.tryLock(1000)) return reply_({ok:false,error:'BUSY'});
  try {
    const now=Date.now();
    const last=Number(p.getProperty('LAST_TIMESTAMP')||'0');
    if(req.timestamp<=last || Math.abs(now-req.timestamp)>MAX_SKEW) return reply_({ok:false,error:'REPLAY_OR_CLOCK'});
    let since=Number(p.getProperty('QUOTA_SINCE')||'0');
    let used=Number(p.getProperty('QUOTA_USED')||'0');
    if(!Number.isSafeInteger(last)||last<0||!Number.isSafeInteger(since)||since<0||since>now||!Number.isSafeInteger(used)||used<0||used>maxCalls) return reply_({ok:false,error:'INVALID_QUOTA_STATE'});
    if(now-since>=WINDOW_MS){since=now;used=0;}
    if(used+req.items.length>maxCalls) return reply_({ok:false,error:'LOCAL_QUOTA_LIMIT'});
    // Reserve all calls before doing work. An interrupted request still counts.
    p.setProperties({LAST_TIMESTAMP:String(req.timestamp),QUOTA_SINCE:String(since),QUOTA_USED:String(used+req.items.length)});
    const results=[];
    let interrupted=false;
    for (const item of req.items) {
      if(Date.now()-start>210000){interrupted=true;break;}
      try {
        const translated=LanguageApp.translate(item.text,item.source,item.lang);
        if(typeof translated!=='string'||!translated.trim())throw Error('empty');
        results.push({id:item.id,text:translated});
      } catch (_) { interrupted=true;break; }
    }
    return reply_({ok:true,results:results,interrupted:interrupted});
  } finally {lock.releaseLock();}
}
