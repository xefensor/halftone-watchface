#include <assert.h>
#include "../src/c/reading_layout.h"
#include "../src/c/generated_clock_glyphs.h"

static void bounded(ReadingNumberLayout p) {
  assert(!p.overflow&&p.point>=22&&p.width<=READING_CONTENT_WIDTH);
}

static void paired(void) {
  ReadingNumberInput input[2]={{60,22,18,true,false,false},{120,18,18,true,true,false}};
  ReadingNumberLayout out[2],reversed[2];
  reading_number_pair(input,40,out);
  bounded(out[0]);bounded(out[1]);assert(out[0].point==out[1].point);
  // Width boundary: exactly full is legal, the next pixel must reflow.
  input[0]=(ReadingNumberInput){(READING_CONTENT_WIDTH-20)*2.5f,18,0,false,false,true};
  input[1]=(ReadingNumberInput){60,0,0,false,false,false};
  reading_number_pair(input,40,out);assert(out[0].point==40&&out[0].width==READING_CONTENT_WIDTH);
  input[0].width_at_100+=2.5f;
  reading_number_pair(input,40,out);assert(out[0].point<40&&out[0].point==out[1].point);
  for(int preferred=24;preferred<=46;preferred+=2)
    for(int width=50;width<=450;width+=17)
      for(unsigned caption=0;caption<2;++caption){
        input[0]=(ReadingNumberInput){60,22,18,true,false,caption};
        input[1]=(ReadingNumberInput){width,18,18,true,true,caption};
        reading_number_pair(input,preferred,out);
        assert(out[0].point==out[1].point);
        for(unsigned i=0;i<2;++i)if(!out[i].overflow){
          bounded(out[i]);assert(!caption||!out[i].unit_below);
          if(i)assert(out[i].icon);
        }
        ReadingNumberInput swap[2]={input[1],input[0]};reading_number_pair(swap,preferred,reversed);
        for(unsigned i=0;i<2;++i){assert(out[i].point==reversed[1-i].point);assert(out[i].width==reversed[1-i].width);}
        // A unit can move only when it cannot fit inline even at the floor.
        for(unsigned i=0;i<2;++i) {
          ReadingNumberInput inline_only=input[i];
          inline_only.keep_unit_inline=true;
          assert(!out[i].unit_below||
              reading_number_at(inline_only,READING_NUMBER_MIN).overflow);
          // No larger shared size exists under the same per-slot policy.
          if(!reading_number_at(inline_only,READING_NUMBER_MIN).overflow)
            input[i]=inline_only;
        }
        if(out[0].point<preferred&&out[0].point<46){
          ReadingNumberLayout a=reading_number_at(input[0],out[0].point+2),b=reading_number_at(input[1],out[1].point+2);
          assert(a.overflow||b.overflow);
        }
      }
  input[0]=(ReadingNumberInput){60,22,18,true,false,false};
  input[1]=(ReadingNumberInput){0};reading_number_pair(input,40,out);assert(out[0].point==40);
  input[1]=(ReadingNumberInput){900,0,0,false,false,true};reading_number_pair(input,40,out);
  assert(out[1].overflow&&out[0].point==out[1].point); // Full overflow, never partial digits.
}

static void numeric_units(void) {
  // 72px rectangular and asymmetric usable widths representative of round layouts.
  const int widths[][2]={{72,72},{64,68},{72,58}};
  const int unit_widths[]={18,24,31}; // %, degrees and multi-letter units
  for(unsigned w=0;w<3;++w)for(unsigned u=0;u<3;++u)
    for(unsigned side=0;side<2;++side)for(int preferred=28;preferred<=46;preferred+=18){
      ReadingNumberInput in[2]={{60,0,0,false,false,false},{60,0,0,false,false,false}};
      ReadingNumberLayout out[2];
      in[side]=(ReadingNumberInput){110,unit_widths[u],18,true,false,false};
      reading_number_pair_in(in,preferred,widths[w],out);
      assert(!out[side].overflow&&!out[side].unit_below);
      assert(out[side].width<=widths[w][side]&&out[0].point==out[1].point);
    }
  for(unsigned side=0;side<2;++side){
    const int narrow[]={58,58};
    ReadingNumberInput in[2]={{124,24,0,false,false,false},{124,24,0,false,false,false}};
    ReadingNumberLayout out[2];
    in[side]=(ReadingNumberInput){160,35,0,false,false,false};
    reading_number_pair_in(in,46,narrow,out);
    assert(!out[side].overflow&&out[side].unit_below);
    assert(!out[1-side].overflow&&!out[1-side].unit_below);
    in[side].keep_unit_inline=true; // Caption reserves the other line.
    reading_number_pair_in(in,46,narrow,out);
    assert(out[side].overflow&&!out[side].unit_below);
    assert(!out[1-side].overflow&&!out[1-side].unit_below);
  }
  ReadingNumberInput icon[2]={{124,18,18,true,true,false},{0,0,0,false,false,false}};
  ReadingNumberLayout out[2];
  reading_number_pair(icon,46,out);
  assert(!out[0].overflow&&!out[0].unit_below&&out[0].icon);
}

static float glyph_width_at_100(const char *text) {
  unsigned advances=0;
  for(;*text;++text)for(unsigned j=0;j<CLOCK_GLYPH_COUNT;++j)
    if(clock_glyphs[j].code==(unsigned char)*text)advances+=clock_glyphs[j].advance;
  return advances*100.0f/CLOCK_FONT_UNITS_PER_EM;
}

static void real_glyph_units(void) {
  // Synthetic unit widths bracket compact and accessibility text measurements;
  // vector digits (including minus signs/decimals) use this face's actual font.
  const char *numbers[]={"0","9","40","99","100","-12","37.5","1234"};
  const int widths[][2]={{READING_CONTENT_WIDTH,READING_CONTENT_WIDTH},{58,66}};
  for(unsigned w=0;w<2;++w)for(unsigned side=0;side<2;++side)
    for(unsigned n=0;n<sizeof(numbers)/sizeof(numbers[0]);++n)
      for(int size=16;size<=22;size+=3) {
        const int unit=n<5?size:n==5?size+5:n==6?size+12:widths[w][side]-4;
        const bool required_icon=n<5;
        ReadingNumberInput in[2]={{60,0,0,false,false,false},{60,0,0,false,false,false}};
        in[side]=(ReadingNumberInput){glyph_width_at_100(numbers[n]),unit,18,true,required_icon,false};
        ReadingNumberLayout out[2];
        reading_number_pair_in(in,40,widths[w],out);
        const int full_width=(int)(in[side].width_at_100*READING_NUMBER_MIN/100+0.999f)+
            unit+READING_UNIT_GAP+(required_icon?18+READING_ICON_GAP:0);
        assert(!out[side].overflow&&(!required_icon||out[side].icon));
        assert(out[side].unit_below==(full_width>widths[w][side]));
        assert(out[side].width<=widths[w][side]&&out[side].point==out[1-side].point);
        if(n==2&&w==0)assert(!out[side].unit_below); // User's 40% on either side.
      }
}

static void reference_pair(const ReadingNumberInput in[2],int preferred,
    const int widths[2],ReadingNumberLayout out[2]) {
  if(preferred>46)preferred=46;
  if(preferred<24)preferred=24;
  preferred&=~1;
  ReadingNumberInput fit[2]={in[0],in[1]};
  bool preferred_fits=true;
  for(unsigned i=0;i<2;++i){
    fit[i].keep_unit_inline=true;
    out[i]=reading_number_at_in(fit[i],preferred,widths[i]);
    if(in[i].width_at_100>0&&out[i].overflow)preferred_fits=false;
  }
  if(preferred_fits)return;
  for(unsigned i=0;i<2;++i){
    if(in[i].unit_width&&out[i].overflow&&
        reading_number_at_in(fit[i],READING_NUMBER_MIN,widths[i]).overflow)
      fit[i].keep_unit_inline=in[i].keep_unit_inline;
  }
  for(int point=preferred;point>=READING_NUMBER_MIN;point-=2){
    bool fits=true;
    for(unsigned i=0;i<2;++i){
      out[i]=reading_number_at_in(fit[i],point,widths[i]);
      if(in[i].width_at_100>0&&out[i].overflow)fits=false;
    }
    if(fits)return;
  }
}

static unsigned random_value(void) {
  static unsigned state=4875213u;
  state=state*1664525u+1013904223u;return state>>8;
}

static void pair_search_matches_reference(void) {
  for(unsigned n=0;n<32768;++n){
    ReadingNumberInput in[2];
    int widths[2];
    for(unsigned i=0;i<2;++i){
      unsigned icon=random_value()%3;
      in[i]=(ReadingNumberInput){random_value()%11?(random_value()%1800+1)*0.25f:0,
          random_value()%74,random_value()%21,icon!=0,icon==2,random_value()%2!=0};
      widths[i]=48+random_value()%52;
    }
    const int preferred=20+random_value()%27;
    ReadingNumberLayout expected[2],actual[2];
    reference_pair(in,preferred,widths,expected);
    reading_number_pair_in(in,preferred,widths,actual);
    for(unsigned i=0;i<2;++i){
      assert(expected[i].point==actual[i].point);
      assert(expected[i].number_width==actual[i].number_width);
      assert(expected[i].width==actual[i].width);
      assert(expected[i].icon==actual[i].icon);
      assert(expected[i].unit_below==actual[i].unit_below);
      assert(expected[i].overflow==actual[i].overflow);
    }
  }
}

int main(void) {
  pair_search_matches_reference();
  numeric_units();
  real_glyph_units();
  paired();
  // Representative Fira advances at100pt and exact Roboto22 unit widths.
  ReadingNumberLayout p=reading_number_layout(60,40,22,20,true,false,false);
  bounded(p);assert(p.icon&&!p.unit_below&&p.point==40);
  p=reading_number_layout(190,40,22,20,true,false,true);
  bounded(p);assert(!p.icon&&!p.unit_below); // Unit+qualifier precede decoration.
  p=reading_number_layout(190,40,14,20,true,true,false);
  bounded(p);assert(p.icon); // A bare percent keeps its meaningful icon.
  p=reading_number_layout(180,40,45,20,true,false,false);
  bounded(p);assert(!p.icon&&p.unit_below&&p.point==40);
  p=reading_number_layout(180,28,45,18,true,false,true);
  assert(p.overflow&&!p.unit_below); // Caption owns the second line.
  p=reading_number_layout(260,40,36,20,false,false,true);
  assert(p.overflow&&!p.unit_below); // Full currency value cannot fit at22.
  p=reading_number_layout(900,28,0,0,false,false,false);
  assert(p.overflow); // Never turn an arbitrary long number into an ellipsis.
  p=reading_number_layout(60,40,100,20,true,false,false);
  assert(p.overflow); // Units are never shrunk or silently truncated.
  for(int preferred=24;preferred<=40;++preferred)
    for(int advance=45;advance<=240;advance+=15)
      for(int unit=0;unit<=60;unit+=12)
        for(unsigned required=0;required<2;++required)
          for(unsigned caption=0;caption<2;++caption) {
            p=reading_number_layout(advance,preferred,unit,20,true,required,caption);
            if(p.overflow)continue;
            bounded(p);assert(!required||p.icon);assert(!caption||!p.unit_below);
            assert(p.width==p.number_width+(p.icon?24:0)+
                (!p.unit_below&&unit?unit+READING_UNIT_GAP:0));
          }
  return 0;
}
