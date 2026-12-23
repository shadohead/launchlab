#!/usr/bin/env python3
"""The Bluetooth link and the Battle Pass exchange, from the app's side.

Compiles the real ble_link.h and the sketch's own BattlePassFeed against a
stand-in for the BLE library and NimBLE (fakes/ble_stack_fake.h), and plays
the Beyblade X app on it: registration with the button held, a sync, the
clear and the power-off. The link is cut after every packet and every write,
the stack runs out of buffers at every packet, and the app writes in the
middle of every send. What must hold: a complete list or none, every answer
once and in order, nothing left over for the next phone.
"""
from pathlib import Path
import os
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
source = (root / 'LaunchLabMini/LaunchLabMini.ino').read_text()
pages = (root / 'LaunchLabMini/controls_ui.h').read_text()


def block(text, signature, end=''):
    start = text.index(signature)
    cursor = text.index('{', start) + 1
    depth = 1
    while depth:
        depth += (text[cursor] == '{') - (text[cursor] == '}')
        cursor += 1
    return text[start:cursor] + end + '\n'


code = r'''
#include "ble_stack_fake.h"
#include "ble_link.h"
#include "battle_radio.h"
#include "practice_history.h"
#include "settings_save.h"
#include <cassert>
#include <iostream>
#define LOOP_HELPER
namespace ControlsUI {
''' + block(pages, 'struct PassView', ';') + r'''}
struct {float rpm[1]={};}static personalBests;
struct {int percent=80;bool valid(uint32_t)const{return true;}}static battery;
struct {uint16_t ms[2]={10,20},rpm[2]={5000,6000};unsigned count=2;}static latestCurve;
struct {struct {bool held=false;bool isPressed()const{return held;}}BtnA;}static M5;
static int esp_efuse_mac_get_default(uint8_t *id){for(unsigned i=0;i<6;++i)id[i]=uint8_t(i+1);return 0;}
static PracticeHistory practice;static uint32_t passConfirmed=0,passLastSync=0;
static bool tournamentMode=false,dirty=false,bluetoothOn=true;static SettingsSave settingsSave;
''' + block(source, 'namespace BattlePassFeed {\n') + r'''
using namespace FakeBle;
using Bytes=std::vector<uint8_t>;
static bool onPage=false,measuring=false;static unsigned handled=0;
static int32_t handler(uint8_t op,const uint8_t *,size_t,uint8_t *out,size_t) {
  ++handled;
  if(op==5 || op==10){for(unsigned i=0;i<1000;++i)out[i]=uint8_t(i*7);return 1000;}
  out[0]=op;return 1;
}
static bool bannerUp=false;static unsigned banners=0;
static void pass(uint32_t ms=5) {
  clockMs+=ms;
  BleLink::handler=handler;
  BleLink::setLaunchesHidden(tournamentMode);
  if(BleLink::tick(clockMs,true,measuring))dirty=true;
  if(BleLink::bannerShown && !bannerUp)++banners;
  bannerUp=BleLink::bannerShown;
  BattlePassFeed::tick(clockMs);BattlePassFeed::tickButton(onPage,M5.BtnA.held);
}
static void run(uint32_t ms){for(uint32_t end=clockMs+ms;clockMs<end;)pass();}
static BLEServer &server(){return *BleLink::server;}
static BLECharacteristic *passWrite(){return server().find(BattlePass::WRITE);}
static BLECharacteristic *passNotify(){return server().find(BattlePass::NOTIFY);}
static void pull(float rpm){assert(practice.accept(practice.recent()?practice.recent()->number+1:1,true,rpm,clockMs) || practice.recent());BattlePassFeed::launched();}
static uint32_t latest(){return practice.recent()?practice.recent()->number:0;}
static Bytes firsts(size_t from=0){Bytes out;for(size_t i=from;i<air.size();++i)out.push_back(air[i].bytes.at(0));return out;}
// The latest launch (or the one `back` before it) in the list whose B0 is air[at].
static unsigned last(size_t at,unsigned back=0) {
  const unsigned slot=air.at(at+6).bytes[11]-1u-back;const Bytes &p=air.at(at+slot/8).bytes;return p[1+slot%8*2]|p[2+slot%8*2]<<8;
}
static void until(size_t packets){for(const uint32_t since=clockMs;air.size()<packets;){pass();assert(clockMs-since<1000);}}
static unsigned failures=0;
#define CHECK(ok,what) do{if(!(ok)){++failures;std::cerr<<"FAIL line "<<__LINE__<<": "<<what<<'\n';}}while(0)
static unsigned count(const Bytes &b,uint8_t v){return unsigned(std::count(b.begin(),b.end(),v));}
static const Bytes LIST{0xb0,0xb1,0xb2,0xb3,0xb4,0xb5,0xb6,0xb7,0x70,0x71,0x72,0x73};
static void idle(){server().drop();buffers=1000;meanwhile=nullptr;onPage=false;M5.BtnA.held=false;measuring=false;run(2500);assert(advertising && !BleLink::connected());air.clear();}
static void join(){server().connect();server().subscribe(passNotify(),true);}

// Two pulls together, and what the rival's frames were heard at in the first
// passes of this stick's loop; faded ones after that, until its window ends.
// True when they are in a battle.
static bool battle(std::vector<std::vector<int>> passes) {
  while(passes.size()<16)passes.push_back({-65});
  Battle::Session session;Battle::Book book;session.begin(0x11110001);
  Battle::LaunchFrame f;f.id=0x22220002;f.tag=0x2002;f.rpm=5980;
  const uint32_t began=clockMs-600;session.launch(clockMs,began,6420,0x1001,book);
  for(const auto &heard:passes) {
    clockMs+=400;BattleRadio::tick(clockMs,true,false,session,book,"");assert(FakeBle::scan);
    for(int rssi:heard) {
      clockMs+=30;f.age=uint16_t((clockMs-began)/10);const auto mine=session.frame(clockMs,book);if(mine.peer){f.peer=session.id();f.peerTag=session.tag();}
      uint8_t frame[Battle::LAUNCH_BYTES],data[Battle::ADVERTISEMENT_MAX];f.encode(frame);
      ble_gap_event e;e.type=BLE_GAP_EVENT_DISC;e.disc.length_data=uint8_t(Battle::advertisement(frame,sizeof(frame),data));e.disc.data=data;e.disc.rssi=int8_t(rssi);
      FakeBle::scan(&e,nullptr);
    }
    unsigned taken=0;for(BattleRadio::Heard h;BattleRadio::take(h);++taken){Battle::LaunchFrame g;assert(g.decode(h.bytes,h.length) && g.age==f.age && h.at==clockMs);session.heard(h.at,g,h.rssi,book);}
    assert(taken==1);  // the newest frame, once
    session.tick(clockMs);session.take();
  }
  const bool on=session.inBattle();BattleRadio::tick(clockMs,false,false,session,book,"");assert(!FakeBle::scan);return on;
}

// The app's sync, one step at a time; `cut` packets or writes in, the phone
// goes out of range. True when it got to the end.
static bool sync(unsigned cut) {
  unsigned at=0;
  const auto gone=[&]{if(at++!=cut)return false;server().drop();run(50);return true;};
  const auto wait=[&](size_t packets){  // until this many have come, cut in between
    for(size_t seen=air.size();air.size()<packets;) {
      const uint32_t since=clockMs;while(air.size()==seen){pass();assert(clockMs-since<1000);}
      seen=air.size();if(gone())return false;
    }
    return true;};
  server().connect();if(gone())return false;
  pass();server().subscribe(passNotify(),true);if(gone())return false;
  if(!wait(1))return false;
  assert(air[0].bytes[0]==BattlePass::STATUS);
  server().write(passWrite(),{BattlePass::ASK_STATUS});if(gone())return false;
  if(!wait(2))return false;
  server().write(passNotify(),{BattlePass::ASK_SHOTS});if(gone())return false;
  if(!wait(14))return false;
  assert(firsts(2)==LIST);
  server().write(passWrite(),{BattlePass::CLEAR});if(gone())return false;
  if(!wait(24))return false;
  const auto answer=firsts(14);
  assert(answer[0]==BattlePass::CLEARED && answer[1]==BattlePass::STATUS && Bytes(answer.begin()+2,answer.end())==Bytes(LIST.begin(),LIST.begin()+8));
  server().write(passWrite(),{BattlePass::POWER_OFF});
  run(BattlePass::POWER_OFF_MS+100);assert(!BleLink::connected() && air.size()==24);
  return true;
}

int main() {
  // The stack does not start: said, and nothing is built on it.
  initFails=true;FakeHeap::psram=true;
  clockMs=1000;run(1000);
  if(!BleLink::initFailed){std::cerr<<"a stack that did not start went unnoticed\n";return 1;}
  assert(!BleLink::started && !BleLink::connected());
  // As after the restart that tries again.
  initFails=false;BleLink::initFailed=false;BleLink::initTask(nullptr);
  assert(BleLink::started);run(2500);assert(advertising);
  for(unsigned i=0;i<20;++i)pull(5000+i);

  // The whole exchange, cut at every step, and then a whole one: nothing of
  // the cut one reaches the next phone, and nothing is confirmed that was not.
  unsigned steps=0;
  for(;;++steps) {
    idle();passConfirmed=0;
    const bool done=sync(steps);
    if(done)break;
    assert(!BleLink::connected());
    // Confirmed only once the app's clear has arrived.
    assert(passConfirmed==0 || passConfirmed==latest());
    idle();passConfirmed=0;assert(sync(1000) && passConfirmed==latest());
  }
  assert(steps==29);  // 2 to join, 3 writes, 24 packets

  // Out of buffers at every packet of the list, for a while: late, never holed.
  for(unsigned lack=0;lack<14;++lack) {
    idle();passConfirmed=0;join();run(200);air.clear();
    server().write(passWrite(),{BattlePass::ASK_SHOTS});buffers=lack;run(300);buffers=1000;run(300);
    assert(firsts()==LIST && !nullSends);
  }

  // The app writes in the middle of every send. The packet sent is the one
  // meant, and the write is heard.
  idle();join();run(200);air.clear();
  unsigned asked=0;
  meanwhile=[&]{if(asked<12){++asked;server().write(passNotify(),{0x61});}};
  server().write(passWrite(),{BattlePass::ASK_SHOTS});run(400);meanwhile=nullptr;
  assert(asked==12 && firsts()==LIST);
  for(const auto &p:air)assert(p.bytes.size()==BattlePass::BYTES);
  air.clear();bool once=false;
  meanwhile=[&]{if(!once){once=true;server().write(passNotify(),{BattlePass::ASK_STATUS});}};
  server().write(passWrite(),{BattlePass::ASK_SHOTS});run(400);meanwhile=nullptr;
  assert(air.size()==13 && count(firsts(),BattlePass::STATUS)==1);

  // Asked twice, and cleared, before the first answer has gone: every answer whole.
  idle();passConfirmed=0;join();run(200);air.clear();
  server().write(passWrite(),{BattlePass::ASK_SHOTS});pass(5);pass(5);
  server().write(passWrite(),{BattlePass::ASK_SHOTS});pass(5);
  server().write(passWrite(),{BattlePass::CLEAR});server().write(passWrite(),{BattlePass::POWER_OFF});run(900);
  {
    const auto got=firsts();
    assert(!BleLink::connected() && count(got,BattlePass::CLEARED)==1 && passConfirmed==latest());
    for(uint8_t k=0;k<8;++k)assert(count(got,uint8_t(0xb0+k))==count(got,0xb0));
    const auto clear=std::find(got.begin(),got.end(),BattlePass::CLEARED);
    assert(got.end()-clear>=10 && clear[1]==BattlePass::STATUS && Bytes(clear+2,clear+10)==Bytes(LIST.begin(),LIST.begin()+8));
  }

  // A clear is for the launches the app has: one pulled in the pass that hears
  // it is still to come. Also when the link is lost before its set has gone.
  for(bool cut:{false,true}) {
    idle();passConfirmed=0;join();run(200);server().write(passWrite(),{BattlePass::ASK_SHOTS});run(400);air.clear();
    const uint32_t had=latest();
    server().write(passWrite(),{BattlePass::CLEAR});pull(6200);
    // Cut before the clear is done, it did not happen, and they are listed again.
    if(cut){run(60);server().drop();run(100);}else run(600);
    CHECK(passConfirmed==(cut?0:had) && BattlePassFeed::waiting()==(cut?latest():1),"a clear took a launch the app had not been told");
    if(!cut)CHECK(passLastSync==std::min<uint32_t>(50,had),"the clear took the launches the app had");
    const uint32_t left=BattlePassFeed::waiting();
    idle();passLastSync=0;assert(sync(1000));CHECK(passConfirmed==latest() && passLastSync==left,"the next sync lists it, and clears it");
  }
  // The same for one pulled while the list it is not in was on its way.
  idle();passConfirmed=0;join();run(200);air.clear();
  {
    const uint32_t had=latest();
    server().write(passWrite(),{BattlePass::ASK_SHOTS});pass();pass();measuring=true;server().write(passWrite(),{BattlePass::CLEAR});run(30);pull(6300);measuring=false;run(900);
    CHECK(passConfirmed==had && BattlePassFeed::waiting()==1,"a clear written before the pull is not for it");
    CHECK(count(firsts(),BattlePass::CLEARED)==1 && count(firsts(),BattlePass::CURVE_END)==2 && last(air.size()-12)==6300,"and the app is told of it");
  }

  // An app that subscribes and clears at once, and a pull before the loop has
  // looked: the clear is for what was there as it subscribed. Cut before the
  // pull's own list is whole, the pull is still to come.
  idle();passConfirmed=0;pass();
  {
    const uint32_t had=latest();
    join();server().write(passWrite(),{BattlePass::CLEAR});pull(6250);
    for(const uint32_t since=clockMs;!passConfirmed && clockMs-since<1000;)pass();
    const bool whole=count(firsts(),0xb7)>0;server().drop();run(100);
    CHECK(!whole && passConfirmed==had && BattlePassFeed::waiting()==1,"a clear written before the pull confirmed it, and no app ever got it");
    if(BattlePassFeed::waiting()){idle();passLastSync=0;assert(sync(1000));CHECK(passConfirmed==latest() && passLastSync==1,"the next sync brings it");}
  }
  // The list in a clear's answer is a list like any other: once its last
  // packet has gone the app has what is in it, and may clear that too.
  idle();passConfirmed=0;join();run(200);air.clear();
  {
    const uint32_t had=latest();
    server().write(passWrite(),{BattlePass::ASK_SHOTS});until(4);  // no room for a launch's set behind it
    pull(6350);server().write(passWrite(),{BattlePass::CLEAR});
    for(const uint32_t since=clockMs;count(firsts(),0xb7)<2 && clockMs-since<1000;)pass();
    const auto got=firsts();const size_t answer=size_t(std::find(got.begin(),got.end(),BattlePass::CLEARED)-got.begin())+2;
    CHECK(passConfirmed==had && count(got,0xb7)==2 && last(answer)==6350,"the answer lists the pull");
    server().write(passWrite(),{BattlePass::CLEAR});run(900);
    CHECK(passConfirmed==latest() && !BattlePassFeed::waiting(),"a clear after it confirms the pull");
  }

  // A pull while a list is on its way, at each of its packets: the list is
  // finished, and then the launch is told, whole. The app never sees half a list.
  for(size_t sent=1;sent<12;++sent) {
    idle();passConfirmed=0;join();run(200);air.clear();server().write(passWrite(),{BattlePass::ASK_SHOTS});
    until(sent);
    measuring=true;run(100);pull(6400+sent);measuring=false;run(700);
    Bytes want=LIST;want.insert(want.end(),{BattlePass::STATUS,BattlePass::STATUS});want.insert(want.end(),LIST.begin(),LIST.end());
    CHECK(firsts()==want,"a pull cut the list on its way");
    if(firsts()==want)CHECK(air[12].bytes[3]==BattlePass::ATTACHED && air[13].bytes[3]==BattlePass::DETACHED && last(0)<6400+sent && last(14)==6400+sent,"the launch is in its own set");
  }
  // Two pulls before the first could be told: the latest set, with both in it.
  idle();passConfirmed=0;join();run(200);air.clear();server().write(passWrite(),{BattlePass::ASK_SHOTS});until(2);
  measuring=true;pull(6500);pull(6600);measuring=false;run(900);
  CHECK(air.size()==26 && last(14)==6600 && last(14,1)==6500,"the latest set has both");

  // Tournament hides RPM: what was on its way when it began stays here.
  for(bool launch:{false,true}) {
    idle();passConfirmed=0;join();run(200);air.clear();
    if(launch)pull(6700);else server().write(passWrite(),{BattlePass::ASK_SHOTS});
    until(3);
    const size_t seen=air.size();tournamentMode=true;run(500);
    CHECK(air.size()==seen,"launches kept going out in Tournament");
    pull(6800);server().write(passWrite(),{BattlePass::ASK_SHOTS});run(300);CHECK(air.size()==seen,"and none is told or listed there");
    tournamentMode=false;run(500);CHECK(air.size()==seen,"nor afterwards, unless asked");
    server().write(passWrite(),{BattlePass::ASK_SHOTS});run(300);CHECK(firsts(seen)==LIST,"asked, the list is whole");
  }

  // Registration: A held on the page, and let go while a list is on its way.
  // The last thing the app hears is that the button is up.
  idle();passConfirmed=0;join();run(200);air.clear();onPage=true;pass();
  M5.BtnA.held=true;pass();run(50);assert(air.size()==1 && air[0].bytes[3]==BattlePass::BUTTON);
  measuring=true;pull(6100);
  for(unsigned i=0;i<5;++i){M5.BtnA.held=!M5.BtnA.held;pass();}
  measuring=false;run(500);
  {
    const BLECharacteristic *c=passNotify();const Bytes *last=nullptr;
    for(const auto &p:air)if(p.handle==c->handle && p.bytes[0]==BattlePass::STATUS)last=&p.bytes;
    assert(last && last->at(3)!=BattlePass::BUTTON);
  }

  // Written and gone before the loop looked: the next phone is not answered for it.
  idle();join();run(200);air.clear();
  server().write(passWrite(),{BattlePass::ASK_SHOTS});server().write(passWrite(),{BattlePass::POWER_OFF});server().drop();
  run(2500);join();run(600);
  assert(BleLink::connected() && firsts()==Bytes{BattlePass::STATUS});
  // Subscribing is what starts it: without a subscription nothing is sent.
  idle();server().connect();server().write(passWrite(),{BattlePass::ASK_SHOTS});run(500);assert(air.empty());
  server().subscribe(passNotify(),true);run(50);assert(air.empty());run(100);assert(firsts()==Bytes{BattlePass::STATUS});
  // Nonsense is not a command.
  air.clear();for(const Bytes &junk:{Bytes{},Bytes{0x74,0x74},Bytes(300,0x75),Bytes{0x00},Bytes{0xff}})server().write(passWrite(),junk);
  run(300);assert(air.empty() && BleLink::connected());

  // A greeting asked for at a moment the loop's clock has not reached waits its time.
  {BattlePass::Requests r;r.subscribed(1003);assert(!r.takeStatus(1000) && !r.takeStatus(1102) && r.takeStatus(1103) && !r.takeStatus(1200));}

  // History that starts again (restored, or lost): the count goes on from it,
  // and does not drop to nothing when the new numbers reach the old ones.
  idle();practice=PracticeHistory();passConfirmed=5;settingsSave=SettingsSave();
  for(unsigned i=1;i<=8;++i){pull(5000);assert(BattlePassFeed::view().waiting==i && BattlePassFeed::shots().count==i);}
  assert(!passConfirmed && (settingsSave.pending()&SettingsSave::PassConfirmed));
  // One launch behind what was confirmed: the pull that takes that number again is a new one.
  for(uint32_t kept:{0u,1u,9u}) {
    idle();practice=PracticeHistory();for(uint32_t i=0;i<kept;++i)practice.accept(i+1,true,5000,clockMs);
    passConfirmed=kept+1;pull(5500);
    CHECK(BattlePassFeed::waiting()==kept+1 && BattlePassFeed::shots().count==kept+1,"the first pull after a restore is hidden");
    const uint32_t waited=BattlePassFeed::waiting();pull(5600);CHECK(BattlePassFeed::waiting()==waited+1,"and the count goes on");
  }

  // ---- The paired profile: a long reply, with the stack out of buffers at every frame.
  auto *events=server().find(BleLink::EVENTS),*reply=server().find(BleLink::REPLY),*command=server().find(BleLink::COMMAND);
  for(unsigned lack=0;lack<8;++lack) {
    idle();server().connect();server().secure();server().subscribe(events,true);server().subscribe(reply,true);pass();
    buffers=lack;server().write(command,{5,0,0,0,0});run(200);
    // A second command while the first is being answered is dropped, as documented; the first is answered whole.
    buffers=1000;run(300);
    Bytes whole;uint8_t seq=0;
    for(const auto &p:air) {
      assert(p.handle==reply->handle && p.bytes[0]==5 && p.bytes[1]==seq++ && p.bytes.size()<=mtu-3u);
      whole.insert(whole.end(),p.bytes.begin()+3,p.bytes.end());
      assert(bool(p.bytes[2]&BleLink::FLAG_LAST)==(whole.size()==1000));
    }
    assert(whole.size()==1000);for(unsigned i=0;i<1000;++i)assert(whole[i]==uint8_t(i*7));
    // A launch told while there is no buffer arrives when there is.
    air.clear();buffers=0;BleLink::publishLaunch(77,3,6400);pass();buffers=1000;run(50);
    assert(air.size()==1 && air[0].handle==events->handle && air[0].bytes.size()==13 && air[0].bytes[0]==1 && air[0].bytes[1]==77);
  }
  // One still waiting as Tournament begins stays here, like the Battle Pass's.
  idle();server().connect();server().secure();server().subscribe(events,true);pass();
  buffers=0;BleLink::publishLaunch(78,3,6500);pass();tournamentMode=true;buffers=1000;run(100);tournamentMode=false;run(100);
  CHECK(air.empty(),"a launch went out in Tournament");
  // Nor does the rest of a reply with launches in it: the phone is told it is
  // hidden, as it would be if it asked now, and can ask on. Also when the stack
  // has no buffer then, and before the first frame has gone. The power record
  // has no RPM, and is sent to its end.
  for(uint8_t op:{5,10})for(size_t sent:{0,1,3})for(bool lack:{false,true}) {
    idle();server().connect();server().secure();server().subscribe(reply,true);pass();
    if(!sent)buffers=0;
    server().write(command,{op,0,0,0,0});if(sent)until(sent);else pass();
    if(lack)buffers=0;
    tournamentMode=true;pass();run(50);buffers=1000;run(300);
    if(op==5) {
      CHECK(air.size()==sent+1,"launches kept going out in Tournament");
      CHECK(air.back().bytes==(Bytes{5,uint8_t(sent),BleLink::FLAG_ERROR|BleLink::FLAG_LAST,3}),"the reply ends as hidden");
    } else {
      size_t whole=0;for(const auto &p:air)whole+=p.bytes.size()-3;
      CHECK(whole==1000 && air.back().bytes[2]==BleLink::FLAG_LAST,"a reply without launches is whole");
    }
    air.clear();server().write(command,{2});run(100);CHECK(air.size()==1 && air[0].bytes==(Bytes{2,0,BleLink::FLAG_LAST,2}),"and the next command is answered");
    tournamentMode=false;
  }
  // Cut in the middle of a reply: the next phone gets its own answer and nothing else.
  idle();server().connect();server().secure();server().subscribe(reply,true);pass();server().write(command,{5});pass();pass();assert(air.size()==1);
  server().drop();run(2500);air.clear();
  server().connect();server().secure();server().subscribe(reply,true);run(100);assert(air.empty());
  server().write(command,{2});run(100);assert(air.size()==1 && air[0].bytes==(Bytes{2,0,BleLink::FLAG_LAST,2}));
  // Turned off with a command waiting and an answer half sent, as from a wipe on: neither goes out, and the link ends.
  idle();server().connect();server().secure();server().subscribe(reply,true);pass();server().write(command,{5});pass();assert(air.size()==1);
  handled=0;for(unsigned i=0;i<100;++i){server().write(command,{2});clockMs+=5;BleLink::tick(clockMs,false,false);}
  CHECK(air.size()==1 && !handled && !BleLink::connected(),"a phone was answered with Bluetooth off");
  // An unpaired phone is answered nothing, and told nothing.
  idle();handled=0;server().connect();server().subscribe(reply,true);server().subscribe(events,true);server().write(command,{2});run(100);
  BleLink::publishLaunch(78,3,6400);run(50);assert(air.empty() && !handled);

  // ---- Pairing with no phone known: by itself only on the Bluetooth page.
  const auto ask=[&]{ble_gap_event e;e.type=BLE_GAP_EVENT_PASSKEY_ACTION;e.passkey.params.action=BLE_SM_IOACT_NUMCMP;e.passkey.params.numcmp=123456;gapCallback(&e,&server());};
  uint32_t number=0;bool automatic=false;
  for(bool page:{false,true}) {
    idle();bonds=0;answered.clear();BleLink::setPairingPage(page);server().connect();ask();pass();
    assert(BleLink::comparison(number,automatic) && number==123456 && automatic==page);
    run(BlePairing::AUTO_ACCEPT_MS+500);
    assert(answered==(page?std::vector<int>{1}:std::vector<int>{}));
    if(!page){BleLink::answerComparison(true);assert(answered==std::vector<int>{1});}
  }
  idle();bonds=1;answered.clear();server().connect();ask();run(BlePairing::AUTO_ACCEPT_MS+500);assert(answered.empty() && BleLink::connected());
  run(BlePairing::CONFIRM_MS);assert(!BleLink::connected());

  // The request comes in on the other core just after the loop read its clock.
  for(int known:{0,1}) {
    idle();bonds=known;answered.clear();BleLink::setPairingPage(true);server().connect();pass();
    const uint32_t read=clockMs;clockMs+=2;ask();BleLink::tick(read,true,false);
    if(!BleLink::connected() || !BleLink::comparison(number,automatic) || !answered.empty()){std::cerr<<"a new request timed out in its first millisecond\n";return 1;}
    run(1000);assert(BleLink::comparison(number,automatic) && number==123456 && answered.empty());
  }
  BleLink::setPairingPage(false);

  // A battle's frames: one heard well and one that faded behind it, both
  // before the loop looked. The rival was near; which came last does not matter.
  idle();
  CHECK(battle({{-43}}),"near enough once is near");
  CHECK(battle({{-43,-65}}),"a faded frame hid that the rival was near");
  CHECK(battle({{-65,-43}}),"in either order");
  CHECK(!battle({{-65,-64},{-65,-60}}),"a stick across the stadium stays out");
  {
    // Another launch, or another stick, does not take the strength of the one before it.
    Battle::LaunchFrame f;f.id=0x22220002;f.tag=0x2002;f.rpm=5980;uint8_t b[Battle::LAUNCH_BYTES];
    f.encode(b);BattleRadio::push(b,sizeof(b),-43,1);f.tag=0x2003;f.encode(b);BattleRadio::push(b,sizeof(b),-70,2);
    f.id=0x33330003;f.encode(b);BattleRadio::push(b,sizeof(b),-71,3);
    BattleRadio::Heard h;assert(BattleRadio::take(h) && h.rssi==-70 && BattleRadio::take(h) && h.rssi==-71 && !BattleRadio::take(h));
  }
  idle();

  // A phone that joins and leaves every three seconds: the notice does not keep covering the screen.
  idle();run(20000);banners=0;
  for(unsigned i=0;i<20;++i){server().connect();run(700);server().drop();run(2300);}
  assert(banners>=1 && banners<=7);
  if(failures){std::cerr<<failures<<" failed\n";return 1;}
  std::cout<<"PASS: the Beyblade X exchange cut at each of its "<<steps<<" steps, short of buffers at every packet and written to in the middle of every send; replies whole; pairing by itself only on the Bluetooth page\n";
}
'''
HEADERS = ['Arduino.h', 'BLEDevice.h', 'BLEServer.h', 'esp_mac.h', 'esp_random.h', 'host/ble_hs.h', 'host/ble_store.h', 'host/util/util.h',
           'services/gap/ble_svc_gap.h']
with tempfile.TemporaryDirectory(prefix='launchlab-ble-link-') as directory:
    directory = Path(directory)
    for name in HEADERS:
        header = directory / 'sdk' / name
        header.parent.mkdir(parents=True, exist_ok=True)
        header.write_text('#pragma once\n#include "ble_stack_fake.h"\n')
    cpp, exe = directory / 'test.cpp', directory / 'test'
    cpp.write_text(code)
    subprocess.run([os.environ.get('CXX', 'c++'), '-std=c++17', '-O1', '-g', '-fsanitize=address,undefined', '-fno-omit-frame-pointer',
                    f'-I{directory / "sdk"}', f'-I{root / "tests/fakes"}', f'-I{root / "LaunchLabMini"}', str(cpp), '-o', str(exe)], check=True)
    # The library's objects live as long as the device: not leaks.
    subprocess.run([str(exe)], check=True, env={**os.environ, 'ASAN_OPTIONS': 'detect_leaks=0'})
