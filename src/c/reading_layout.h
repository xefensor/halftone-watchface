#pragma once

#include <stdbool.h>

enum { READING_COLUMN_WIDTH=100, READING_CONTENT_WIDTH=72,
       READING_ICON_GAP=4, READING_UNIT_GAP=2, READING_NUMBER_MIN=22 };

typedef struct {
  int point, number_width, width;
  bool icon, unit_below, overflow;
} ReadingNumberLayout;

/* Numeric outlines scale exactly with point size. Units stay at Roboto22.
 * Prefer the large role, then yield optional decoration before moving a unit
 * onto a free second line. A necessary caption always keeps that line. */
static inline ReadingNumberLayout reading_number_layout(float width_at_100,
    int preferred, int unit_width, int icon_size, bool icon, bool required_icon,
    bool caption) {
  ReadingNumberLayout out={0,0,0,icon,false,true};
  if(width_at_100<=0||unit_width>READING_CONTENT_WIDTH)return out;
  if(preferred>46)preferred=46;
  if(preferred<24)preferred=24;
  preferred&=~1;
  const int usual_minimum=preferred>32?32:preferred>28?preferred:24;
  for(unsigned pass=0;pass<3;++pass) {
    if(pass==1) {
      if(!unit_width||caption)continue;
      out.unit_below=true;
    }
    if(pass==2)out.unit_below=false;
    const int minimum=pass?22:usual_minimum;
    for(int point=preferred;point>=minimum;point-=2) {
      const int number=(int)(width_at_100*point/100+0.999f);
      const int unit=!out.unit_below&&unit_width?unit_width+READING_UNIT_GAP:0;
      int width=number+unit+(out.icon?icon_size+READING_ICON_GAP:0);
      if(width>READING_CONTENT_WIDTH&&out.icon&&!required_icon) {
        out.icon=false;width=number+unit;
      }
      if(width<=READING_CONTENT_WIDTH) {
        out.point=point;out.number_width=number;out.width=width;
        out.overflow=false;return out;
      }
    }
  }
  out.unit_below=false;
  return out;
}

/* Inputs belong to numeric slots only. Text, empty and bitmap-only homes have
 * width_at_100 == 0 and cannot reduce the other home's numeric role. */
typedef struct {
  float width_at_100;
  int unit_width,icon_size;
  bool icon,required_icon,keep_unit_inline;
} ReadingNumberInput;

static inline ReadingNumberLayout reading_number_at_in(ReadingNumberInput in,int point,int width) {
  ReadingNumberLayout out={point,0,0,in.icon,false,true};
  if(in.width_at_100<=0||in.unit_width>width)return out;
  out.number_width=(int)(in.width_at_100*point/100+0.999f);
  for(unsigned pass=0;pass<2;++pass) {
    if(pass){if(!in.unit_width||in.keep_unit_inline)break;out.unit_below=true;}
    out.width=out.number_width+(!out.unit_below&&in.unit_width?in.unit_width+READING_UNIT_GAP:0)+
        (out.icon?in.icon_size+READING_ICON_GAP:0);
    if(out.width>width&&out.icon&&!in.required_icon){
      out.width-=in.icon_size+READING_ICON_GAP;out.icon=false;
    }
    if(out.width<=width){out.overflow=false;return out;}
  }
  out.unit_below=false;
  return out;
}

static inline bool reading_number_pair_at(const ReadingNumberInput in[2],int point,
    const int widths[2],ReadingNumberLayout out[2]) {
  bool fits=true;
  for(unsigned i=0;i<2;++i){
    out[i]=reading_number_at_in(in[i],point,widths[i]);
    if(in[i].width_at_100>0&&out[i].overflow)fits=false;
  }
  return fits;
}

/* Choose once before vertical layout and reuse these exact per-slot results
 * when painting. A number and its unit stay on one line whenever they fit
 * at the readable floor. Only truly overlong readings may use a free second
 * line for the unit. Captions keep their line and mandatory icons stay.
 * Both numeric homes still share the largest size that meets those rules. */
static inline void reading_number_pair_in(const ReadingNumberInput in[2],int preferred,
    const int widths[2],ReadingNumberLayout out[2]) {
  if(preferred>46)preferred=46;
  if(preferred<24)preferred=24;
  preferred&=~1;
  ReadingNumberInput fit[2]={in[0],in[1]};
  fit[0].keep_unit_inline=fit[1].keep_unit_inline=true;
  if(reading_number_pair_at(fit,preferred,widths,out))return;

  bool can_wrap=false;
  for(unsigned i=0;i<2;++i){
    if(in[i].unit_width&&out[i].overflow&&!in[i].keep_unit_inline&&
        reading_number_at_in(fit[i],READING_NUMBER_MIN,widths[i]).overflow){
      fit[i].keep_unit_inline=false;can_wrap=true;
    }
  }
  // With the wrap policy fixed, fit can only get easier as point size
  // decreases. Retain the floor result even if the pair can't both fit.
  if(!reading_number_pair_at(fit,READING_NUMBER_MIN,widths,out))return;
  int low=0,high=(preferred-READING_NUMBER_MIN)/2-(can_wrap?0:1);
  while(low<high){
    const int mid=low+(high-low+1)/2;
    ReadingNumberLayout probe[2];
    if(reading_number_pair_at(fit,READING_NUMBER_MIN+2*mid,widths,probe)){
      out[0]=probe[0];out[1]=probe[1];low=mid;
    }else high=mid-1;
  }
}

static inline ReadingNumberLayout reading_number_at(ReadingNumberInput in,int point) {
  return reading_number_at_in(in,point,READING_CONTENT_WIDTH);
}
static inline void reading_number_pair(const ReadingNumberInput in[2],int preferred,ReadingNumberLayout out[2]) {
  const int widths[]={READING_CONTENT_WIDTH,READING_CONTENT_WIDTH};
  reading_number_pair_in(in,preferred,widths,out);
}
