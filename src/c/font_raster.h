#pragma once

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <string.h>

// Preserve fractional vertices through rasterization. Four samples along
// each axis give 0..16 coverage without a framebuffer or a glyph-sized mask.
#define FONT_RASTER_BITS 8
#define FONT_RASTER_SAMPLE_BITS 2
#define FONT_RASTER_SAMPLE_SHIFT (FONT_RASTER_BITS - FONT_RASTER_SAMPLE_BITS)
#define FONT_RASTER_ONE (1 << FONT_RASTER_BITS)
#define FONT_RASTER_SAMPLES (1 << FONT_RASTER_SAMPLE_BITS)
#define FONT_RASTER_COVERAGE (FONT_RASTER_SAMPLES * FONT_RASTER_SAMPLES)
#define FONT_RASTER_COORD_LIMIT (1 << 20)

typedef struct { int32_t x, y; } FontRasterPoint;
typedef struct { uint16_t first_point, point_count; } FontRasterContour;
typedef void (*FontRasterRow)(void *context, int y, int first, int end,
                              const uint8_t *coverage);

typedef struct {
  uint8_t *coverage;
  size_t coverage_capacity;
  int32_t *intersections;
  size_t intersection_capacity;
} FontRasterScratch;

// These inputs are validated Q8 coordinates (possibly minus one subpixel
// offset). Bias into an unsigned range to round negative positions correctly
// without signed division, modulo, or implementation-defined right shifts.
#define FONT_RASTER_DIV_BIAS (2 * FONT_RASTER_COORD_LIMIT)
static int32_t font_raster_floor(int32_t value, unsigned shift) {
  return (int32_t)((uint32_t)(value + FONT_RASTER_DIV_BIAS) >> shift) -
      (FONT_RASTER_DIV_BIAS >> shift);
}

static int32_t font_raster_ceil(int32_t value, unsigned shift) {
  return font_raster_floor(value + (1 << shift) - 1, shift);
}

// Reused per face, off the draw stack. Counters and bounds belong to one
// synchronous draw; no extra per-glyph or per-row allocation.
typedef struct {
  const FontRasterPoint *points;
  const FontRasterContour *contours;
  size_t point_count, contour_count;
  int width,height;
  FontRasterScratch scratch;
  FontRasterRow draw_row;
  void *context;
  int first_x,end_x,y,end_y;
  int32_t sample_first;
  int sample_count;
  size_t lane,counts[FONT_RASTER_SAMPLES];
  bool narrow;
} FontRasterWork;

static __attribute__((noinline)) bool font_raster_bounds(FontRasterWork *w) {
  const FontRasterPoint *points=w->points;
  const FontRasterContour *contours=w->contours;
  const size_t point_count=w->point_count,contour_count=w->contour_count;
  const int width=w->width,height=w->height;
  const FontRasterScratch scratch=w->scratch;
  const FontRasterRow draw_row=w->draw_row;
  if (!points || !point_count || !contours || !contour_count || !draw_row ||
      width <= 0 || height <= 0 || !scratch.coverage || !scratch.intersections ||
      width > 4096 || height > 4096 ||
      (size_t)width > scratch.coverage_capacity ||
      point_count > scratch.intersection_capacity) return false;
  size_t edge_count = 0;
  for (size_t i = 0; i < contour_count; ++i) {
    const FontRasterContour c = contours[i];
    if (c.point_count < 3 || (size_t)c.first_point + c.point_count > point_count ||
        c.point_count > scratch.intersection_capacity - edge_count)
      return false;
    edge_count += c.point_count;
  }
  int32_t min_x = points[0].x, max_x = min_x;
  int32_t min_y = points[0].y, max_y = min_y;
  for (size_t i = 0; i < point_count; ++i) {
    // Bound subtraction/interpolation even for malformed future input. The
    // physical 200x228 face is far inside this +/-4096px fixed-point limit.
    if (points[i].x < -FONT_RASTER_COORD_LIMIT || points[i].x > FONT_RASTER_COORD_LIMIT ||
        points[i].y < -FONT_RASTER_COORD_LIMIT || points[i].y > FONT_RASTER_COORD_LIMIT)
      return false;
    if (points[i].x < min_x) min_x = points[i].x;
    if (points[i].x > max_x) max_x = points[i].x;
    if (points[i].y < min_y) min_y = points[i].y;
    if (points[i].y > max_y) max_y = points[i].y;
  }
  int first_x = font_raster_floor(min_x, FONT_RASTER_BITS);
  int end_x = font_raster_ceil(max_x, FONT_RASTER_BITS);
  int first_y = font_raster_floor(min_y, FONT_RASTER_BITS);
  int end_y = font_raster_ceil(max_y, FONT_RASTER_BITS);
  if (first_x < 0) first_x = 0;
  if (first_y < 0) first_y = 0;
  if (end_x > width) end_x = width;
  if (end_y > height) end_y = height;


  // Typical glyphs have a narrow enough Q8 span that every interpolation
  // product fits in signed 32 bits. Keep the wide path for larger inputs.
  w->narrow = max_x - min_x <= 46340 && max_y - min_y <= 46340;
  w->first_x=first_x;w->end_x=end_x;w->y=first_y;w->end_y=end_y;
  return true;
}

static inline bool font_raster_accumulate(size_t count,const int32_t *intersections,
    uint8_t *coverage,int first_x,int end_x) {
  const int sample_half=FONT_RASTER_ONE/FONT_RASTER_SAMPLES/2;
  if (count % 2) return false;
  for (size_t i = 0; i < count; i += 2) {
    int first = font_raster_ceil(intersections[i] - sample_half, FONT_RASTER_SAMPLE_SHIFT);
    int end = font_raster_ceil(intersections[i + 1] - sample_half, FONT_RASTER_SAMPLE_SHIFT);
    if (first < first_x * FONT_RASTER_SAMPLES) first = first_x * FONT_RASTER_SAMPLES;
    if (end > end_x * FONT_RASTER_SAMPLES) end = end_x * FONT_RASTER_SAMPLES;
    if (first >= end) continue;
    const int left = first / FONT_RASTER_SAMPLES;
    const int right = (end - 1) / FONT_RASTER_SAMPLES;
    if (left == right) {
      coverage[left] += end - first;
    } else {
      // The two boundary pixels may be partial; the middle pixels
      // cover every horizontal sample in this subrow.
      coverage[left] += (left + 1) * FONT_RASTER_SAMPLES - first;
      for (int col = left + 1; col < right; ++col)
        coverage[col] += FONT_RASTER_SAMPLES;
      coverage[right] += end - right * FONT_RASTER_SAMPLES;
    }
  }
  return true;
}

// Split the unsigned magnitude into base-1024 digits. The validated Q8
// coordinates bound both dy and |dx| at 2^21, and offset<dy. Thus each
// partial product, including the carried remainder, fits in uint32_t.
static inline int32_t font_raster_wide(int32_t offset,
    int32_t dx,int32_t dy) {
  const uint32_t x = dx < 0 ? (uint32_t)(-dx) : (uint32_t)dx;
  const uint32_t y = (uint32_t)dy;
  const uint32_t first = (uint32_t)offset * (x >> 10);
  const uint32_t high = first / y;
  const uint32_t second = ((first % y) << 10) + (uint32_t)offset * (x & 1023);
  const int32_t quotient = (int32_t)((high << 10) + second / y);
  // ceil(-v) == -floor(v), and only positive fractions round up.
  return dx < 0 ? -quotient : quotient + (second % y != 0);
}

// Walk the edges once for all four subrows. Partition the existing crossing
// buffer, then fill every contour together with the even-odd rule. If one
// lane runs out of space, retry the same scanner with one subrow at a time;
// the optimized attempt has only collected crossings, not painted pixels.
static __attribute__((noinline)) bool font_raster_scan(FontRasterWork *w) {
  const int step=FONT_RASTER_ONE/FONT_RASTER_SAMPLES;
  const int32_t first=w->sample_first,last=first+step*(w->sample_count-1);
  for (size_t ci=0;ci<w->contour_count;++ci) {
    const FontRasterContour c=w->contours[ci];
    FontRasterPoint a=w->points[c.first_point+c.point_count-1];
    for (size_t i=0;i<c.point_count;++i) {
      const FontRasterPoint b=w->points[c.first_point+i];
      if (!(a.y<first&&b.y<first)&&!(a.y>last&&b.y>last)&&a.y!=b.y) {
        const FontRasterPoint low=a.y<b.y?a:b;
        const FontRasterPoint high=a.y<b.y?b:a;
        int from=font_raster_ceil(low.y-first,FONT_RASTER_SAMPLE_SHIFT);
        int until=font_raster_ceil(high.y-first,FONT_RASTER_SAMPLE_SHIFT);
        if (from<0) from=0;
        if (until>w->sample_count) until=w->sample_count;
        const int32_t dx=high.x-low.x,dy=high.y-low.y;
        for (int j=from;j<until;++j) {
          size_t at=w->counts[j];
          if (at>=w->lane)return false;
          ++w->counts[j];
          const int32_t offset_y=first+j*step-low.y;
          int32_t x=low.x;
          if (w->narrow) {
            const int32_t numerator=offset_y*dx;
            x+=numerator/dy+(numerator%dy>0);
          } else {
            x+=font_raster_wide(offset_y,dx,dy);
          }
          int32_t *crossings=w->scratch.intersections+w->lane*j;
          while(at&&crossings[at-1]>x) {
            crossings[at]=crossings[at-1];
            --at;
          }
          crossings[at]=x;
        }
      }
      a=b;
    }
  }
  return true;
}

static bool font_raster_sweep(FontRasterWork *w) {
  if (!font_raster_bounds(w)) return false;
  if (w->first_x>=w->end_x) return true;
  const int step=FONT_RASTER_ONE/FONT_RASTER_SAMPLES;
  for (;w->y<w->end_y;++w->y) {
    memset(w->scratch.coverage+w->first_x,0,(size_t)(w->end_x-w->first_x));
    w->sample_first=w->y*FONT_RASTER_ONE+step/2;
    w->sample_count=FONT_RASTER_SAMPLES;
    w->lane=w->scratch.intersection_capacity/FONT_RASTER_SAMPLES;
    memset(w->counts,0,sizeof(w->counts));
    if (font_raster_scan(w)) {
      for (unsigned j=0;j<FONT_RASTER_SAMPLES;++j)
        if (!font_raster_accumulate(w->counts[j],w->scratch.intersections+w->lane*j,
             w->scratch.coverage,w->first_x,w->end_x)) return false;
    } else {
      w->sample_count=1;
      w->lane=w->scratch.intersection_capacity;
      for (unsigned j=0;j<FONT_RASTER_SAMPLES;++j,w->sample_first+=step) {
        w->counts[0]=0;
        if (!font_raster_scan(w)||
            !font_raster_accumulate(w->counts[0],w->scratch.intersections,
             w->scratch.coverage,w->first_x,w->end_x)) return false;
      }
    }
    w->draw_row(w->context,w->y,w->first_x,w->end_x,w->scratch.coverage);
  }
  return true;
}

static inline bool font_raster_rows(const FontRasterPoint *points,size_t point_count,
    const FontRasterContour *contours,size_t contour_count,int width,int height,
    FontRasterScratch scratch,FontRasterRow draw_row,void *context) {
  FontRasterWork work;
  work.points=points;work.point_count=point_count;
  work.contours=contours;work.contour_count=contour_count;
  work.width=width;work.height=height;work.scratch=scratch;
  work.draw_row=draw_row;work.context=context;
  return font_raster_sweep(&work);
}
