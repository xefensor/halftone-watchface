#pragma once
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <string.h>

enum { RAIN_HOUR=3600, RAIN_SLOTS=5, RAIN_VISIBLE=3, RAIN_UNKNOWN=255, RAIN_FRAME=14 };
typedef struct { uint32_t base, expires; uint8_t chance[RAIN_SLOTS]; } HourlyRain;
typedef struct { uint32_t starts[RAIN_VISIBLE]; uint8_t chance[RAIN_VISIBLE]; } RainGlance;

static inline uint32_t rain_u32(const uint8_t *p) {
  return (uint32_t)p[0] | (uint32_t)p[1]<<8 | (uint32_t)p[2]<<16 | (uint32_t)p[3]<<24;
}
static inline bool rain_decode(HourlyRain *out,const uint8_t *data,size_t size,uint32_t now) {
  if(!data||!size||data[0]!=1)return false;
  if(size==1){memset(out,0,sizeof(*out));return true;}
  if(size!=RAIN_FRAME)return false;
  const uint32_t base=rain_u32(data+1), expires=rain_u32(data+5);
  if(!base||base>now||expires<=now||expires<=base||expires-base>2*RAIN_HOUR||
      base>UINT32_MAX-RAIN_SLOTS*RAIN_HOUR)return false;
  for(unsigned i=0;i<RAIN_SLOTS;i++)if(data[9+i]>100&&data[9+i]!=RAIN_UNKNOWN)return false;
  memset(out,0,sizeof(*out));
  out->base=base;out->expires=expires;
  memcpy(out->chance,data+9,RAIN_SLOTS);
  return true;
}
static inline bool rain_glance(const HourlyRain *stored,uint32_t now,RainGlance *out) {
  if(!stored->base||now<stored->base||now>=stored->expires)return false;
  const unsigned offset=(now-stored->base)/RAIN_HOUR;
  bool any=false;
  for(unsigned i=0;i<RAIN_VISIBLE;i++){
    const unsigned position=offset+i;
    out->chance[i]=position<RAIN_SLOTS?stored->chance[position]:RAIN_UNKNOWN;
    out->starts[i]=stored->base+position*RAIN_HOUR;
    any|=out->chance[i]!=RAIN_UNKNOWN;
  }
  return any;
}
