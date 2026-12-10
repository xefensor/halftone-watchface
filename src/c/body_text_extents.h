#pragma once

#include "generated_body_metrics.h"

typedef struct { int ascent, descent; } BodyTextExtents;

/* The generated font metrics use the same glyph index for both axes.
 * Layout usually needs both; decode and find each glyph just once. */
static inline BodyTextExtents body_text_extents(const char *utf8,int point) {
  BodyTextExtents ink={0,0};
  if(!utf8)return ink;
  unsigned col=0;
  while(col<BODY_METRIC_POINT_COUNT&&body_metric_points[col]!=point)++col;
  if(col==BODY_METRIC_POINT_COUNT)return ink;
  const unsigned char *cursor=(const unsigned char *)utf8;
  while(*cursor){
    const size_t index=body_metric_index(body_metric_next_codepoint(&cursor));
    const int ascent=body_metric_ascent_rows[body_metric_ascent_index[index]][col];
    const int descent=body_metric_descent_rows[body_metric_descent_index[index]][col];
    if(ink.ascent<ascent)ink.ascent=ascent;
    if(ink.descent<descent)ink.descent=descent;
  }
  return ink;
}
