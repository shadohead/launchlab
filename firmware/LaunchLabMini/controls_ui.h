#pragma once
#include <cstring>
#include "controls.h"
#include "rpm_estimator.h"
#include "sensor_profile.h"
#include "appearance.h"
#include "milestones.h"
#include "palette.h"
#include "theme_library.h"
#include "mount_orientation.h"
#include "wipe_confirmation.h"

namespace ControlsUI {
static constexpr const char *MENU[]={"History","New session","Tournament","Battles","Training","String wear check","Analysis","Device","Bluetooth","Settings","Back"};
static_assert(sizeof(MENU)/sizeof(MENU[0])==Controls::MENU_COUNT,"one label per menu row");
static constexpr const char *HISTORY[]={"Launches","Pull trend","Session trend","Back"};
// By Controls::Setting value; the list shows them in Controls::ORDER.
static constexpr const char *SETTINGS[]={"Sleep after","RPM method","Brightness","Flip display","Sensor profile","Theme","Best effect","Celebrate","Sound","Mounting","Shake to wake","Wipe all","About","Battery icon","Bluetooth","Min RPM","Back"};
static_assert(sizeof(SETTINGS)/sizeof(SETTINGS[0])==Controls::SETTING_COUNT+1,"one label per setting, then Back");
// Set by the UI owner before rendering: the visible theme's colors, the
// names the Theme row shows (custom themes; the built-in names otherwise),
// the milestone table the Celebrate editor summarizes and the firmware's
// runtime ("0.20.8-sticks3-songs-pm"), whose version the About row shows.
static Palette::Colors colors=Themes::builtIn(Themes::FALLBACK);
static const char *(*themeLabel)(Appearance::Theme)=nullptr;
static const Milestones::Config *milestones=nullptr;
static const char *runtime="";
// The release number alone: the runtime up to its build name.
inline int versionLength(const char *text){return int(strcspn(text,"-"));}
inline void footer(lgfx::LGFXBase &g,const char *label) {
  g.fillRect(0,229,g.width(),11,colors.background);
  g.setTextDatum(top_center);g.setTextColor(colors.muted,colors.background);
  g.drawString(label,g.width()/2,231,1);
}
inline void heading(lgfx::LGFXBase &g,const char *label) {
  g.setTextDatum(top_center);g.setTextColor(colors.text,colors.background);
  g.drawString(label,g.width()/2,8,2);
}
// `groups` (bit i: row i starts a group) puts a little space above those rows.
inline void list(lgfx::LGFXBase &g,const char *title,const char *const *labels,unsigned count,unsigned selected,unsigned groups=0) {
  heading(g,title);
  int space=0;
  // Eight rows close up to clear the footer; nine, in groups, further, the
  // ten of 0.21.0 (with Battles) to a row for each line of text, and the
  // Menu's eleven (with Training) to the lines themselves, two pixels apart.
  const bool ten=count>9,eleven=count>10;
  for(unsigned i=0;i<count;++i) {
    if((groups>>i)&1u)space+=eleven?2:ten?3:5;
    const int pitch=eleven?18:ten?19:count>8?20:count>7?23:27,y=(eleven?26:ten?28:count>8?30:42)+int(i)*pitch+space;
    if(i==selected)g.drawRoundRect(4,y-(eleven?1:count>8?2:4),g.width()-8,eleven?18:ten?19:count>8?20:25,4,colors.accent);
    g.setTextColor(i==selected?colors.accent:colors.text,colors.background);
    g.drawString(labels[i],g.width()/2,y,2);
  }
  footer(g,selected+1==count?"A Back  B Next":"A Open  B Next");
}
inline void value(char *out,unsigned length,unsigned setting,unsigned value) {
  switch(Controls::Setting(setting)) {
    case Controls::Setting::Sleep:snprintf(out,length,"%u min",value);break;
    case Controls::Setting::Rpm:snprintf(out,length,"%s",RpmEstimator::label(RpmEstimator::Mode(value)));break;
    case Controls::Setting::Brightness:snprintf(out,length,"%u%%",value);break;
    case Controls::Setting::Flip:snprintf(out,length,"%s",value?"On":"Off");break;
    case Controls::Setting::Sensor:snprintf(out,length,"%s",StickS3SensorProfile::label(StickS3SensorProfile::Mode(value)));break;
    case Controls::Setting::Theme:snprintf(out,length,"%s",themeLabel?themeLabel(Appearance::Theme(value)):Appearance::label(Appearance::Theme(value)));break;
    case Controls::Setting::BestEffect:snprintf(out,length,"%s",Appearance::label(Appearance::Effect(value)));break;
    case Controls::Setting::Celebrate:snprintf(out,length,"%s",Milestones::label(Milestones::Mode(value)));break;
    case Controls::Setting::Sound:snprintf(out,length,"%s",Appearance::label(Appearance::Sound(value)));break;
    case Controls::Setting::Mount:snprintf(out,length,"%s",MountOrientation::label(MountOrientation::Mode(value)));break;
    case Controls::Setting::ShakeWake:snprintf(out,length,"%s",value?"On":"Off");break;
    case Controls::Setting::Bluetooth:snprintf(out,length,"%s",value?"On":"Off");break;
    case Controls::Setting::WipeAll:snprintf(out,length,"Erase device data");break;
    case Controls::Setting::About:snprintf(out,length,"Firmware %.*s",versionLength(runtime),runtime);break;
    case Controls::Setting::BatteryIcon:snprintf(out,length,"%s",value?"On":"Off");break;
    case Controls::Setting::MinRpm:MinRpm::label(out,length,uint8_t(value));break;
  }
}
inline void settings(lgfx::LGFXBase &g,const Controls::State &state,const uint8_t *values) {
  heading(g,"Settings");char text[24];
  // Pages of five rows (Controls::ORDER): general, appearance, then the
  // unit's own six: Mounting, Flip display, Battery icon, Wipe all, About and
  // Back, whose sixth row takes the space the "B Next" hint has on the others.
  using Controls::PAGE_ROWS;using Controls::LAST_PAGE;
  const unsigned at=Controls::position(state.setting),first=at<LAST_PAGE?at/PAGE_ROWS*PAGE_ROWS:LAST_PAGE,
    last=first<LAST_PAGE?first+PAGE_ROWS-1:Controls::ROWS;
  for(unsigned p=first;p<=last;++p) {
    const unsigned i=Controls::rowAt(p);
    const int y=33+int(p-first)*31;
    if(i==state.setting)g.drawRoundRect(4,y-3,g.width()-8,30,4,colors.accent);
    g.setTextColor(i==state.setting?colors.accent:colors.text,colors.background);
    g.drawString(SETTINGS[i],g.width()/2,y,2);
    if(i<Controls::SETTING_COUNT){value(text,sizeof(text),i,values[i]);g.drawString(text,g.width()/2,y+18,1);}
  }
  if(first<LAST_PAGE){g.setTextColor(colors.muted,colors.background);g.drawString(first?"B Next: mounting":"B Next: appearance",g.width()/2,194,1);}
  const bool opens=state.setting==unsigned(Controls::Setting::WipeAll) || state.setting==unsigned(Controls::Setting::About);
  footer(g,opens?"A Open  B Next":state.setting<Controls::SETTING_COUNT?"A Edit  B Next":"A Back  B Next");
}
inline void editor(lgfx::LGFXBase &g,const Controls::State &state,bool failed,bool changedMetric) {
  heading(g,SETTINGS[state.setting]);char text[24];value(text,sizeof(text),state.setting,state.draft);
  g.setTextColor(colors.muted,colors.background);g.drawString("Hold B cancels",g.width()/2,35,1);
  // Center the value at full width, with a quiet cycle hint below its card.
  g.drawRoundRect(4,68,g.width()-8,64,5,colors.muted);
  const int valueWidth=g.width()-16,valueX=g.width()/2;
  // Theme names share one readable size while cycling; a custom name too
  // wide for it drops to the small font.
  const int valueFont=state.setting==unsigned(Controls::Setting::Theme)?(g.textWidth(text,&fonts::Font2)<=valueWidth?2:1):
    g.textWidth(text,&fonts::Font4)<=valueWidth?4:
    g.textWidth(text,&fonts::Font2)<=valueWidth?2:1;
  g.setTextColor(colors.accent,colors.background);
  g.drawString(text,valueX,valueFont==4?86:valueFont==2?91:95,valueFont);
  g.setTextColor(colors.faint,colors.background);g.drawString("B next option ->",g.width()/2,139,1);
  if(changedMetric) {
    g.setTextColor(colors.text,colors.background);
    g.drawString("Next pull starts",g.width()/2,154,1);
    g.drawString("a new session",g.width()/2,169,1);
  }
  if(state.setting==unsigned(Controls::Setting::Celebrate)) {
    // What the choice celebrates; the milestone table is edited on the web.
    const auto mode=Milestones::Mode(state.draft);char line[28];
    g.setTextColor(colors.text,colors.background);
    if(!Milestones::milestones(mode) || !milestones){g.drawString("Each new personal",g.width()/2,154,1);g.drawString("best celebrates",g.width()/2,169,1);}
    else {
      const auto &m=*milestones;char low[12],high[12];
      Milestones::rpmText(low,sizeof(low),m.row(0).rpm);Milestones::rpmText(high,sizeof(high),m.row(m.count()-1).rpm);
      if(m.count()==1)snprintf(line,sizeof(line),"1 milestone, %s",low);
      else snprintf(line,sizeof(line),"%u steps %s-%s",m.count(),low,high);
      g.drawString(line,g.width()/2,154,1);
      g.drawString(mode==Milestones::Mode::Both?"and new bests":"Edit table online",g.width()/2,169,1);
    }
  }
  if(state.setting==unsigned(Controls::Setting::MinRpm)) {
    g.setTextColor(colors.text,colors.background);
    g.drawString("Slower pulls and",g.width()/2,154,1);
    g.drawString("rewinds not saved",g.width()/2,169,1);
  }
  if(state.setting==unsigned(Controls::Setting::BestEffect)) {
    // 0.21.1: where more effects come from, below the previewed effect's card.
    g.setTextColor(colors.text,colors.background);
    g.drawString("More effects in",g.width()/2,154,1);
    g.drawString("Customize at",g.width()/2,169,1);
    g.setTextColor(colors.muted,colors.background);
    g.drawString("launchlab.beywatch.gg",g.width()/2,184,1);
  }
  if(state.setting==unsigned(Controls::Setting::Mount)) {
    g.setTextColor(colors.text,colors.background);
    g.drawString("Align level + replay",g.width()/2,154,1);
    g.drawString("to your mount",g.width()/2,169,1);
  }
  if(failed){g.setTextColor(colors.warning,colors.background);g.drawString("Could not apply",g.width()/2,196,1);}
  footer(g,"A Apply  B Next");
}
inline void session(lgfx::LGFXBase &g,bool start) {
  heading(g,"New session");g.setTextColor(colors.text,colors.background);
  g.drawString("Keep past launches",g.width()/2,42,1);
  const char *labels[]={"Cancel","Start"};
  for(unsigned i=0;i<2;++i) {
    const int y=91+int(i)*42;
    if(bool(i)==start)g.drawRoundRect(12,y-5,g.width()-24,32,4,colors.accent);
    g.setTextColor(bool(i)==start?colors.accent:colors.text,colors.background);
    g.drawString(labels[i],g.width()/2,y,2);
  }
  footer(g,"A Choose  B Next");
}
// Saving, then restarting to apply Bluetooth.
inline void restarting(lgfx::LGFXBase &g) {
  g.fillRoundRect(6,90,g.width()-12,40,5,colors.background);
  g.drawRoundRect(6,90,g.width()-12,40,5,colors.warning);
  g.setTextColor(colors.warning,colors.background);
  g.drawString("Saving, restarting",g.width()/2,103,1);
}
// The Bluetooth page: On or Off (A changes it, which restarts the stick), the
// name the stick appears under, which is the Battle Pass's so that its apps
// find it (on two lines if longer than the screen is wide), and Forget phones.
inline void bluetoothPage(lgfx::LGFXBase &g,unsigned row,bool on,bool connected,const char *name,int bonds) {
  heading(g,"Bluetooth");
  const int cx=g.width()/2;
  auto choice=[&](unsigned i,int y,int height,const char *label,const char *detail) {
    if(i==row)g.drawRoundRect(4,y-3,g.width()-8,height,4,colors.accent);
    g.setTextColor(i==row?colors.accent:colors.text,colors.background);
    g.drawString(label,cx,y,2);
    if(detail)g.drawString(detail,cx,y+18,1);
  };
  choice(0,33,30,"Bluetooth",on?"On, experimental":"Off");
  g.setTextColor(colors.muted,colors.background);g.drawString("Appears as",cx,72,1);
  g.setTextColor(colors.text,colors.background);g.drawString(name,cx,83,1);
  g.setTextColor(connected?colors.ready:colors.muted,colors.background);
  g.drawString(!on?"Radio off":connected?"Phone connected":"No phone connected",cx,97,1);
  char line[24];snprintf(line,sizeof(line),"%d phone%s paired",bonds,bonds==1?"":"s");
  g.setTextColor(colors.muted,colors.background);g.drawString(line,cx,109,1);
  choice(1,128,24,"Beyblade X",nullptr);
  choice(2,160,24,"Forget phones",nullptr);
  choice(3,192,24,"Back",nullptr);
  footer(g,row==0?(on?"A Turn off  B Next":"A Turn on  B Next"):row<3?"A Open  B Next":"A Back  B Next");
}
// What the Beyblade X page shows: the Battle Pass profile as an app sees it.
struct PassView {
  bool on=false;          // Bluetooth on
  bool app=false;         // an app subscribed to the Battle Pass profile
  bool phone=false;       // any phone on the link
  bool button=false;      // A held: the pass's button
  bool tournament=false;  // tournament mode hides RPM, so the pass tells nothing
  unsigned waiting=0;     // launches an app has not yet confirmed (0x75)
  unsigned synced=0;      // launches the last sync confirmed, 0 for none yet
};
// The Beyblade X page (Battle Pass profile, docs/BLE_BATTLE_PASS.md): whether
// an app is here, A held as the pass's button, which apps ask for to register
// a pass, and how many launches wait for the next sync.
inline void beybladeX(lgfx::LGFXBase &g,const PassView &v) {
  heading(g,"Beyblade X");
  const int cx=g.width()/2;
  g.setTextColor(!v.on || v.tournament?colors.warning:v.app?colors.ready:colors.muted,colors.background);
  g.drawString(!v.on?"Bluetooth is off":v.tournament?"Tournament: no RPM":v.app?"App connected":v.phone?"Phone connected":"Waiting for app",cx,34,1);
  // The button: filled while held.
  const int by=96,radius=34;
  if(v.button)g.fillCircle(cx,by,radius,colors.accent);
  else g.drawCircle(cx,by,radius,colors.accent);
  g.setTextColor(v.button?colors.background:colors.accent,v.button?colors.accent:colors.background);
  g.drawString("PASS",cx,by-8,2);
  g.setTextColor(v.button?colors.background:colors.muted,v.button?colors.accent:colors.background);
  g.drawString(v.button?"pressed":"hold A",cx,by+10,1);
  g.setTextColor(colors.muted,colors.background);
  g.drawString("To register a pass,",cx,146,1);
  g.drawString("hold A when asked",cx,158,1);
  char line[24];
  snprintf(line,sizeof(line),"To sync: %u",v.waiting);
  g.setTextColor(colors.text,colors.background);g.drawString(line,cx,182,1);
  if(v.synced) {
    snprintf(line,sizeof(line),"Last sync: %u",v.synced);
    g.setTextColor(colors.ready,colors.background);g.drawString(line,cx,196,1);
  }
  footer(g,"Hold A Button  B Back");
}
// Forget phones: chosen like New session, since it needs the phone paired again.
inline void forgetPhones(lgfx::LGFXBase &g,bool forget) {
  heading(g,"Forget phones");g.setTextColor(colors.text,colors.background);
  g.drawString("Pair again afterwards",g.width()/2,42,1);
  const char *labels[]={"Cancel","Forget"};
  for(unsigned i=0;i<2;++i) {
    const int y=91+int(i)*42;
    if(bool(i)==forget)g.drawRoundRect(12,y-5,g.width()-24,32,4,colors.accent);
    g.setTextColor(bool(i)==forget?colors.accent:colors.text,colors.background);
    g.drawString(labels[i],g.width()/2,y,2);
  }
  footer(g,"A Choose  B Next");
}
// Before Bluetooth turns on (0.20.9): it is experimental, and says so. Chosen
// like New session, Cancel first, so a stray A changes nothing.
inline void enableBluetooth(lgfx::LGFXBase &g,bool enable) {
  heading(g,"Bluetooth");
  const int cx=g.width()/2;
  g.setTextColor(colors.warning,colors.background);g.drawString("Experimental",cx,34,2);
  g.setTextColor(colors.text,colors.background);
  g.drawString("Still being tested.",cx,58,1);
  g.drawString("Uses more battery",cx,71,1);
  g.drawString("while it is on.",cx,82,1);
  const char *labels[]={"Cancel","Turn on"};
  for(unsigned i=0;i<2;++i) {
    const int y=112+int(i)*42;
    if(bool(i)==enable)g.drawRoundRect(12,y-5,g.width()-24,32,4,colors.accent);
    g.setTextColor(bool(i)==enable?colors.accent:colors.text,colors.background);
    g.drawString(labels[i],cx,y,2);
  }
  footer(g,"A Choose  B Next");
}
// A phone asks to pair: over whatever was on screen, until answered or timed out.
// Automatic: the stick has no bond, so it accepts by itself shortly; B still rejects.
inline void comparison(lgfx::LGFXBase &g,uint32_t number,bool automatic) {
  g.fillScreen(colors.background);
  heading(g,"Pair phone?");
  const int cx=g.width()/2;
  g.setTextColor(colors.text,colors.background);g.drawString(automatic?"Check it on the phone":"Same number on phone?",cx,60,1);
  char digits[8];snprintf(digits,sizeof(digits),"%03u %03u",unsigned(number/1000%1000),unsigned(number%1000));
  g.setTextColor(colors.accent,colors.background);g.drawString(digits,cx,95,4);
  footer(g,automatic?"B reject":"A confirm, B reject");
}
inline void hold(lgfx::LGFXBase &g,const char *label,unsigned elapsed,unsigned duration) {
  footer(g,label);
  g.fillRect(4,225,int((g.width()-8)*std::min(elapsed,duration)/duration),2,colors.accent);
}
// The charge in the top right corner, as a phone shows it (Battery icon,
// 0.20.8): an outline whose fill follows the charge, no percentage. The fill
// takes the warning color at 20% or less, as the Battery page does, and the
// ready color while charging, with a bolt through the middle (0.20.9); there
// is no icon without a fresh reading.
struct CornerBattery {
  static constexpr int RIGHT=24,TOP=2,WIDTH=18,HEIGHT=8,FILL=WIDTH-4;
  // The charging bolt: each row's first column and width, from BOLT_LEFT.
  static constexpr int BOLT_ROWS=10,BOLT_LEFT=6;
  static constexpr uint8_t BOLT[BOLT_ROWS][2]={{4,2},{3,2},{2,2},{1,2},{0,5},{1,5},{3,2},{2,2},{1,2},{0,2}};
  enum Tone:uint8_t {Normal,Low,Charging};
  int8_t percent=-1;
  uint8_t fill=0;  // columns of FILL; 0 draws nothing
  Tone tone=Normal;
  bool operator==(const CornerBattery &o)const{return fill==o.fill && tone==o.tone && percent==o.percent;}
  bool operator!=(const CornerBattery &o)const{return !(*this==o);}
};
inline CornerBattery cornerBattery(bool valid,int percent,bool charging) {
  CornerBattery b;
  if(!valid || percent<0)return b;
  b.fill=uint8_t(std::max(1,(std::min(percent,100)*CornerBattery::FILL+50)/100));
  b.percent=int8_t(std::min(percent,100));
  b.tone=charging?CornerBattery::Charging:percent<=20?CornerBattery::Low:CornerBattery::Normal;
  return b;
}
inline void cornerBattery(lgfx::LGFXBase &g,CornerBattery b,bool showPercent=false) {
  using B=CornerBattery;
  if(!b.fill)return;
  const int x=g.width()-B::RIGHT;
  g.drawRoundRect(x,B::TOP,B::WIDTH,B::HEIGHT,2,colors.muted);
  g.fillRect(x+B::WIDTH,B::TOP+2,1,B::HEIGHT-4,colors.muted);  // the terminal
  g.fillRect(x+2,B::TOP+2,b.fill,B::HEIGHT-4,b.tone==B::Charging?colors.ready:b.tone==B::Low?colors.warning:colors.text);
  if(showPercent){char label[8];snprintf(label,sizeof(label),"%d%%",int(b.percent));
    g.setTextDatum(top_right);g.setTextColor(b.tone==B::Charging?colors.ready:b.tone==B::Low?colors.warning:colors.text,colors.background);
    g.drawString(label,x-2,B::TOP,1);
  }
  if(b.tone!=B::Charging)return;
  // The bolt through its middle, a row above and below the outline, on a
  // background halo so it reads over the fill at any charge.
  for(const bool halo:{true,false})for(int row=0;row<B::BOLT_ROWS;++row) {
    const int left=x+B::BOLT_LEFT+B::BOLT[row][0],y=B::TOP-1+row,width=B::BOLT[row][1];
    if(halo)g.fillRect(left-1,y-1,width+2,3,colors.background);else g.fillRect(left,y,width,1,colors.text);
  }
}
struct FlashInfo {
  uint32_t total=0,app=0,slot=0;
  bool appKnown()const{return app>0 && slot>0 && app<=slot;}
};
inline void device(lgfx::LGFXBase &g,bool valid,int percent,unsigned millivolts,bool chargeKnown,bool charging,const FlashInfo &flash) {
  const int cx=g.width()/2;char line[32];heading(g,"Device");
  g.setTextColor(colors.muted,colors.background);g.drawString("Battery",cx,32,1);
  if(valid)snprintf(line,sizeof(line),"%d%%",std::clamp(percent,0,100));else snprintf(line,sizeof(line),"--");
  const bool low=valid && percent<=20;
  g.setTextColor(low?colors.warning:colors.accent,colors.background);g.drawString(line,cx,44,4);
  g.drawRoundRect(29,77,74,17,3,colors.muted);g.fillRect(103,82,4,7,colors.muted);
  if(valid)g.fillRect(33,81,66*std::clamp(percent,0,100)/100,9,low?colors.warning:colors.accent);
  g.setTextColor(colors.text,colors.background);
  if(valid)snprintf(line,sizeof(line),"%.2f V",millivolts/1000.0);else snprintf(line,sizeof(line),"Reading unavailable");
  g.drawString(line,cx,101,valid?2:1);
  g.drawString(!chargeKnown?"Charge status unknown":charging?"Charging":"Not charging",cx,124,1);
  g.setTextColor(colors.text,colors.background);g.drawString("Flash",cx,147,2);
  constexpr float MIB=1048576.f;
  if(flash.total)snprintf(line,sizeof(line),"Total %.2f MiB",flash.total/MIB);else snprintf(line,sizeof(line),"Total unavailable");
  g.drawString(line,cx,171,1);
  if(flash.appKnown())snprintf(line,sizeof(line),"App %.2f/%.2f MiB",flash.app/MIB,flash.slot/MIB);else snprintf(line,sizeof(line),"App unavailable");
  g.drawString(line,cx,187,1);
  if(flash.appKnown())snprintf(line,sizeof(line),"App free %.2f MiB",(flash.slot-flash.app)/MIB);else snprintf(line,sizeof(line),"App free unavailable");
  g.drawString(line,cx,203,1);
  g.setTextColor(colors.muted,colors.background);g.drawString("App = firmware slot",cx,218,1);
  footer(g,"A Done");
}
// What the unit runs, for an owner and for support: the firmware release and
// its build, the unit's ID (its MAC, also its USB serial number) and how many
// pulls its history holds.
inline void about(lgfx::LGFXBase &g,const char *deviceId,unsigned pulls) {
  const int cx=g.width()/2;
  heading(g,"About");
  const int length=versionLength(runtime);char line[32];
  g.setTextColor(colors.muted,colors.background);g.drawString("Firmware",cx,38,1);
  snprintf(line,sizeof(line),"%.*s",length,runtime);
  g.setTextColor(colors.accent,colors.background);g.drawString(line,cx,52,4);
  g.setTextColor(colors.faint,colors.background);g.drawString(runtime[length]?runtime+length+1:"",cx,82,1);
  g.setTextColor(colors.muted,colors.background);g.drawString("Device ID",cx,108,1);
  g.setTextColor(colors.text,colors.background);g.drawString(deviceId,cx,122,1);
  g.setTextColor(colors.muted,colors.background);g.drawString("Pulls saved",cx,148,1);
  snprintf(line,sizeof(line),"%u",pulls);
  g.setTextColor(colors.text,colors.background);g.drawString(line,cx,162,2);
  g.setTextColor(colors.muted,colors.background);g.drawString("launchlab.beywatch.gg",cx,200,1);
  footer(g,"A Back");
}
inline void wipe(lgfx::LGFXBase &g,const WipeConfirmation &flow,uint32_t now,bool failed,bool blocked,bool complete) {
  heading(g,"Wipe all");
  if(complete) {
    g.setTextColor(colors.text,colors.background);g.drawString("Data erased",g.width()/2,78,2);
    g.drawString("Release buttons",g.width()/2,123,1);
    g.drawString("to restart",g.width()/2,141,1);
    footer(g,"Restart after release");return;
  }
  if(blocked && !flow.active()) {
    g.setTextColor(colors.warning,colors.background);g.drawString("Wipe incomplete",g.width()/2,72,2);
    g.setTextColor(colors.text,colors.background);g.drawString("Review and retry",g.width()/2,113,1);
    g.drawString("to finish wiping",g.width()/2,131,1);
    footer(g,"A Review  B Restart");return;
  }
  char step[16];snprintf(step,sizeof(step),"Step %u of 3",unsigned(flow.stage())+1);
  g.setTextColor(colors.muted,colors.background);g.drawString(step,g.width()/2,35,1);
  g.setTextColor(colors.text,colors.background);
  switch(flow.stage()) {
    case WipeConfirmation::Stage::Warning:
      g.drawString("Erase this device?",g.width()/2,63,1);
      g.drawString("All launches",g.width()/2,93,2);
      g.drawString("Personal bests",g.width()/2,116,2);
      g.drawString("Tilt recordings",g.width()/2,139,2);
      g.drawString("All settings",g.width()/2,162,2);
      footer(g,"A Continue  B Cancel");break;
    case WipeConfirmation::Stage::Confirm:
      g.drawString("This can't be undone.",g.width()/2,69,1);
      g.drawString("Back up first",g.width()/2,111,2);
      g.drawString("Erase everything?",g.width()/2,148,1);
      footer(g,"A Confirm  B Cancel");break;
    case WipeConfirmation::Stage::Armed:
      g.drawString("Hold A for 3 sec",g.width()/2,77,2);
      g.drawString(flow.awaitingRelease()?"Release buttons":"Release to stop",g.width()/2,115,1);
      g.drawString("B cancels",g.width()/2,133,1);
      g.drawRoundRect(14,155,g.width()-28,17,3,colors.muted);
      g.fillRect(16,157,int((g.width()-32)*flow.elapsed(now)/WipeConfirmation::HOLD_MS),13,colors.warning);
      footer(g,"Hold A  B Cancel");break;
  }
  if(failed){g.setTextColor(colors.warning,colors.background);g.drawString(blocked?"Wipe needs retry":"Try again when idle",g.width()/2,199,1);}
}
// detectorReady: the RPM detector would measure a burst now. In its rearm
// second after a burst a release counts as that burst's rewind and is never
// measured, so PULL OUT shows WAIT and LET GO waits for it (0.20.4).
// mount: the Mounting setting the tilt is read in (Settings, Mounting); a
// Sidecar install measured as Top (or a turned Top) reads its level 90 degrees
// off, and the page then asks about the other one (otherMount).
inline void wearCheck(lgfx::LGFXBase &g,const WearCheck::Session &wear,const WearCheck::Tilt &rawTilt,const WearCheck::Tilt &displayTilt,
  bool detectorReady=true,const char *mount="Top mount",const char *otherMount="Sidecar install?") {
  const int cx=g.width()/2;
  if(wear.complete()) {
    heading(g,"String wear check");
    g.drawRoundRect(8,31,g.width()-16,58,5,colors.accent);
    char line[28];
    if(WearCheck::FRESH_BASELINE_RPM>0.0f) {
      snprintf(line,sizeof(line),"AVG RETRACT %u%%",unsigned(std::lround(WearCheck::healthPercent(wear.overallMean()))));
    } else {
      snprintf(line,sizeof(line),"AVG RETRACTION");
    }
    g.setTextColor(colors.muted,colors.background);
    g.drawString(line,cx,35,1);
    snprintf(line,sizeof(line),"%ld",std::lround(wear.overallMean()));
    g.setTextColor(colors.number,colors.background);
    g.drawString(line,cx,46,4);
    snprintf(line,sizeof(line),"RPM  (med %ld)",std::lround(wear.overallMedianMean()));
    g.setTextColor(colors.muted,colors.background);
    g.drawString(line,cx,76,1);
    // By the direction each stage asked for (2/3 Pull Down, 3/3 Pull Up).
    const char *stageNames[WearCheck::STAGES]={"Level","Down","Up"};
    for(unsigned s=0;s<WearCheck::STAGES;++s) {
      const int y=93+int(s)*40;
      g.drawRoundRect(8,y,g.width()-16,36,4,colors.muted);
      // Five-digit pulls drop the unit and the spaces to fit the card (font 1 is 6 px a glyph).
      const bool wide=std::max({wear.pullRpm(s,0),wear.pullRpm(s,1),wear.pullRpm(s,2)})>=9999.5f;
      snprintf(line,sizeof(line),wide?"%s: %ld":"%s: %ld RPM",stageNames[s],std::lround(wear.stageMean(s)));
      g.setTextColor(colors.text,colors.background);
      g.drawString(line,cx,y+4,2);
      snprintf(line,sizeof(line),wide?"%ld/%ld/%ld":"%ld / %ld / %ld",
        std::lround(wear.pullRpm(s,0)),std::lround(wear.pullRpm(s,1)),std::lround(wear.pullRpm(s,2)));
      g.setTextColor(colors.muted,colors.background);
      g.drawString(line,cx,y+23,1);
    }
    footer(g,"A Again  Hold B Back");
    return;
  }
  const auto stage=wear.stage();
  heading(g,WearCheck::stageHeader(stage));
  g.setTextColor(colors.text,colors.background);
  g.drawString(WearCheck::stagePrompt(stage),cx,30,2);
  char sub[28];
  const auto outcome=wear.lastOutcome();
  if(outcome==WearCheck::Outcome::RejectedLevel) {
    g.setTextColor(colors.warning,colors.background);
    g.drawString("Retry: hold 0-12 deg",cx,50,1);
  } else if(outcome==WearCheck::Outcome::RejectedVert) {
    g.setTextColor(colors.warning,colors.background);
    g.drawString("Retry: hold 90 deg",cx,50,1);
  } else if(outcome==WearCheck::Outcome::RejectedFlip) {
    g.setTextColor(colors.warning,colors.background);
    g.drawString("Retry: flip 180 deg",cx,50,1);
  } else if(outcome==WearCheck::Outcome::RejectedNoImu) {
    g.setTextColor(colors.warning,colors.background);
    g.drawString("Retry: wait for IMU",cx,50,1);
  } else if(outcome==WearCheck::Outcome::EarlyRelease) {
    g.setTextColor(colors.warning,colors.background);
    g.drawString("Retry: hold longer",cx,50,1);
  } else if(outcome==WearCheck::Outcome::RejectedSignal || outcome==WearCheck::Outcome::Missed) {
    g.setTextColor(colors.warning,colors.background);
    g.drawString("Retry: not measured",cx,50,1);
  } else if(wear.currentStageCount()>0) {
    snprintf(sub,sizeof(sub),"Last: %ld RPM",std::lround(wear.lastRpm()));
    g.setTextColor(colors.ready,colors.background);
    g.drawString(sub,cx,50,1);
  } else {
    g.setTextColor(colors.muted,colors.background);
    g.drawString("Pull, hold, let go",cx,50,1);
  }
  for(unsigned p=0;p<WearCheck::PULLS_PER_STAGE;++p) {
    const int px=9+int(p)*40,pw=37,ph=18;
    const bool done=p<wear.currentStageCount();
    g.drawRoundRect(px,63,pw,ph,4,done?colors.accent:colors.muted);
    if(done)snprintf(sub,sizeof(sub),"%ld",std::lround(wear.pullRpm(unsigned(stage),p)));
    else snprintf(sub,sizeof(sub),"#%u",p+1);
    g.setTextColor(done?colors.number:colors.muted,colors.background);
    g.drawString(sub,px+pw/2,68,1);
  }
  const int cy=125,radius=32;
  const auto align=wear.evaluate(rawTilt);
  const uint16_t ringColor=align==WearCheck::Alignment::Ready?colors.ready:colors.muted;
  g.drawRoundRect(cx-radius,cy-radius,2*radius,2*radius,radius,colors.muted);
  g.fillRect(cx-radius+3,cy,2*radius-6,1,colors.muted);
  g.fillRect(cx,cy-radius+3,1,2*radius-6,colors.muted);
  g.drawRoundRect(cx-14,cy-14,28,28,14,ringColor);
  if(rawTilt.valid) {
    float dx=0.0f,dy=0.0f;
    wear.reticleOffset(rawTilt,displayTilt,dx,dy);
    const int dotX=cx+int(std::lround(dx*26.0f));
    const int dotY=cy+int(std::lround(dy*26.0f));
    const uint16_t dotColor=align==WearCheck::Alignment::Ready?colors.ready:colors.warning;
    g.fillRect(dotX-3,dotY-3,7,7,dotColor);
    snprintf(sub,sizeof(sub),"%.1f deg",rawTilt.degrees);
    g.setTextColor(dotColor,colors.background);
    g.drawString(sub,cx,166,2);
  } else {
    g.setTextColor(colors.muted,colors.background);
    g.drawString("--.- deg",cx,166,2);
  }
  // On target the label is the pull's step: PULL OUT (WAIT while the
  // detector rearms), HOLD, then LET GO.
  const bool aligned=align==WearCheck::Alignment::Ready;
  const char *label=aligned?WearCheck::stepLabel(wear.step(),detectorReady):WearCheck::alignmentLabel(align);
  const bool waiting=aligned && wear.step()==WearCheck::Step::PullOut && !detectorReady;
  const uint16_t alignColor=waiting || align==WearCheck::Alignment::NoImu?colors.muted:
    !aligned?colors.warning:wear.step()==WearCheck::Step::Hold?colors.accent:colors.ready;
  g.setTextColor(alignColor,colors.background);
  g.drawString(label,cx,188,2);
  if(wear.mountHint()) {
    // Level in the other Mounting, not in this one.
    g.setTextColor(colors.warning,colors.background);
    g.drawString(otherMount,cx,207,1);
    g.drawString("Settings > Mounting",cx,217,1);
  } else {
    g.setTextColor(colors.muted,colors.background);
    g.drawString(mount,cx,210,1);
  }
  footer(g,"A Reset  Hold B Back");
}
}
