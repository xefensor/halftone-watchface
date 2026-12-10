"""Exercise actual native callbacks with counted SDK boundaries, without QEMU."""
from pathlib import Path
import os
import re
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


def callback(source, name):
    match = re.search(r'^static [^\n]+\b' + name + r'\([^)]*\)\s*\{', source, re.M)
    if not match:
        raise AssertionError('Missing production callback ' + name)
    begin = source.index('{', match.start())
    depth = 1
    end = begin + 1
    while depth:
        depth += (source[end] == '{') - (source[end] == '}')
        end += 1
    return source[match.start():end]


class NativeLifecycleTests(unittest.TestCase):
    def test_round_border_caches_exact_offsets_without_altering_paint(self):
        source = (ROOT / 'src/c/halftone.c').read_text()
        constants = '\n'.join(re.findall(r'^#define (?:DOT_SPACING|.*DOT_TRANSITION_STEPS) .*$', source, re.M))
        radii = source[source.index('static const int8_t s_classic_dot_depths'):
                       source.index('static int prv_first_grid_point')]
        start = source.index('#define ROUND_DOT_COUNT')
        stop = source.index('\n#endif', start)
        harness = r"""
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <math.h>
#define FACE_WIDTH 260
#define TRIG_MAX_ANGLE 65536
#define TRIG_MAX_RATIO 65536
#define GCornerNone 0
#define GColorBlack 0
typedef struct {int16_t x,y;} GPoint;
#define GPoint(x,y) ((GPoint){(x),(y)})
typedef struct { struct {int w,h;} size; } GRect;
typedef struct {int count; GPoint points[320]; int8_t radii[320];} GContext;
typedef GRect Layer;
static unsigned trig;
static bool s_depth_effect_enabled;
static int s_background_color;
static GRect layer_get_bounds(Layer *l){return *l;}
static void graphics_context_set_fill_color(GContext *ctx,int c){(void)ctx;(void)c;}
static void graphics_context_set_antialiased(GContext *ctx,bool aa){(void)ctx;(void)aa;}
static void graphics_fill_rect(GContext *ctx,GRect r,int radius,int corners){
  (void)ctx;(void)r;(void)radius;(void)corners;
}
static void graphics_fill_circle(GContext *ctx,GPoint p,int r){
  assert(ctx->count<320);
  ctx->points[ctx->count]=p;ctx->radii[ctx->count++]=r;
}
static int32_t sin_lookup(int32_t angle){
  ++trig;return (int32_t)round(sin(angle*6.283185307179586/TRIG_MAX_ANGLE)*TRIG_MAX_RATIO);
}
static int32_t cos_lookup(int32_t angle){
  ++trig;return (int32_t)round(cos(angle*6.283185307179586/TRIG_MAX_ANGLE)*TRIG_MAX_RATIO);
}
"""
        harness += constants + '\n' + radii + source[start:stop] + r"""
static void compare(int w,int h,bool depth,unsigned expected){
  Layer bounds={{w,h}};
  GContext painted={0};
  s_depth_effect_enabled=depth;
  trig=0;
  prv_draw_round_border(&bounds,&painted);
  assert(trig==expected);
  const int8_t classic[]={4,2,1};
  const int8_t deep[]={4,3,2,1};
  unsigned at=0;
  for(int ring=0;ring<3+depth;++ring) {
    const int radius=w/2-1-ring*7;
    const int count=((radius*628+500)/1000+2)/4*4;
    for(int i=0;i<count;++i) {
      const int angle=65536*i/count+(ring%2?65536/(2*count):0);
      assert(painted.points[at].x==w/2+radius*sin_lookup(angle)/65536);
      assert(painted.points[at].y==h/2-radius*cos_lookup(angle)/65536);
      assert(painted.radii[at]==(depth?deep:classic)[ring]);
      ++at;
    }
  }
  assert(painted.count==(int)at);
}
int main(void){
  assert(sizeof(s_round_dot_offsets)+sizeof(s_round_dot_ready)==1284);
  compare(260,260,false,456);
  for(unsigned i=0;i<32;++i)compare(260,260-i,false,0);
  compare(260,260,true,136);
  for(unsigned i=0;i<32;++i)compare(260,260-i,true,0);
  compare(200,201,false,352);
  compare(260,260,false,0);
}
"""
        with tempfile.TemporaryDirectory() as work:
            source_path = Path(work) / 'round_border.c'
            binary = Path(work) / 'round_border'
            source_path.write_text(harness)
            subprocess.run([os.environ.get('CC', 'cc'), '-std=c99', '-Wall', '-Wextra',
                            '-Werror', str(source_path), '-lm', '-o', str(binary)], check=True)
            subprocess.run([str(binary)], check=True)

    def test_body_fonts_load_on_first_use_and_release_only_owned_handles(self):
        source = (ROOT / 'src/c/halftone.c').read_text()
        names = ['prv_body_index', 'prv_point', 'prv_body', 'prv_release_body_fonts',
                 'prv_window_load', 'prv_window_unload']
        functions = '\n'.join(callback(source, name) for name in names)
        resources = re.search(
            r'static const uint8_t s_body_resources\[BODY_FONT_COUNT\] = \{[^}]+\};',
            source).group()
        points = re.search(r'static const uint8_t s_body_points\[\] = \{[^}]+\};',
                           source).group()
        harness = r'''
#include <assert.h>
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <string.h>
#define BODY_FONT_COUNT 8
#define FACE_WIDTH 200
#define FONT_KEY_GOTHIC_24_BOLD "24-bold"
#define FONT_KEY_GOTHIC_14_BOLD "14-bold"
typedef int *GFont;
static GFont s_body_fonts[BODY_FONT_COUNT];
static bool s_body_loaded[BODY_FONT_COUNT];
enum {
  RESOURCE_ID_FONT_BODY_14, RESOURCE_ID_FONT_BODY_16, RESOURCE_ID_FONT_BODY_20,
  RESOURCE_ID_FONT_BODY_22, RESOURCE_ID_FONT_BODY_24, RESOURCE_ID_FONT_BODY_26,
  RESOURCE_ID_FONT_BODY_28, RESOURCE_ID_FONT_BODY_32
};
static int font_handles[BODY_FONT_COUNT], fallback14, fallback24, sdk_fallback;
static unsigned loads[BODY_FONT_COUNT], frees[BODY_FONT_COUNT], open_handles;
static unsigned fallback_loads, sdk_fallback_releases;
static unsigned resource_get_handle(unsigned resource){return resource;}
static GFont fonts_load_custom_font(unsigned resource){
  assert(resource<BODY_FONT_COUNT);
  ++loads[resource];
  if(resource==RESOURCE_ID_FONT_BODY_32)return NULL;
  if(resource==RESOURCE_ID_FONT_BODY_28)return &sdk_fallback;
  ++open_handles;
  return &font_handles[resource];
}
static GFont fonts_get_system_font(const char *key){
  ++fallback_loads;
  return !strcmp(key,FONT_KEY_GOTHIC_24_BOLD)?&fallback24:&fallback14;
}
static void fonts_unload_custom_font(GFont font){
  assert(font&&font!=&fallback14&&font!=&fallback24);
  if(font==&sdk_fallback){++sdk_fallback_releases;return;}
  assert(font>=font_handles&&font<font_handles+BODY_FONT_COUNT);
  ++frees[font-font_handles];--open_handles;
}
typedef int Window,Layer,GRect;
typedef struct {void (*will_change)(void),(*change)(void),(*did_change)(void);} UnobstructedAreaHandlers;
static Layer layer;
static Layer *s_window_layer,*s_context_layer,*s_background_layer;
static int s_background_color;
static bool s_context_geometry_valid;
#define GRect(...) (0)
static void prv_sync_gesture(void){}
static void prv_update_clock(void){}
static void prv_unobstructed_area_will_change(void){}
static void prv_unobstructed_area_change(void){}
static void prv_unobstructed_area_did_change(void){}
static void prv_draw_background(void){}
static void prv_draw_context(void){}
static void prv_cancel_motion(void){}
static void prv_private_clear(void){}
static void window_set_background_color(Window *w,int c){(void)w;(void)c;}
static Layer *window_get_root_layer(Window *w){(void)w;return &layer;}
static GRect layer_get_bounds(Layer *l){(void)l;return 0;}
static Layer *layer_create(GRect b){(void)b;return &layer;}
static void layer_set_update_proc(Layer *l,void (*cb)(void)){(void)l;(void)cb;}
static void layer_add_child(Layer *p,Layer *c){(void)p;(void)c;}
static void layer_set_clips(Layer *l,bool c){(void)l;(void)c;}
static void layer_destroy(Layer *l){(void)l;}
static void unobstructed_area_service_subscribe(UnobstructedAreaHandlers h,void *c){(void)h;(void)c;}
static void unobstructed_area_service_unsubscribe(void){}
'''
        harness += points + '\n' + resources + '\n' + functions
        harness += r'''
int main(void){
  (void)prv_sync_gesture;(void)s_context_geometry_valid;
  Window window=0;
  prv_window_load(&window); // The stub clock exposes setup before first render.
  assert(!open_handles&&!fallback_loads);
  for(unsigned i=0;i<BODY_FONT_COUNT;++i)assert(!loads[i]&&!s_body_fonts[i]);
  assert(prv_point(-1)==14&&prv_point(15)==14&&prv_point(100)==32);
  for(unsigned i=0;i<100;++i){
    assert(prv_body(20)==&font_handles[2]);
    assert(prv_body(19)==&font_handles[1]);
  }
  assert(open_handles==2&&loads[1]==1&&loads[2]==1);
  // Preserve the SDK's own fallback and our explicit NULL/error fallback.
  assert(prv_body(31)==&sdk_fallback&&prv_body(28)==&sdk_fallback&&loads[6]==1);
  assert(prv_body(32)==&fallback24&&prv_body(100)==&fallback24&&loads[7]==1);
  assert(fallback_loads==1&&open_handles==2);
  prv_window_unload(&window);
  assert(!open_handles&&frees[1]==1&&frees[2]==1&&sdk_fallback_releases==1);
  for(unsigned i=0;i<BODY_FONT_COUNT;++i)assert(!s_body_fonts[i]&&!s_body_loaded[i]);
  prv_window_load(&window);
  assert(!open_handles&&loads[1]==1);
  assert(prv_body(16)==&font_handles[1]&&loads[1]==2);
  prv_window_unload(&window);
  assert(!open_handles&&frees[1]==2&&sdk_fallback_releases==1);
}
'''
        with tempfile.TemporaryDirectory() as work:
            source_path = Path(work) / 'body_fonts.c'
            binary = Path(work) / 'body_fonts'
            source_path.write_text(harness)
            subprocess.run([os.environ.get('CC', 'cc'), '-std=c99', '-Wall', '-Wextra',
                            '-Werror', str(source_path), '-o', str(binary)], check=True)
            subprocess.run([str(binary)], check=True)

    def test_rectangular_border_preserves_ordered_dots(self):
        source = (ROOT / 'src/c/halftone.c').read_text()
        constants = '\n'.join(re.findall(r'^#define DOT_.*$', source, re.M))
        start = source.index('static int prv_first_grid_point(')
        stop = source.index('static HourlyRain s_hourly_rain;', start)
        harness = r"""
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <math.h>
#define TRIG_MAX_ANGLE 65536
#define TRIG_MAX_RATIO 65536
typedef struct {int16_t x,y;} GPoint;
#define GPoint(x,y) ((GPoint){(x),(y)})
typedef struct { struct {int w,h;} size; } GRect;
typedef struct {int unused;} GContext;
static uint64_t hash=UINT64_C(14695981039346656037);
static unsigned trig_calls,draws;
static int32_t sin_lookup(int32_t angle){
  ++trig_calls;return (int32_t)round(sin(angle*6.283185307179586/TRIG_MAX_ANGLE)*TRIG_MAX_RATIO);
}
static int32_t cos_lookup(int32_t angle){
  ++trig_calls;return (int32_t)round(cos(angle*6.283185307179586/TRIG_MAX_ANGLE)*TRIG_MAX_RATIO);
}
static void graphics_fill_circle(GContext *ctx,GPoint p,int r){
  (void)ctx;
  const int values[]={p.x,p.y,r};
  for(unsigned i=0;i<3;++i){hash^=(uint16_t)values[i];hash*=UINT64_C(1099511628211);}
  ++draws;
}
"""
        harness += constants + '\n' + source[start:stop] + r"""
int main(void){
  const int radii[2][4]={{4,2,1,0},{4,3,2,1}};
  for(int mode=0;mode<2;++mode)for(int w=200;w<=201;++w)
    for(int h=0;h<=228;++h)for(int i=0;i<3+mode;++i)
      prv_draw_rounded_dot_ring(NULL,(GRect){{w,h}},i*7,radii[mode][i],i);
  printf("%llu %u %u\n",(unsigned long long)hash,trig_calls,draws);
}
"""
        with tempfile.TemporaryDirectory() as work:
            source_path = Path(work) / 'border.c'
            binary = Path(work) / 'border'
            source_path.write_text(harness)
            subprocess.run([os.environ.get('CC', 'cc'), '-std=c99', '-Wall', '-Wextra',
                            '-Werror', str(source_path), '-lm', '-o', str(binary)], check=True)
            result = subprocess.check_output([str(binary)], text=True).split()
        # Pins the old production draw order/coordinates through both depth
        # modes and every clipped height, including degenerate Peek bounds.
        self.assertEqual(result, ['339281672550010789', '18996', '171960'])

    def test_native_reads_leave_live_activity_sources_and_expiry_timer_alone(self):
        source = (ROOT / 'src/c/halftone.c').read_text()
        names = ['prv_schedule_context_expiry', 'prv_request_complications',
                 'prv_startup_request', 'prv_tick_handler']
        bodies = [callback(source, name) for name in names]
        harness = r'''
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stddef.h>
#include <stdio.h>
#include <string.h>
#include <time.h>
typedef int AppTimer,DictionaryIterator,AppMessageResult,TimeUnits;
enum {APP_MSG_OK, APP_MSG_BUSY, APP_LOG_LEVEL_WARNING};
enum {MESSAGE_KEY_REQUEST_COMPLICATIONS=1,MESSAGE_KEY_CLOCK_FORMAT=2,
      MESSAGE_KEY_REQUEST_CONTEXT=4,MESSAGE_KEY_REQUEST_ACTIVITIES=8};
#define APP_LOG(...) ((void)0)
static bool s_phone_connected=true,s_transport_ready=true,s_format_reply_pending,s_outbox_format_only;
static bool allocation_fails,due=true,outbox_busy,send_fails;
static unsigned writes,sends,registrations,cancellations,interval,failures,accepted,clears;
static unsigned ctx_marker,act_marker;
static uint32_t s_context_timer_deadline,context_end,activity_end;
static time_t simulated_time=1000;
static uint16_t simulated_ms=200;
static AppTimer timer,*s_context_timer,*s_startup_timer;
static int s_core,s_context;
typedef struct {uint32_t token;bool rebaseline,awaiting_baseline;} Session;
static Session s_session={42,false,false};
typedef struct {uint32_t last_sequence;} Activities;
static Activities s_activities={7};
typedef struct {struct {struct {bool valid;uint32_t valid_until;} cache;} activity_plan;} Native;
static Native native,*s_native=&native;
static time_t fake_time(time_t *out){if(out)*out=simulated_time;return simulated_time;}
#define time fake_time
static uint16_t time_ms(time_t *out,uint16_t *ms){*out=simulated_time;*ms=simulated_ms;return simulated_ms;}
static uint32_t halftone_context_request_marker(Session *s){
  return s->rebaseline||s->awaiting_baseline?s->token:1;
}
static void halftone_context_request_failed(Session *s){(void)s;++failures;}
static uint32_t halftone_context_prune(int *s,time_t at){(void)s;++clears;return context_end>at?context_end:0;}
static uint32_t pav_state_prune(Activities *s,uint32_t at){(void)s;return activity_end>at?activity_end:0;}
static void prv_context_expired(void *ctx){(void)ctx;}
static AppTimer *app_timer_register(uint32_t delay,void(*callback)(void *),void *ctx){
  assert(callback==prv_context_expired&&!ctx);++registrations;interval=delay;return allocation_fails?NULL:&timer;
}
static void app_timer_cancel(AppTimer *value){assert(value==&timer);++cancellations;}
static AppMessageResult app_message_outbox_begin(DictionaryIterator **it){
  static DictionaryIterator value;*it=&value;writes=0;ctx_marker=act_marker=0;return outbox_busy?APP_MSG_BUSY:APP_MSG_OK;
}
static void dict_write_uint8(DictionaryIterator *it,int key,uint8_t value){
  assert(it);assert(value==(key==MESSAGE_KEY_CLOCK_FORMAT?24:1));writes|=key;
}
static void dict_write_uint32(DictionaryIterator *it,int key,uint32_t value){
  assert(it);writes|=key;if(key==MESSAGE_KEY_REQUEST_CONTEXT)ctx_marker=value;else act_marker=value;
}
static bool clock_is_24h_style(void){return true;}
static AppMessageResult app_message_outbox_send(void){++sends;return send_fails?APP_MSG_BUSY:APP_MSG_OK;}
static void wfc_readings_request_accepted(int *s,time_t at){(void)s;assert(at==simulated_time);++accepted;}
static bool wfc_readings_tick(int *s,time_t at){(void)s;assert(at==simulated_time);return due;}
static void prv_update_clock(void){}
static void prv_apply_colors(void){}
'''
        harness += '\n'.join(bodies)
        harness += r'''
int main(void){
  enum {READINGS=3, CONTEXT=4, ACTIVITIES=8, ALL=15};
  /* Same settled session: all four reading requests are independent. */
  for(unsigned i=0;i<4;i++){prv_tick_handler(NULL,0);assert(writes==READINGS);}
  assert(sends==4&&accepted==4&&!ctx_marker&&!act_marker);
  /* A missing baseline still gets the original recovery marker. */
  s_session.awaiting_baseline=true;prv_tick_handler(NULL,0);
  assert(writes==(READINGS|CONTEXT)&&ctx_marker==42&&!act_marker);
  s_session.awaiting_baseline=false;s_activities.last_sequence=0;prv_tick_handler(NULL,0);
  assert(writes==(READINGS|ACTIVITIES)&&act_marker==42&&!ctx_marker);
  s_session.token=43;s_session.rebaseline=s_session.awaiting_baseline=true;
  s_startup_timer=&timer;prv_startup_request(NULL);
  assert(!s_startup_timer&&writes==ALL&&ctx_marker==43&&act_marker==43);
  const unsigned before=sends;due=false;prv_tick_handler(NULL,0);assert(sends==before);
  due=true;s_phone_connected=false;prv_tick_handler(NULL,0);assert(sends==before);
  s_phone_connected=true;outbox_busy=true;prv_tick_handler(NULL,0);assert(sends==before);
  outbox_busy=false;send_fails=true;prv_tick_handler(NULL,0);
  assert(sends==before+1&&accepted==before&&failures==1&&s_session.rebaseline);

  const unsigned prunes_before=clears;
  context_end=1100;activity_end=1050;prv_schedule_context_expiry(false);
  assert(s_context_timer&&s_context_timer_deadline==1050&&interval==49800&&registrations==1);
  for(unsigned i=0;i<20;i++){++simulated_time;prv_schedule_context_expiry(false);}
  assert(registrations==1&&!cancellations&&clears==prunes_before+21);
  /* A new nearer lease supersedes the old one; a cancelled lease does too. */
  activity_end=1030;prv_schedule_context_expiry(false);
  assert(registrations==2&&cancellations==1&&interval==9800);
  activity_end=0;prv_schedule_context_expiry(false);
  assert(registrations==3&&cancellations==2&&s_context_timer_deadline==1100);
  /* Minute/focus reconcile wall-clock jumps even if expiry hasn't changed. */
  simulated_time=1099;simulated_ms=999;prv_schedule_context_expiry(true);
  assert(registrations==4&&cancellations==3&&interval==1);
  native.activity_plan.cache.valid=true;native.activity_plan.cache.valid_until=1100;
  simulated_time=1100;prv_schedule_context_expiry(false);
  assert(!native.activity_plan.cache.valid&&!s_context_timer&&!s_context_timer_deadline&&cancellations==4);
  /* A failed timer registration is retried rather than mistaken for a live timer. */
  context_end=16000;allocation_fails=true;prv_schedule_context_expiry(false);
  assert(!s_context_timer&&!s_context_timer_deadline&&registrations==5);
  allocation_fails=false;prv_schedule_context_expiry(false);
  assert(s_context_timer&&s_context_timer_deadline==16000&&interval==3599001&&registrations==6);
  puts("settled refreshes carry readings only; recovery and expiry deadlines still work");
}
'''
        with tempfile.TemporaryDirectory() as work:
            source_path = Path(work) / 'followup.c'
            binary = Path(work) / 'followup'
            source_path.write_text(harness)
            subprocess.run([os.environ.get('CC', 'cc'), '-std=c99', '-Wall', '-Wextra',
                            '-Wno-unused-parameter', '-Werror', str(source_path), '-o', str(binary)],
                           check=True)
            subprocess.run([str(binary)], check=True)

    def test_actual_callbacks_cancel_covered_work_and_reconcile_without_replaying_motion(self):
        source = (ROOT / 'src/c/halftone.c').read_text()
        names = ['prv_dirty', 'prv_cancel_motion', 'prv_motion_frame', 'prv_dissolve_radius', 'prv_schedule_motion',
                 'prv_apply_unobstructed_layout', 'prv_sync_layers',
                 'prv_activity_clock_tick', 'prv_context_expired',
                 'prv_focus_will_change', 'prv_focus_did_change',
                 'prv_draw_context', 'prv_update_clock']
        bodies = [callback(source, name) for name in names]
        declarations = '\n'.join(body[:body.index('{')].strip() + ';' for body in bodies)
        harness = r'''
#include <assert.h>
#include <stdio.h>
#include <time.h>
#include <pebble-xoce-ui/motion-clock.h>
#include "watch_layout.h"
#include "activity_plan_cache.h"
#define PAV_PROVIDER_BYTES 37
#define PAV_ID_BYTES 65
#define PAV_PRESENTATION_MEDIA 2
#define MOTION_FRAME_MS 33
#define LAYOUT_DURATION_MS 250
#define INCOMING_DURATION_MS 180
#define ACTIVITY_EXPANDED_TOP 116
#define FULL_LAYOUT_HEIGHT 228
typedef struct { int value; } Layer, AppTimer, GContext;
typedef struct { struct { int y; } origin; struct { int h; } size; } GRect;
#define GRect(x,y,w,h) ((GRect){{y},{h}})
typedef struct { char provider[37],id[65];int presentation;uint8_t visual_token[8]; } PavCard;
typedef struct { ActivityPlanCache cache;struct { int top;struct { int count; } main; } layout; } Plan;
typedef struct { Plan activity_plan;char activity_identity[PAV_PROVIDER_BYTES+PAV_ID_BYTES+2];uint8_t activity_visual[8]; } Native;
static Native storage,*s_native=&storage;
static Layer background,context,window;
static Layer *s_background_layer=&background,*s_context_layer=&context,*s_window_layer=&window;
static int16_t s_context_top, s_context_height;
static bool s_context_geometry_valid;
static AppTimer timers[64],*s_motion_timer,*s_activity_timer,*s_presentation_timer,*s_context_timer;
static bool s_app_focused=true,s_animations_enabled=true,s_panel_transitions=true,s_peek_transition,s_layout_active,s_slide_active,s_pose_ready;
static WatchPose s_pose,s_pose_from,s_pose_target;
static int unobstructed=228,frame_y,frame_height;
static float s_slide_amount=1;
static int s_background_color;
static void graphics_context_set_fill_color(GContext *c,int color){(void)c;(void)color;}
#define GPoint(x,y) (x)
static void graphics_fill_circle(GContext *c,int p,int r){(void)c;(void)p;(void)r;}
static XoceUiMotionClock s_layout_clock,s_slide_clock;
static uint32_t millis,last_interval;
static int prv_round(float value){return (int)(value+0.5f);}
static PavCard card,*selected=&card;
enum { DISPLAY_MONTH_DAY=1 };
static uint8_t s_date_format;
static bool s_phone_connected=true,s_use_12_hour;
static uint8_t s_clock_format=24;
static char s_time_buffer[6],s_weekday_buffer[13],s_numeric_date_buffer[8],s_compact_date_buffer[24];
static const char english[]="en",czech[]="cs";
static const char *locale=english;
static time_t now=1700000000;
static unsigned dirty_background,dirty_context,registrations,cancellations,geometry,scheduled,prunes,draws,reports,stable_reports;
static bool fail_timer;
static time_t fake_time(time_t *out){if(out)*out=now;return now;}
#define time fake_time
static uint32_t prv_millis(void){return millis;}
static const PavCard *prv_primary_activity(void){return selected;}
static int activity_top=86;
static int prv_activity_top(void){return activity_top;}
static WatchPose prv_full_pose(void){return selected?watch_pose_context(false):watch_pose_idle();}
static unsigned pose_fittings;
static int prv_pose_height(void){return unobstructed;}
static WatchPose prv_pose_at_height(int height){return watch_pose_at_height(s_pose,height);}
static WatchPose prv_fit_pose(WatchPose pose,int height){(void)height;++pose_fittings;return pose;}
static WatchPose prv_unfitted_pose(void){return prv_pose_at_height(prv_pose_height());}
static GRect layer_get_unobstructed_bounds(Layer *layer){(void)layer;return GRect(0,0,200,unobstructed);}
static void layer_mark_dirty(Layer *layer){if(layer==&background)++dirty_background;else if(layer==&context)++dirty_context;}
static void layer_set_frame(Layer *layer,GRect rect){(void)layer;frame_y=rect.origin.y;frame_height=rect.size.h;++geometry;}
static void layer_set_bounds(Layer *layer,GRect rect){(void)layer;(void)rect;++geometry;}
static void layer_set_hidden(Layer *layer,bool hidden){(void)layer;(void)hidden;++geometry;}
static AppTimer *app_timer_register(uint32_t ms,void(*fn)(void *),void *ctx){last_interval=ms;(void)fn;(void)ctx;++registrations;return fail_timer?NULL:&timers[registrations%64];}
static void app_timer_cancel(AppTimer *timer){assert(timer);++cancellations;}
static void prv_activity_clock_schedule(void){++scheduled;}
static void prv_schedule_context_expiry(bool rebase){(void)rebase;++prunes;}
static void prv_apply_colors(void){}
static int s_activities;
static void pav_state_prune(int *state,uint32_t at){(void)state;(void)at;++prunes;}
static const char *i18n_get_system_locale(void){return locale;}
static const char *reading_language(const char *language){return language;}
static bool clock_is_24h_style(void){return true;}
static const char *prv_get_localized_day(const char *language,unsigned day){(void)language;(void)day;return "MON";}
static void prv_draw_activity(GContext *ctx,const PavCard *item,int y){(void)ctx;(void)item;(void)y;++draws;}
static void prv_note_presentation(const PavCard *item,bool stable){(void)item;++reports;if(stable)++stable_reports;}
'''
        harness += declarations + '\n' + '\n'.join(bodies)
        harness += r'''
static void reset_counts(void){dirty_background=dirty_context=registrations=cancellations=geometry=scheduled=prunes=draws=reports=stable_reports=0;}
int main(void){
  strcpy(card.provider,"provider");strcpy(card.id,"first");card.presentation=PAV_PRESENTATION_MEDIA;
  s_pose_ready=true;s_pose=s_pose_target=watch_pose_context(false);
  s_layout_active=s_slide_active=true;
  s_motion_timer=&timers[0];s_activity_timer=&timers[1];s_presentation_timer=&timers[2];
  prv_focus_will_change(false);
  assert(!s_app_focused&&!s_layout_active&&!s_slide_active);
  assert(!s_motion_timer&&!s_activity_timer&&!s_presentation_timer&&cancellations==3);
  reset_counts();prv_motion_frame(NULL);prv_activity_clock_tick(NULL);
  assert(!registrations&&!dirty_context&&!dirty_background&&!prunes);
  for(unsigned i=0;i<20;++i){++card.visual_token[0];prv_apply_unobstructed_layout();prv_dirty(&background);}
  assert(!registrations&&!dirty_context&&!dirty_background&&!geometry);
  assert(!s_layout_active&&!s_slide_active);
  prv_context_expired(NULL);assert(prunes==1&&!registrations&&!dirty_context&&!dirty_background);
  s_native->activity_plan.layout.main.count=1;prv_draw_context(&context,NULL);
  assert(draws==1&&!reports&&!s_native->activity_plan.cache.drawn);
  now+=61;prv_focus_did_change(true);
  assert(s_app_focused&&!s_layout_active&&!s_slide_active);
  assert(dirty_context&&dirty_background&&geometry&&prunes==2);
  assert(s_time_buffer[0]&&s_numeric_date_buffer[0]);
  const unsigned before_fit=pose_fittings;
  prv_draw_context(&context,NULL);assert(reports==1&&s_native->activity_plan.cache.drawn);
  assert(pose_fittings==before_fit); /* Presentation/draw routing do not fit readings. */
  prv_sync_layers();assert(pose_fittings==before_fit); /* Stable full-height clip. */
  reset_counts();
  for(unsigned i=0;i<10;++i)prv_sync_layers();
  assert(!geometry&&dirty_context==10&&dirty_background==10);
  s_native->activity_plan.layout.top=activity_top;
  s_native->activity_plan.cache=(ActivityPlanCache){selected,locale,(uint32_t)now,(uint32_t)now+300,true,true,false,true};
  reset_counts();now+=60;prv_update_clock();assert(dirty_background==1&&!dirty_context&&!geometry);
  activity_top=106;reset_counts();prv_update_clock();assert(dirty_context==1&&!s_slide_active&&!registrations);
  s_native->activity_plan.layout.top=activity_top;reset_counts();prv_update_clock();assert(dirty_background==1&&!dirty_context);
  activity_top=86;s_native->activity_plan.layout.top=86;reset_counts();
  locale=czech;prv_update_clock();assert(dirty_context==1);
  s_native->activity_plan.cache.language=locale;s_native->activity_plan.cache.valid_until=(uint32_t)now;
  prv_update_clock();assert(dirty_context==2);
  s_native->activity_plan.cache.valid_until=(uint32_t)now+300;s_native->activity_plan.cache.ticking=true;
  prv_update_clock();assert(dirty_context==3);
  /* Passive updates stay still; genuine media/item identity animates. */
  reset_counts();prv_apply_unobstructed_layout();assert(!s_slide_active);
  ++card.visual_token[0];millis=100;prv_apply_unobstructed_layout();
  assert(s_slide_active&&s_slide_amount==0&&last_interval==33);
  const uint32_t incoming=s_slide_clock.sampled;
  prv_draw_context(&context,NULL);assert(!s_native->activity_plan.cache.drawn);
  millis=incoming+115;prv_motion_frame(NULL);assert(s_slide_amount>0&&s_slide_amount<1);
  prv_apply_unobstructed_layout();assert(s_slide_clock.sampled==incoming+115&&s_slide_clock.elapsed==115);
  reset_counts();millis=incoming+231;prv_motion_frame(NULL);
  assert(!s_slide_active&&s_slide_amount==1);
  assert(dirty_context==1&&!dirty_background&&!geometry&&scheduled==1);
  prv_draw_context(&context,NULL);assert(stable_reports==1);
  strcpy(card.id,"replacement");prv_apply_unobstructed_layout();assert(s_slide_active);
  reset_counts();
  const uint32_t replacement=s_slide_clock.sampled;
  for(unsigned ms=33;ms<=198;ms+=33){millis=replacement+ms;prv_motion_frame(NULL);}
  assert(dirty_context==3&&!dirty_background&&!geometry);
  assert(registrations==5&&!s_slide_active&&scheduled==1);
  printf("Halftone stable-layout dissolve: %u redraw requests across 6 motion callbacks\n",dirty_context);
  // If item motion outlives layout motion, the upper layer must still
  // paint the exact layout endpoint, not leave the previous moving frame.
  millis+=260;s_layout_clock=(XoceUiMotionClock){millis-250,0};s_slide_clock=(XoceUiMotionClock){millis-50,0};
  s_layout_active=s_slide_active=true;reset_counts();prv_motion_frame(NULL);
  assert(!s_layout_active&&s_slide_active&&dirty_background==1&&dirty_context==1);
  prv_cancel_motion();
  /* Idle/activity transitions interpolate the complete pose over250ms. */
  selected=NULL;prv_apply_unobstructed_layout();millis=s_layout_clock.sampled+250;prv_motion_frame(NULL);
  assert(s_pose.context==0);selected=&card;millis+=10;reset_counts();prv_apply_unobstructed_layout();
  assert(s_layout_active&&s_pose.context==0&&s_pose_target.context==1&&last_interval==33);
  const uint32_t started=s_layout_clock.sampled;
  s_native->activity_plan.layout.main.count=1;prv_draw_context(&context,NULL);assert(!stable_reports);
  millis=started+125;prv_motion_frame(NULL);assert(s_pose.context==0.5f&&s_pose.clock_y>42&&s_pose.clock_y<110);
  prv_apply_unobstructed_layout();assert(s_layout_clock.sampled==started+125&&s_layout_clock.elapsed==125);
  millis=started+250;prv_motion_frame(NULL);assert(!s_layout_active&&s_pose.context==1&&frame_y==116&&frame_height==92);
  prv_draw_context(&context,NULL);assert(stable_reports==1&&s_native->activity_plan.cache.drawn);
  const unsigned settled=registrations,paints=dirty_context;prv_motion_frame(NULL);
  assert(registrations==settled&&dirty_context==paints);
  /* Backward/forward RTC corrections must not jump to the last frame. */
  XoceUiMotionClock rtc={10000,0};
  assert(xoce_ui_motion_advance(&rtc,10033,MOTION_FRAME_MS,LAYOUT_DURATION_MS)==33);
  assert(xoce_ui_motion_advance(&rtc,101,MOTION_FRAME_MS,LAYOUT_DURATION_MS)==66);
  assert(xoce_ui_motion_advance(&rtc,6101,MOTION_FRAME_MS,LAYOUT_DURATION_MS)==99);
  assert(xoce_ui_motion_advance(&rtc,6134,MOTION_FRAME_MS,LAYOUT_DURATION_MS)==132);
  rtc=(XoceUiMotionClock){UINT32_MAX-10,0};
  assert(xoce_ui_motion_advance(&rtc,24,MOTION_FRAME_MS,LAYOUT_DURATION_MS)==35);
  /* Both formats immediately update the actual native clock/date strings. */
  s_date_format=DISPLAY_MONTH_DAY;prv_update_clock();
  assert(strchr(s_numeric_date_buffer,'/')&&!strchr(s_numeric_date_buffer,'.'));
  s_date_format=0;prv_update_clock();
  assert(strchr(s_numeric_date_buffer,'.')&&!strchr(s_numeric_date_buffer,'/'));
  /* Native Peek follows actual height, without an independent timer/replay. */
  unobstructed=220;prv_apply_unobstructed_layout();
  assert(!s_layout_active&&!s_slide_active&&!s_motion_timer);
  const WatchPose peek_part=prv_unfitted_pose();assert(peek_part.peek>0&&peek_part.peek<1);
  prv_draw_context(&context,NULL);assert(!s_native->activity_plan.cache.drawn);
  unobstructed=171;assert(prv_unfitted_pose().peek==1);
  unobstructed=228;prv_apply_unobstructed_layout();assert(!s_slide_active&&!s_layout_active);
  /* Expired content disappears immediately even while header returns idle. */
  selected=NULL;prv_context_expired(NULL);assert(!s_slide_active&&s_pose_target.context==0);
  const unsigned previous_draws=draws;prv_draw_context(&context,NULL);
  assert(draws==previous_draws&&!s_native->activity_plan.layout.main.count);
  prv_cancel_motion();fail_timer=true;selected=&card;prv_apply_unobstructed_layout();
  assert(!s_layout_active&&!s_slide_active&&!s_motion_timer);
  assert(!memcmp(&s_pose,&s_pose_target,sizeof(s_pose)));
  puts("covered callbacks: zero decorative registrations/dirty requests; fresh return and static-minute/expiry/locale gates passed");
  return 0;
}
'''
        with tempfile.TemporaryDirectory(prefix='halftone-native-lifecycle-') as tmp:
            path = Path(tmp) / 'callbacks.c'
            path.write_text(harness)
            output = Path(tmp) / 'callbacks'
            subprocess.run([os.environ.get('CC', 'cc'), '-std=c99', '-Wall', '-Wextra', '-Werror',
                            '-I' + str(ROOT / 'src/c'), '-I' + str(ROOT / 'node_modules'),
                            str(path), '-o', str(output)], check=True)
            subprocess.run([str(output)], check=True)


    def test_public_reading_replay_and_visible_battery_threshold(self):
        source = (ROOT / 'src/c/halftone.c').read_text()
        bodies = '\n'.join(callback(source, name) for name in (
            'prv_storage_write', 'prv_plain_reading_replay', 'prv_watch_battery_warning', 'prv_battery_changed'))
        harness = r'''
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <string.h>
#include <time.h>
typedef struct {time_t good_through;} Slot;
typedef struct {uint8_t charge_percent;bool is_charging;} BatteryChargeState;
static struct {struct {Slot slots[2];} complications;bool was_fresh[2];
  uint8_t complication_packet[5];size_t complication_packet_length;} s_core;
static bool s_plain_live_readings,s_show_status=true,s_reading_cache_write_failed;
static int storage_result;
static int persist_write_data(uint32_t key,const void *bytes,size_t length){(void)key;(void)bytes;(void)length;return storage_result;}
static int marker;static int *s_background_layer=&marker;
static BatteryChargeState s_battery={100,false};
static unsigned paints;
static void prv_dirty(int *layer){assert(layer==s_background_layer);++paints;}
static bool complication_is_fresh(const Slot *slot,time_t now){return now<slot->good_through;}
''' + bodies + r'''
int main(void){
  uint8_t packet[]={4,0,5,0,7};
  storage_result=4;assert(prv_storage_write(NULL,84,packet,sizeof(packet))==4&&s_reading_cache_write_failed);
  s_reading_cache_write_failed=false;storage_result=5;
  assert(prv_storage_write(NULL,84,packet,sizeof(packet))==5&&!s_reading_cache_write_failed);
  s_core.complication_packet_length=sizeof(packet);
  memcpy(s_core.complication_packet,packet,sizeof(packet));
  s_core.complications.slots[0].good_through=100;s_core.was_fresh[0]=true;
  assert(!prv_plain_reading_replay(packet,sizeof(packet),99)); /* restored cache */
  s_plain_live_readings=true;
  assert(prv_plain_reading_replay(packet,sizeof(packet),99));
  assert(!prv_plain_reading_replay(packet,sizeof(packet),100)); /* expiry */
  assert(!prv_plain_reading_replay(NULL,sizeof(packet),99));
  assert(!prv_plain_reading_replay(packet,sizeof(packet)-1,99));
  packet[4]^=1;assert(!prv_plain_reading_replay(packet,sizeof(packet),99));
  prv_battery_changed((BatteryChargeState){80,false});
  prv_battery_changed((BatteryChargeState){20,false});assert(!paints);
  prv_battery_changed((BatteryChargeState){10,false});assert(paints==1);
  prv_battery_changed((BatteryChargeState){9,false});assert(paints==1);
  prv_battery_changed((BatteryChargeState){9,true});assert(paints==2);
  s_show_status=false;prv_battery_changed((BatteryChargeState){9,false});
  assert(paints==2&&prv_watch_battery_warning(s_battery));
  return 0;
}
'''
        with tempfile.TemporaryDirectory(prefix='watchface-replay-') as tmp:
            path = Path(tmp) / 'replay.c'
            path.write_text(harness)
            output = Path(tmp) / 'replay'
            subprocess.run([os.environ.get('CC', 'cc'), '-std=c99', '-Wall', '-Wextra', '-Werror',
                            str(path), '-o', str(output)], check=True)
            subprocess.run([str(output)], check=True)


    def test_actual_presentation_gate_never_exports_a_yielded_secondary(self):
        source = (ROOT / 'src/c/halftone.c').read_text()
        body = callback(source, 'prv_suspend_presentation') + '\n' + callback(source, 'prv_note_presentation')
        harness = r'''
#include <assert.h>
#include <time.h>
#include "activity_navigation.h"
typedef struct { unsigned type;uint32_t valid_until; } PavDatum;
typedef struct { uint32_t source_valid_until;PavDatum main,support; } PavCard;
typedef struct { struct { struct {int count;}main;bool secondary;}layout;const PavCard *alternate;}ActivityPlan;
typedef struct { ActivityPlan activity_plan;ActivityNavigation navigation;}Native;
typedef struct {int unused;}AppTimer;
static Native store,*s_native=&store;
static struct {struct {PavCard items[2];uint32_t view_sequence;}snapshot;}s_activities;
static struct {uint32_t token;}s_session={7};
static AppTimer timer,*s_presentation_timer;
static bool s_phone_connected=true,s_transport_ready=true;
static unsigned scheduled,cancelled;
static uint8_t sent[ACTIVITY_NAV_BYTES];
static unsigned sends;
static const PavDatum *activity_compact_datum(const PavCard *card){return &card->main;}
static void app_timer_cancel(AppTimer *value){assert(value==&timer);++cancelled;}
static void prv_presentation_refresh(void *context){(void)context;}
static AppTimer *app_timer_register(unsigned delay,void(*callback)(void *),void *context){
 assert(delay==30000&&callback==prv_presentation_refresh&&!context);++scheduled;return &timer;
}
static void prv_send_presentation(void){++sends;activity_navigation_encode(&store.navigation,sent);}
''' + body + r'''
int main(void){
 const uint32_t now=(uint32_t)time(NULL);
 s_activities.snapshot.view_sequence=11;
 s_activities.snapshot.items[0]=(PavCard){.source_valid_until=now+120,.main={1,now+90}};
 s_activities.snapshot.items[1]=(PavCard){.source_valid_until=now+60,.main={1,now+30}};
 store.activity_plan.layout.main.count=1;
 store.activity_plan.alternate=&s_activities.snapshot.items[1];
 /* A fitted-out row can still have its candidate pointer; it must remain absent
  * from both the actual receipt and the Open Activity navigation wire. */
 store.activity_plan.layout.secondary=false;
 prv_note_presentation(&s_activities.snapshot.items[0],true);
 assert(sends==1&&sent[1]==0&&sent[2]==ACTIVITY_NAV_ABSENT);
 assert(store.navigation.expires_at==now+90);
 store.activity_plan.layout.secondary=true;
 prv_note_presentation(&s_activities.snapshot.items[0],true);
 assert(sends==2&&sent[1]==0&&sent[2]==1&&store.navigation.expires_at==now+30);
 store.activity_plan.layout.secondary=false;
 prv_note_presentation(&s_activities.snapshot.items[0],true);
 assert(sends==3&&sent[2]==ACTIVITY_NAV_ABSENT&&store.navigation.expires_at==now+90);
 const unsigned old_scheduled=scheduled,old_cancelled=cancelled;
 assert(s_presentation_timer);
 s_phone_connected=false;
 for(unsigned i=0;i<60;++i)prv_note_presentation(&s_activities.snapshot.items[0],true);
 assert(sends==3&&scheduled==old_scheduled&&cancelled==old_cancelled+1);
 assert(!s_presentation_timer&&!store.navigation.pending);
 s_phone_connected=true;s_transport_ready=false;
 prv_note_presentation(&s_activities.snapshot.items[0],true);
 assert(scheduled==old_scheduled&&sends==3);
 s_transport_ready=true;
 prv_note_presentation(&s_activities.snapshot.items[0],false);
 assert(sends==4&&sent[1]==ACTIVITY_NAV_ABSENT&&sent[2]==ACTIVITY_NAV_ABSENT);
 assert(!s_presentation_timer);
 return 0;
}
'''
        with tempfile.TemporaryDirectory(prefix='halftone-presentation-fit-') as tmp:
            path = Path(tmp) / 'presentation.c'
            path.write_text(harness)
            output = Path(tmp) / 'presentation'
            subprocess.run([os.environ.get('CC', 'cc'), '-std=c99', '-Wall', '-Wextra', '-Werror',
                            '-I' + str(ROOT / 'src/c'), str(path), '-o', str(output)], check=True)
            subprocess.run([str(output)], check=True)



    def test_numeric_activity_reserve_does_not_format_hidden_body_text(self):
        source = (ROOT / 'src/c/halftone.c').read_text()
        body = callback(source, 'prv_activity_reserve')
        harness = r'''
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stddef.h>
#include <string.h>
#define ACTIVITY_LINE_BYTES 128
enum {PAV_TEXT=1,PAV_VALUE=2,PAV_CLOCK=3,PAV_PAUSED=4,PAV_PRESENTATION_MEDIA=5};
typedef struct {unsigned type;}PavDatum;
typedef struct {PavDatum main,support;unsigned source_state,presentation;}PavCard;
typedef struct {int width,ascent,descent;}MusicTextMetrics;
typedef struct {int w;}GSize;
static unsigned formats,body_measures,footer_measures,details;
static bool s_phone_connected=true;
static struct {int body,secondary,footer;}s_type={24,18,20};
static void pav_format_item(const PavCard *card,const PavDatum *datum,uint32_t now,
  bool connected,char *out,size_t cap){
  (void)card;(void)datum;(void)now;(void)connected;assert(cap>8);
  ++formats;strcpy(out,"00:01");
}
static MusicTextMetrics prv_music_measure(void *c,const char *text,int point){
  (void)c;if(point==24){++body_measures;return(MusicTextMetrics){20,8,4};}
  ++footer_measures;return(MusicTextMetrics){strcmp(text,"ÁgjČ")?100:24,10,5};
}
static GSize prv_measure(const char *text,int point){(void)text;(void)point;return(GSize){5};}
static bool pav_datum_visible(const PavCard *card,const PavDatum *datum,uint32_t now,bool connected){
  (void)card;(void)now;return connected&&datum->type!=0;
}
static bool prv_activity_line(const PavCard *card,const PavDatum *datum,uint32_t now,
    int width,bool essential,const char *state,const char *qual,char *out,size_t cap){
  (void)card;(void)datum;(void)now;(void)width;(void)essential;(void)state;(void)qual;
  assert(cap>4);++details;strcpy(out,"Pace");return true;
}
static int prv_footer_point(const char *text){(void)text;return 20;}
static int i18n_get_system_locale(void){return 0;}
typedef struct {const char *paused;}ReadingLanguage;
static const ReadingLanguage *reading_language(int locale){
  (void)locale;static const ReadingLanguage l={"Paused"};return &l;
}
static int body_text_ascent(const char *text,int point){(void)text;(void)point;return 7;}
static int body_text_descent(const char *text,int point){(void)text;(void)point;return 3;}
''' + body + r'''
int main(void){
  PavCard clock={{PAV_CLOCK},{0},0,0};
  PavCard value={{PAV_VALUE},{0},0,0};
  PavCard text={{PAV_TEXT},{PAV_TEXT},0,0};
  for(unsigned i=0;i<60;++i)assert(prv_activity_reserve(&clock,i)==70);
  assert(prv_activity_reserve(&value,60)==70);
  assert(formats==0&&body_measures==0&&footer_measures==61);
  clock.source_state=PAV_PAUSED;clock.support.type=PAV_VALUE;
  assert(prv_activity_reserve(&clock,60)==81&&details==1);
  assert(prv_activity_reserve(&text,60)==70&&formats==1&&body_measures==1);
  return 0;
}
'''
        with tempfile.TemporaryDirectory(prefix='halftone-activity-reserve-') as tmp:
            path = Path(tmp) / 'reserve.c'
            path.write_text(harness)
            output = Path(tmp) / 'reserve'
            subprocess.run([os.environ.get('CC', 'cc'), '-std=c99', '-Wall', '-Wextra', '-Werror',
                            str(path), '-o', str(output)], check=True)
            subprocess.run([str(output)], check=True)

    def test_primary_required_detail_wraps_while_unfit_secondary_stays_absent(self):
        source = (ROOT / 'src/c/halftone.c').read_text()
        body = callback(source, 'prv_activity_line')
        harness = r'''
#include <assert.h>
#include <stdio.h>
#include "watch_layout.h"
#define ACTIVITY_LINE_BYTES 128
enum {PAV_TEXT=1,PAV_VALUE=2};
typedef struct {unsigned type;}PavDatum;
typedef struct {const char *value,*label;}PavCard;
typedef struct {int w;}GSize;
static bool s_phone_connected=true;
static struct {int secondary;}s_type={26};
static bool pav_format_item(const PavCard *card,const PavDatum *datum,unsigned now,
    bool connected,char *out,size_t capacity){(void)datum;(void)now;(void)connected;snprintf(out,capacity,"%s",card->value);return true;}
static GSize prv_measure(const char *text,int point){return (GSize){(int)strlen(text)*point/2};}
static void prv_activity_append(char *text,size_t capacity,const char *tail){
 const size_t n=strlen(text);if(n+4<capacity){watch_layout_copy_utf8(" · ",text+n,capacity-n);watch_layout_copy_utf8(tail,text+strlen(text),capacity-strlen(text));}
}
static const char *activity_role(const PavCard *card,const PavDatum *datum){(void)datum;return card->label?card->label:"";}
static void prv_ellipsize(char *text,size_t capacity,int point,int width){(void)text;(void)capacity;(void)point;(void)width;assert(false);}
''' + body + r'''
int main(void){
 const PavCard card={"1111111111111 km",NULL};const PavDatum detail={PAV_VALUE};char text[128];
 assert(prv_activity_line(&card,&detail,1,152,true,NULL,NULL,text,sizeof(text)));
 assert(!strcmp(text,card.value));
 assert(!prv_activity_line(&card,&detail,1,152,false,NULL,NULL,text,sizeof(text)));
 s_type.secondary=16;
 assert(prv_activity_line(&card,&detail,1,152,false,NULL,NULL,text,sizeof(text)));
 assert(!strcmp(text,card.value));
 s_type.secondary=26;
 const PavCard labelled={"5:12 /km","A very long optional timer label"};
 assert(prv_activity_line(&labelled,&detail,1,152,true,NULL,NULL,text,sizeof(text)));
 assert(!strcmp(text,labelled.value));return 0;
}
'''
        with tempfile.TemporaryDirectory(prefix='halftone-required-detail-') as tmp:
            path = Path(tmp) / 'detail.c'
            path.write_text(harness)
            output = Path(tmp) / 'detail'
            subprocess.run([os.environ.get('CC', 'cc'), '-std=c99', '-Wall', '-Wextra', '-Werror',
                            '-I' + str(ROOT / 'src/c'), str(path), '-o', str(output)], check=True)
            subprocess.run([str(output)], check=True)


    def test_long_navigation_value_measures_and_draws_the_same_fitted_unit(self):
        source = (ROOT / 'src/c/halftone.c').read_text()
        bodies = '\n'.join(callback(source, name) for name in
                           ['prv_vector_width', 'prv_activity_clock_measure',
                            'prv_draw_number', 'prv_activity_value_measure'])
        harness = r'''
#include <assert.h>
#include <stdio.h>
#include "watch_layout.h"
#include "supporting_type.h"
#include "generated_body_metrics.h"
#include "generated_clock_glyphs.h"
typedef int GContext;
typedef struct {int w;} GSize;
typedef struct {char number[32],unit[16];} ReadingParts;
typedef struct {int directions[2];} Card;
typedef struct {const Card *card;} ActivityPlan;
enum {READING_PART_BYTES=32,GTextAlignmentLeft=0};
static HalftoneType s_type;
static int s_text_color,drawn_unit_point;
static int prv_round(float value){return (int)(value+.5f);}
static int prv_point(int point){return point;}
static const ClockGlyph *prv_clock_glyph(unsigned code){
 for(unsigned i=0;i<CLOCK_GLYPH_COUNT;++i)if(clock_glyphs[i].code==code)return &clock_glyphs[i];
 return NULL;
}
/* The packaged Roboto PFO advances for "mi" equal the selected point at
 * 14,16,20,22,24,26 and28px. Its fallback is independent of Fira's advances. */
static GSize prv_measure(const char *text,int point){return (GSize){(int)strlen(text)*point/2};}
static MusicTextMetrics prv_music_measure(void *ctx,const char *text,int point){
 (void)ctx;return (MusicTextMetrics){prv_measure(text,point).w,
   body_text_ascent(text,point),body_text_descent(text,point)};
}
static bool reading_parts(const char *text,ReadingParts *parts){
 return sscanf(text,"%31s %15s",parts->number,parts->unit)==2;
}
static void reading_native_number(const char *text,char *out,size_t size){snprintf(out,size,"%s",text);}
static bool activity_simple_unit(const char *unit){return !strcmp(unit,"mi");}
static void prv_vector(GContext *ctx,const char *text,float x,float y,float point,int color){
 (void)ctx;(void)text;(void)x;(void)y;(void)point;(void)color;
}
static void prv_text(GContext *ctx,const char *text,int point,int x,int y,int width,int color,int align){
 (void)ctx;(void)text;(void)x;(void)y;(void)width;(void)color;(void)align;drawn_unit_point=point;
}
''' + bodies + r'''
int main(void){
 const Card card={{1,0}};ActivityPlan plan={&card};
 ReadingParts parts;assert(reading_parts("1234567890123 mi",&parts));
 for(unsigned size=0;size<3;++size){
  s_type=halftone_type(size);
  MusicTextMetrics value=prv_activity_value_measure(&plan,"1234567890123 mi",14);
  assert(value.width==142&&value.ascent+value.descent==32);
  assert(prv_draw_number(NULL,&parts,106,160,14,halftone_unit_point(s_type,14),112,true));
  assert(drawn_unit_point==14);
 }
 return 0;
}
'''
        profile=(ROOT / 'src/c/supporting_type.h').read_text()
        profile=profile[profile.index('typedef struct {int date'):profile.index('typedef struct {\n  WatchPose')]
        harness=harness.replace('#include "supporting_type.h"',
            'typedef struct {int width,ascent,descent;} MusicTextMetrics;\n'+profile)
        with tempfile.TemporaryDirectory(prefix='halftone-fitted-unit-') as tmp:
            path = Path(tmp) / 'unit.c'
            path.write_text(harness)
            output = Path(tmp) / 'unit'
            subprocess.run([os.environ.get('CC', 'cc'), '-std=c99', '-Wall', '-Wextra', '-Werror',
                            '-I' + str(ROOT / 'src/c'), str(path), '-o', str(output)], check=True)
            subprocess.run([str(output)], check=True)


if __name__ == '__main__':
    unittest.main()
