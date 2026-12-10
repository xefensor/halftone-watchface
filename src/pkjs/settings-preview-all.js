'use strict';
var current=require('./settings-preview-current-idle');
function withIdle(historical,idle){
  return Object.assign({},historical,{
    frames:Object.assign({},historical.frames,idle.frames),
    currentIdle:{pbwSha256:idle.pbwSha256,nativePayloadSha256:idle.nativePayloadSha256}
  });
}
module.exports=Object.assign(withIdle(require('./settings-preview'),current.emery),{
  applicationVersion:'1.10.4',round:withIdle(require('./settings-preview-round'),current.gabbro)
});
