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
#include "splash_image.h"

namespace ControlsUI {
static constexpr const char *MENU[]={"Training","History","New session","Settings","Battles","Tournament","Analysis","String wear check","Back"};
static_assert(sizeof(MENU)/sizeof(MENU[0])==Controls::MENU_COUNT,"one label per menu row");
// By Controls::Setting value; the list shows them in Controls::ORDER.
static constexpr const char *SETTINGS[]={"Sleep after","RPM method","Brightness","Flip display","Sensor profile","Theme","Best effect","Celebrate","Sound","Mounting","Shake to wake","Wipe all","Device","Battery icon","Bluetooth","Min RPM","Bey Compass","Splash screen","Back"};
static_assert(sizeof(SETTINGS)/sizeof(SETTINGS[0])==Controls::SETTING_COUNT+1,"one label per setting, then Back");
// Set by the UI owner before rendering: the visible theme's colors, the
// names the Theme row shows (custom themes; the built-in names otherwise),
// the milestone table the Celebrate editor summarizes and the firmware's
// runtime ("0.20.8-sticks3-songs-pm"), whose version the Device row shows.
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
  // Eight rows close up to clear the footer; the Menu's nine, in groups, further.
  const bool nine=count>8;
  for(unsigned i=0;i<count;++i) {
    if((groups>>i)&1u)space+=5;
    const int pitch=nine?20:count>7?23:27,y=(nine?30:42)+int(i)*pitch+space;
    if(i==selected)g.drawRoundRect(4,y-(nine?2:4),g.width()-8,nine?20:25,4,colors.accent);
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
    case Controls::Setting::Celebrate:snprintf(out,length,"%s",Milestones::Mode(value)==Milestones::Mode::Both?"Bests + milestones":Milestones::label(Milestones::Mode(value)));break;
    case Controls::Setting::Sound:snprintf(out,length,"%s",Appearance::label(Appearance::Sound(value)));break;
    case Controls::Setting::Mount:snprintf(out,length,"%s",MountOrientation::label(MountOrientation::Mode(value)));break;
    case Controls::Setting::ShakeWake:snprintf(out,length,"%s",value?"On":"Off");break;
    case Controls::Setting::Bluetooth:snprintf(out,length,"%s",value?"On":"Off");break;
    case Controls::Setting::WipeAll:snprintf(out,length,"Erase device data");break;
    case Controls::Setting::About:snprintf(out,length,"Firmware %.*s",versionLength(runtime),runtime);break;
    case Controls::Setting::BatteryIcon:snprintf(out,length,"%s",value?"On":"Off");break;
    case Controls::Setting::Compass:snprintf(out,length,"%s",value==0?"Right spin":value==1?"Left spin":"Off");break;
    case Controls::Setting::MinRpm:MinRpm::label(out,length,uint8_t(value));break;
    case Controls::Setting::Splash:snprintf(out,length,"%s",Splash::label(Splash::Mode(value)));break;
  }
}
// What holding a button does, on the line above the footer, where a tap has
// taken both of its names.
inline void holdHint(lgfx::LGFXBase &g,const char *label) {
  g.setTextDatum(top_center);g.setTextColor(colors.muted,colors.background);
  g.drawString(label,g.width()/2,219,1);
}
inline void settings(lgfx::LGFXBase &g,const Controls::State &state,const uint8_t *values) {
  heading(g,"Settings");char text[24];
  // Six settings to a page, and Back under the last page's.
  const unsigned page=Controls::pageOf(state.setting),first=page*Controls::PAGE_ROWS;
  const unsigned rows=Controls::PAGE_ROWS+(page+1==Controls::SETTINGS_PAGES);
  for(unsigned p=0;p<rows;++p) {
    const unsigned i=Controls::rowAt(first+p);
    const int y=32+int(p)*28;const bool back=i==Controls::SETTING_COUNT;
    if(i==state.setting)g.drawRoundRect(4,y-3,g.width()-8,back?21:29,4,colors.accent);
    g.setTextColor(i==state.setting?colors.accent:colors.text,colors.background);
    if(back){g.drawString(SETTINGS[i],g.width()/2,y-2,2);continue;}
    g.drawString(SETTINGS[i],g.width()/2,y-2,2);
    value(text,sizeof(text),i,values[i]);g.drawString(text,g.width()/2,y+15,1);
  }
  holdHint(g,"Hold A Next page");
  footer(g,Controls::editable(state.setting) && state.setting!=unsigned(Controls::Setting::Bluetooth)?"A Edit  B Next":
    state.setting<Controls::SETTING_COUNT?"A Open  B Next":"A Back  B Next");
}
inline void editor(lgfx::LGFXBase &g,const Controls::State &state,bool failed,bool changedMetric) {
  heading(g,SETTINGS[state.setting]);char text[24];value(text,sizeof(text),state.setting,state.draft);
  // The value centered at full width, in a card.
  g.drawRoundRect(4,68,g.width()-8,64,5,colors.muted);
  const int valueWidth=g.width()-16,cx=g.width()/2;
  // Theme names share one readable size while cycling; a custom name too
  // wide for it drops to the small font.
  const int valueFont=state.setting==unsigned(Controls::Setting::Theme)?(g.textWidth(text,&fonts::Font2)<=valueWidth?2:1):
    g.textWidth(text,&fonts::Font4)<=valueWidth?4:
    g.textWidth(text,&fonts::Font2)<=valueWidth?2:1;
  g.setTextColor(colors.accent,colors.background);
  g.drawString(text,cx,valueFont==4?88:valueFont==2?92:96,valueFont);
  // One short line under the card, only where the value does not say enough.
  char note[28]="";
  switch(Controls::Setting(state.setting)) {
    case Controls::Setting::Celebrate: {
      // The milestone table is edited on the web.
      if(!Milestones::milestones(Milestones::Mode(state.draft)) || !milestones)break;
      const auto &m=*milestones;char low[12],high[12];
      Milestones::rpmText(low,sizeof(low),m.row(0).rpm);Milestones::rpmText(high,sizeof(high),m.row(m.count()-1).rpm);
      if(m.count()==1)snprintf(note,sizeof(note),"1 milestone, %s",low);
      else snprintf(note,sizeof(note),"%u from %s to %s",m.count(),low,high);
      break;
    }
    case Controls::Setting::Compass:snprintf(note,sizeof(note),"%s",state.draft==2?"Level only":"Your Bey's spin");break;
    case Controls::Setting::MinRpm:snprintf(note,sizeof(note),"Slower is not saved");break;
    case Controls::Setting::Splash:if(state.draft)snprintf(note,sizeof(note),"Shown as it starts");break;
    default:if(changedMetric)snprintf(note,sizeof(note),"Starts a new session");break;
  }
  g.setTextColor(colors.text,colors.background);
  if(*note)g.drawString(note,cx,146,1);
  // Where more effects come from (0.21.1), below the previewed effect's card,
  // and a splash screen of the player's own.
  const bool splash=state.setting==unsigned(Controls::Setting::Splash);
  if(state.setting==unsigned(Controls::Setting::BestEffect) || (splash && !state.draft)) {
    g.drawString(splash?"Make your own at":"More effects at",cx,146,1);
    g.setTextColor(colors.muted,colors.background);
    g.drawString("launchlab.beywatch.gg",cx,160,1);
  }
  if(failed){g.setTextColor(colors.warning,colors.background);g.drawString("Not saved. Try again",cx,190,1);}
  holdHint(g,"Hold: A Prev  B Back");
  footer(g,"A Save  B Next");
}
// Two choices one above the other, the first one (which changes nothing)
// chosen until B moves on.
inline void choices(lgfx::LGFXBase &g,int top,const char *cancel,const char *act,bool acting) {
  for(const bool second:{false,true}) {
    const int y=top+(second?42:0);
    if(second==acting)g.drawRoundRect(12,y,g.width()-24,32,4,colors.accent);
    g.setTextColor(second==acting?colors.accent:colors.text,colors.background);
    g.drawString(second?act:cancel,g.width()/2,y+8,2);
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
// The battery is empty: saving, then off by itself (low_battery.h). Below a
// pairing number, which must stay readable while A can confirm it.
inline void batteryEmpty(lgfx::LGFXBase &g,bool pairing=false) {
  const int top=pairing?136:84;
  g.fillRoundRect(6,top,g.width()-12,52,5,colors.background);
  g.drawRoundRect(6,top,g.width()-12,52,5,colors.warning);
  g.setTextDatum(top_center);g.setTextColor(colors.warning,colors.background);
  g.drawString("Battery empty",g.width()/2,top+8,2);
  g.setTextColor(colors.text,colors.background);
  g.drawString("Saving, then off",g.width()/2,top+31,1);
}
// The Bluetooth page: On or Off (A changes it, which restarts the stick), the
// name the stick appears under, which is the Battle Pass's so that its apps
// find it (on two lines if longer than the screen is wide), and Forget phones.
inline void bluetoothPage(lgfx::LGFXBase &g,unsigned row,bool on,bool connected,const char *name,int bonds,bool failed=false) {
  heading(g,"Bluetooth");
  const int cx=g.width()/2;
  auto choice=[&](unsigned i,int y,int height,const char *label,const char *detail) {
    if(i==row)g.drawRoundRect(4,y-3,g.width()-8,height,4,colors.accent);
    g.setTextColor(i==row?colors.accent:colors.text,colors.background);
    g.drawString(label,cx,detail?y-2:y,2);
    if(detail)g.drawString(detail,cx,y+15,1);
  };
  choice(0,33,30,"Bluetooth",on?"On, experimental":"Off");
  g.setTextColor(colors.muted,colors.background);g.drawString("Appears as",cx,72,1);
  g.setTextColor(colors.text,colors.background);g.drawString(name,cx,83,1);
  failed=failed && on;
  g.setTextColor(failed?colors.warning:connected?colors.ready:colors.muted,colors.background);
  g.drawString(!on?"Radio off":failed?"Could not start":connected?"Phone connected":"No phone connected",cx,97,1);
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
  bool tooSlow=false;     // the pull just made was under Min RPM and not counted
  unsigned waiting=0;     // launches an app has not yet confirmed (0x75)
  unsigned synced=0;      // launches the last sync confirmed, 0 for none yet
};
// The Beyblade X page (Battle Pass profile, docs/BLE_BATTLE_PASS.md): whether
// an app is here, A held as the pass's button, which apps ask for to register
// a pass, and how many launches wait for the next sync.
inline void beybladeX(lgfx::LGFXBase &g,const PassView &v) {
  heading(g,"Beyblade X");
  const int cx=g.width()/2;
  g.setTextColor(!v.on || v.tournament || v.tooSlow?colors.warning:v.app?colors.ready:colors.muted,colors.background);
  g.drawString(!v.on?"Bluetooth is off":v.tournament?"Tournament: no RPM":v.tooSlow?"TOO SLOW":v.app?"App connected":v.phone?"Phone connected":"Waiting for app",cx,34,1);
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
// Forget phones: Cancel is chosen first, since it needs the phone paired again.
inline void forgetPhones(lgfx::LGFXBase &g,bool forget) {
  heading(g,"Forget phones");g.setTextColor(colors.text,colors.background);
  g.drawString("Pair again afterwards",g.width()/2,42,1);
  choices(g,86,"Cancel","Forget",forget);
}
// Before Bluetooth turns on: what it is and what it costs. The page is the
// question, so A answers it and B goes back.
inline void enableBluetooth(lgfx::LGFXBase &g) {
  heading(g,"Bluetooth");
  const int cx=g.width()/2;
  g.setTextColor(colors.text,colors.background);g.drawString("Turn on?",cx,78,2);
  g.setTextColor(colors.warning,colors.background);g.drawString("Experimental",cx,102,2);
  g.setTextColor(colors.muted,colors.background);
  g.drawString("Uses more battery",cx,134,1);
  g.drawString("Restarts the stick",cx,148,1);
  footer(g,"A Turn on  B Back");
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
// While a button is held: what it will do, over a bar that fills until it
// does. The bar is below the label, clear of whatever a page draws above it
// (it used to strike through Main's degrees).
inline void hold(lgfx::LGFXBase &g,const char *label,unsigned elapsed,unsigned duration) {
  if(elapsed<Controls::HOLD_SHOWS_MS)return;  // a tap keeps the page's footer
  footer(g,"");
  g.drawString(label,g.width()/2,230,1);
  g.fillRect(4,238,int((g.width()-8)*std::min(elapsed,duration)/duration),2,colors.accent);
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
// The battery, then what the unit runs, for an owner and for support: the
// firmware release, the launches its history holds, how full the app's part of
// the flash is, the unit's ID (its MAC, also its USB serial number) and the build.
inline void device(lgfx::LGFXBase &g,bool valid,int percent,unsigned millivolts,bool chargeKnown,bool charging,const FlashInfo &flash,
  const char *deviceId,unsigned launches) {
  const int cx=g.width()/2;char line[32];heading(g,"Device");
  if(valid)snprintf(line,sizeof(line),"%d%%",std::clamp(percent,0,100));else snprintf(line,sizeof(line),"--");
  const bool low=valid && percent<=20;
  g.setTextColor(low?colors.warning:colors.accent,colors.background);g.drawString(line,cx,34,4);
  g.drawRoundRect(29,64,74,17,3,colors.muted);g.fillRect(103,69,4,7,colors.muted);
  if(valid)g.fillRect(33,68,66*std::clamp(percent,0,100)/100,9,low?colors.warning:colors.accent);
  const char *state=!chargeKnown?"Charge unknown":charging?"Charging":"Not charging";
  if(valid)snprintf(line,sizeof(line),"%s  %.2f V",state,millivolts/1000.0);else snprintf(line,sizeof(line),"No battery reading");
  g.setTextColor(colors.text,colors.background);g.drawString(line,cx,88,1);
  auto row=[&](int y,const char *label,const char *text) {
    g.setTextDatum(top_left);g.setTextColor(colors.muted,colors.background);g.drawString(label,8,y,1);
    g.setTextDatum(top_right);g.setTextColor(colors.text,colors.background);g.drawString(text,g.width()-8,y,1);
  };
  const int length=versionLength(runtime);
  snprintf(line,sizeof(line),"%.*s",length,runtime);row(114,"Firmware",line);
  snprintf(line,sizeof(line),"%u",launches);row(132,"Launches",line);
  constexpr float MIB=1048576.f;
  if(flash.appKnown())snprintf(line,sizeof(line),"%.2f/%.2f MB",flash.app/MIB,flash.slot/MIB);else snprintf(line,sizeof(line),"--");
  row(150,"App",line);
  row(168,"ID",deviceId);
  g.setTextDatum(top_center);
  g.setTextColor(colors.muted,colors.background);g.drawString("launchlab.beywatch.gg",cx,194,1);
  g.setTextColor(colors.faint,colors.background);g.drawString(runtime[length]?runtime+length+1:"",cx,208,1);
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
    if(WearCheck::FRESH_BASELINE_RPM>0.0f)
      snprintf(line,sizeof(line),"%u%% of new",unsigned(std::lround(WearCheck::healthPercent(wear.overallMean()))));
    else snprintf(line,sizeof(line),"Average");
    g.setTextColor(colors.muted,colors.background);
    g.drawString(line,cx,35,1);
    snprintf(line,sizeof(line),"%ld",std::lround(wear.overallMean()));
    g.setTextColor(colors.number,colors.background);
    g.drawString(line,cx,46,4);
    g.setTextColor(colors.muted,colors.background);
    g.drawString("RPM",cx,76,1);
    // By where the string pointed (2/3 String down, 3/3 String up).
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
    g.drawString("Retry: hold level",cx,50,1);
  } else if(outcome==WearCheck::Outcome::RejectedVert) {
    g.setTextColor(colors.warning,colors.background);
    g.drawString("Retry: tilt to 90",cx,50,1);
  } else if(outcome==WearCheck::Outcome::RejectedFlip) {
    g.setTextColor(colors.warning,colors.background);
    g.drawString("Retry: turn it over",cx,50,1);
  } else if(outcome==WearCheck::Outcome::RejectedNoImu) {
    g.setTextColor(colors.warning,colors.background);
    g.drawString("Retry: wait a moment",cx,50,1);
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
  footer(g,wear.totalAccepted()?"A Undo  Hold B Back":"Hold B Back");
}
}
