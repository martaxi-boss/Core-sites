// Offline Apps Script protocol regression; provider calls are mocked.
const assert=require('node:assert/strict'), fs=require('node:fs'), vm=require('node:vm'), crypto=require('node:crypto');
const secret='a'.repeat(64), props={TRANSLATION_SECRET:secret,TRANSLATION_PAIRS:JSON.stringify(['en>fr','de>en']),TRANSLATION_MAX_CALLS:'3'};
let calls=0;
const ctx={
 PropertiesService:{getScriptProperties:()=>({getProperty:k=>props[k]??null,setProperties:o=>Object.assign(props,o)})},
 ContentService:{MimeType:{JSON:'json'},createTextOutput:t=>({setMimeType:()=>JSON.parse(t)})},
 Utilities:{Charset:{UTF_8:'UTF-8'},computeHmacSha256Signature:(a,b)=>Array.from(crypto.createHmac('sha256',b).update(a,'utf8').digest())},
 LockService:{getScriptLock:()=>({tryLock:()=>true,releaseLock:()=>{}})},
 LanguageApp:{translate:(t,source,target)=>{calls++;return source+'>'+target+' '+t}}
};
vm.createContext(ctx);
vm.runInContext(fs.readFileSync(__dirname+'/../examples/translation/google-languageapp/Code.gs','utf8'),ctx);
function make(ts,key=secret,source='en',lang='fr'){
 const payload=JSON.stringify({timestamp:ts,items:[{id:'b'.repeat(64),source,lang,text:'Example 20 cm.'}]});
 return {postData:{contents:JSON.stringify({payload,signature:crypto.createHmac('sha256',key).update(payload).digest('hex')})}};
}
const now=Date.now();
assert.equal(ctx.doPost(make(now,'c'.repeat(64))).ok,false);
assert.equal(ctx.doPost(make(now,secret,'fr','en')).ok,false);
assert.equal(calls,0);
assert.equal(ctx.doPost(make(now)).ok,true);
assert.equal(ctx.doPost(make(now)).error,'REPLAY_OR_CLOCK');
assert.equal(ctx.doPost(make(now+1,secret,'de','en')).ok,true);
assert.equal(calls,2);
props.QUOTA_USED='3';
assert.equal(ctx.doPost(make(now+2)).error,'LOCAL_QUOTA_LIMIT');
props.QUOTA_USED='0.5';
assert.equal(ctx.doPost(make(now+3)).error,'INVALID_QUOTA_STATE');
props.QUOTA_USED='0';props.QUOTA_SINCE=String(now+100000);
assert.equal(ctx.doPost(make(now+4)).error,'INVALID_QUOTA_STATE');
assert.equal(calls,2);
console.log('PASS signed translation, language policy, replay and quota caps');
