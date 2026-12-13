#include <assert.h>
#include "../src/c/activity_presentation.h"
#include "../src/c/generated_body_metrics.h"
#include "../src/c/generated_clock_glyphs.h"

static MusicTextMetrics measure(void *context,const char *text,int point) {
  (void)context;int width=0;
  if(point>32)point=32;
  const unsigned char *cursor=(const unsigned char *)text;
  while(*cursor){const uint32_t code=body_metric_next_codepoint(&cursor);width+=point/(code==' '?4:2);}
  return (MusicTextMetrics){width,body_text_ascent(text,point),body_text_descent(text,point)};
}
static MusicTextMetrics clock_measure(void *context,const char *text,int point) {
  (void)context;int width=0,ascent=0,descent=0;
  for(const unsigned char *at=(const unsigned char *)text;*at;++at) {
    const ClockGlyph *glyph=NULL;
    for(unsigned i=0;i<CLOCK_GLYPH_COUNT;++i)if(clock_glyphs[i].code==*at)glyph=&clock_glyphs[i];
    assert(glyph);width+=glyph->advance;
    if(glyph->y_max>ascent)ascent=glyph->y_max;
    if(-glyph->y_min>descent)descent=-glyph->y_min;
  }
  return (MusicTextMetrics){(width*point+500)/1000,(ascent*point+999)/1000,(descent*point+999)/1000};
}

static void check(ActivityLayout *p,const char *main,bool vector) {
  assert(p->main.count>0&&p->main.count<=3);
  const MusicTextMetrics first=(vector?clock_measure:measure)(NULL,p->main.text[0],p->point);
  assert(p->left>=24&&p->left+first.width<=176);
  assert(p->main_baseline[0]-first.ascent>=p->top+(p->secondary?32:4));
  for(int i=0;i<p->main.count;++i) {
    const MusicTextMetrics ink=(vector?clock_measure:measure)(NULL,p->main.text[i],p->point);
    assert(p->main_baseline[i]+ink.descent<=MUSIC_BOTTOM);
  }
  if(vector)assert(p->main.complete&&!strcmp(p->main.text[0],main));
  if(p->footer.count) {
    const int last=p->footer.count-1;
    assert(p->footer_left>=24&&p->footer_left+p->footer_width<=176);
    assert(p->footer_baseline[last]+measure(NULL,p->footer.text[last],p->footer_point).descent<=208);
  }
}
static unsigned role_queries,support_queries,clock_queries;
static MusicTextMetrics counted_body(void *context,const char *text,int point) {
  (void)context;(void)point;
  if(!strcmp(text,"Pace"))++role_queries;
  if(!strcmp(text,"Paused"))++support_queries;
  return (MusicTextMetrics){(int)strlen(text)*4,8,4};
}
static MusicTextMetrics counted_clock(void *context,const char *text,int point) {
  (void)context;(void)text;++clock_queries;
  return (MusicTextMetrics){point*2,24,4};
}
static void check_layout_work(void) {
  ActivityLayout plan;
  const int top=ACTIVITY_CONTENT_TOP;
  ActivityGeometry g={0,70,top+100,0,70};
  activity_layout_build_in("00:05","Pace","Paused","",false,true,false,false,false,false,false,
      18,18,top,counted_body,counted_clock,NULL,&plan,24,18,26,g.bottom,false,g);
  assert(plan.main.count==1&&plan.support.count==1&&plan.role_baseline);
  assert(role_queries==1&&support_queries==2);
  assert(plan.main_baseline[0]+4+4==plan.support_baseline[0]-8);
  clock_queries=0;
  g.bottom=top+42;
  activity_layout_build_in("00:05","","Paused","",false,true,false,false,false,false,false,
      18,18,top,counted_body,counted_clock,NULL,&plan,24,18,26,g.bottom,false,g);
  assert(plan.main.count==1&&plan.point==32&&!plan.support.count);
  // Probe each point just once, even though no size fits with support present.
  assert(clock_queries==9);

  // The number and its unit/state must win over an optional caption.
  // Use fixed 28px ink so a normal 28px footer leaves too little room.
  g.bottom=top+60;
  activity_layout_build_in("00:05","","","Paused",false,true,false,true,false,false,false,
      18,18,top,counted_body,counted_clock,NULL,&plan,24,18,26,g.bottom,true,g);
  assert(plan.main.count==1&&!plan.secondary&&plan.footer.count==1);
  assert(!strcmp(plan.main.text[0],"00:05")&&!strcmp(plan.footer.text[0],"Paused"));
  g.bottom=top+50;
  activity_layout_build_in("00:05","","","Optional identity",false,false,true,true,false,false,true,
      18,18,top,counted_body,counted_clock,NULL,&plan,24,18,26,g.bottom,false,g);
  assert(plan.main.count==1&&!plan.secondary&&!plan.footer.count&&!plan.icon_size);
  assert(!strcmp(plan.main.text[0],"00:05"));
  activity_layout_build_in("00:05","","","Paused",false,true,false,true,false,false,false,
      18,18,top,counted_body,counted_clock,NULL,&plan,24,18,26,g.bottom,true,g);
  assert(!plan.main.count&&!plan.secondary);
  assert(plan.footer.count==1&&!strcmp(plan.footer.text[0],"Paused"));
}
int main(void) {
  check_layout_work();
  PavCard clock={.main={.type=PAV_CLOCK},.source_state=PAV_PAUSED};
  assert(activity_compact_pause_mark(&clock));
  clock.directions[0]=PAV_DIRECTION_STRAIGHT;
  assert(!activity_compact_pause_mark(&clock));
  clock.directions[0]=0;clock.flags=PAV_HAS_IMAGE;
  assert(!activity_compact_pause_mark(&clock));
  clock.flags=0;clock.source_state=PAV_ACTIVE;
  assert(!activity_compact_pause_mark(&clock));
  clock.source_state=PAV_PAUSED;clock.compact_item=1;clock.support.type=PAV_VALUE;
  assert(!activity_compact_pause_mark(&clock));
  clock.support.type=PAV_CLOCK;
  assert(activity_compact_pause_mark(&clock));
  // Loading/missing artwork uses precisely the same metadata and title geometry.
  for(unsigned secondary=0;secondary<2;++secondary)for(unsigned artist=0;artist<2;++artist){
    ActivityLayout pending,loaded;
    activity_layout_build("A long song title that wraps across lines","","",artist?"Paused · Artist":"",
        true,false,false,secondary,false,false,true,24,22,ACTIVITY_CONTENT_TOP,
        measure,measure,NULL,&pending);
    activity_layout_build("A long song title that wraps across lines","","",artist?"Paused · Artist":"",
        true,false,false,secondary,true,false,true,24,22,ACTIVITY_CONTENT_TOP,
        measure,measure,NULL,&loaded);
    assert(pending.icon_size==28&&pending.main.count&&memcmp(&pending,&loaded,sizeof(pending))==0);
  }
  ActivityLayout p;
  const char *clocks[]={"00:00","02:31","59:59","24:00:00","1193046:28:15"};
  for(unsigned top=ACTIVITY_EXPANDED_TOP;top<=ACTIVITY_CONTENT_TOP;++top)
    for(unsigned secondary=0;secondary<2;++secondary)
      for(unsigned i=0;i<sizeof(clocks)/sizeof(clocks[0]);++i) {
        activity_layout_build(clocks[i],"","","Tea",false,true,false,secondary,false,false,true,
          24,22,top,measure,clock_measure,NULL,&p);
        check(&p,clocks[i],true);
      }
  const char *titles[]={"Track","Flower In A Hurricane [from the soundtrack]","Dlouhý název se třemi řádky a diakritikou"};
  for(unsigned i=0;i<3;++i)for(unsigned secondary=0;secondary<2;++secondary) {
    activity_layout_build(titles[i],"","","Justice",true,false,false,secondary,true,false,true,
        24,22,ACTIVITY_CONTENT_TOP,measure,clock_measure,NULL,&p);
    check(&p,titles[i],false);
    assert(p.point==24&&p.icon_size==28&&p.footer_left==60);
    assert(!strncmp(p.main.text[0],titles[i],strlen(p.main.text[0])-3));
  }
  activity_layout_build("Xef","","Long optional message body that needs ellipsis","Signal",false,false,false,false,true,false,true,
      24,22,ACTIVITY_EXPANDED_TOP,measure,clock_measure,NULL,&p);
  check(&p,"Xef",false);assert(p.support.count==1);
  char protected[128]="5:12 /km";
  const int width=measure(NULL,protected,24).width;
  activity_footer_optional(protected,sizeof(protected),"Long optional identity",24,width,measure,NULL);
  assert(!strcmp(protected,"5:12 /km"));
  assert(activity_simple_unit("km")&&!activity_simple_unit(":12 /km"));
  activity_layout_build_type("02:31","","","Paused\n1111111111111 km",
      false,true,false,true,false,false,false,16,26,116,measure,clock_measure,NULL,&p,
      28,26,30,203,true);
  assert(p.main.count==1&&p.main.complete&&p.footer.count==2&&p.footer.complete);
  assert(!strcmp(p.footer.text[1],"1111111111111 km"));
  activity_layout_build_type("Xef","","See you at the station!","Signal",
      false,false,false,true,true,false,true,26,26,116,measure,clock_measure,NULL,&p,
      28,26,30,203,false);
  assert(p.main.count&&p.support.count&&!p.secondary);
  return 0;
}
