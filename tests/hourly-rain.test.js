'use strict';
const test=require('node:test');
const assert=require('node:assert/strict');
const {pack,create}=require('../src/pkjs/hourly-rain');
const BASE=1796121000; // 30-minute offset from the UTC hour.
const env=(...values)=>({instances:[{properties:{hourly_precipitation:{series:{
  start:BASE,stepSec:3600,numericValue:{unit:'%',values}}}}}]});
const bytes=b=>Buffer.from(b);
test('hourly rain keeps 0, missing samples, provider offsets and declared validity',()=>{
  const data=env(9,0,null,72.7,100,35,100);
  data.validUntilMs=(BASE+7205)*1000;
  const frame=bytes(pack(data,0,BASE+3604));
  assert.equal(frame.length,14);
  assert.equal(frame.readUInt32LE(1),BASE+3600);
  assert.equal(frame.readUInt32LE(5),BASE+7205);
  assert.deepEqual([...frame.slice(9)],[0,255,73,100,35]);
  assert.equal(pack(data,0,BASE+7205),null);
  assert.equal(pack(env(9),0,BASE-1),null);
  assert.equal(pack(env(null,undefined,NaN,110,-1),0,BASE),null);
  const mismatch=env(10); mismatch.instances[0].properties.hourly_precipitation.series.numericValue.unit='mm';
  assert.equal(pack(mismatch,0,BASE),null);
});
test('ČHMÚ timestamps close the preceding hour; generic provider buckets are not shifted',()=>{
  const data=env(9,65,0,null,100);
  data.pluginUuid='00866104-6ce5-4ae3-952f-9800f437442c';
  const before=bytes(pack(data,0,BASE+3599)), after=bytes(pack(data,0,BASE+3600));
  assert.equal(before.readUInt32LE(1),BASE);
  assert.deepEqual([...before.slice(9)],[65,0,255,100,255]);
  assert.equal(after.readUInt32LE(1),BASE+3600);
  assert.deepEqual([...after.slice(9)],[0,255,100,255,255]);
  delete data.pluginUuid;
  assert.equal(pack(data,0,BASE+3599)[9],9);
});
test('hourly rain rides the native complication subscription and deduplicates sends',()=>{
  const requests=[],sent=[];
  const mock={subscribeToSource(spec){const entry={spec,closed:false};requests.push(entry);return {unsubscribe(){entry.closed=true;}};}};
  const rain=create({pebble:mock,key:10067,now:()=>BASE*1000,send:(m,ok)=>{sent.push(m);ok();}});
  const source=rain.sourceApi;
  let shared;
  source.subscribeToSource({category:'preferences',item:'complications',onData(){
    shared=source.subscribeToSource({category:'weather',item:'location',properties:['temperature'],
      onData(){},onError(){assert.fail('surprise error');}});
  },onError(){}});
  assert.equal(rain.configure(true,false),true);
  const hint={instanceId:'0',properties:{category:{shortText:{text:'weather'}},item:{shortText:{text:'location'}},index:{numericValue:{value:1}}}};
  requests[0].spec.onData({instances:[hint]});
  assert.equal(requests.length,2);
  assert.deepEqual(requests[1].spec.properties,['temperature','hourly_precipitation']);
  const data=env(0,0,0,0,0);
  data.instances.push(env(0,55,null,95,80).instances[0]);
  requests[1].spec.onData(data);requests[1].spec.onData(data);
  assert.equal(sent.length,1);
  assert.deepEqual(sent[0][10067].slice(9),[0,55,255,95,80]);
  rain.configure(false,false);
  assert.deepEqual(sent[1][10067],[1]);
  requests[1].spec.onData(data);
  assert.equal(sent.length,2);
  shared.unsubscribe();
  assert.equal(requests[1].closed,true);
});
test('no weather complication needs one passive source; incompatible sources retain their original readings',()=>{
  const requests=[],sent=[],callbacks=[];
  const mock={subscribeToSource(spec){const row={spec,closed:false};requests.push(row);return {unsubscribe(){row.closed=true;}};}};
  const rain=create({pebble:mock,key:10067,now:()=>BASE*1000,send:(m,ok)=>{sent.push(m);ok();}});
  rain.configure(true,false);
  rain.ensure();rain.ensure();
  assert.equal(requests.length,1);
  assert.deepEqual(requests[0].spec.properties,['hourly_precipitation']);
  requests[0].spec.onData(env(75,0,0,0,0));
  const scope=rain.sourceApi.subscribeToSource({category:'weather',item:'location',properties:['temperature'],
    onError:e=>callbacks.push(e),onData:e=>callbacks.push(e)});
  assert.equal(requests[0].closed,true);
  requests[1].spec.onError({code:'INVALID_REQUEST'});
  assert.equal(requests[1].closed,true);
  assert.deepEqual(requests[2].spec.properties,['temperature']);
  requests[2].spec.onData({instances:[{}]});
  assert.deepEqual(callbacks,[{instances:[{}]}]);
  assert.deepEqual(sent[1][10067],[1]);
  scope.unsubscribe();
  assert.equal(requests[2].closed,true);
});
