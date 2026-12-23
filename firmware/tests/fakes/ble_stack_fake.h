#pragma once
// Stand-in for the Arduino BLE library and the NimBLE calls ble_link.h makes,
// for check_ble_link: one phone, one link, and an air a test can fill, cut or
// interleave. Every header ble_link.h asks the device's SDK for is this file
// (the harness makes the names). What it keeps from the real ones: a
// characteristic has one value, which an app's write replaces before onWrite;
// notify() sends whatever that value is by then; a send needs a buffer and is
// refused without one; the subscription ends before the disconnect.
#include <algorithm>
#include <cstdarg>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <functional>
#include <string>
#include <vector>
#include "esp_heap_caps.h"

struct String:std::string {using std::string::string;String(const std::string &s):std::string(s){}String(){}};
using portMUX_TYPE=int;
#define portMUX_INITIALIZER_UNLOCKED 0
#define portENTER_CRITICAL(m) (void)(m)
#define portEXIT_CRITICAL(m) (void)(m)
inline constexpr int top_center=1;  // drawIcon()'s, never drawn here
inline uint32_t clockMs=0;
inline uint32_t millis(){return clockMs;}
struct SerialPort {
  std::string all;
  __attribute__((format(printf,2,3))) int printf(const char *f,...) {
    char b[1024];va_list a;va_start(a,f);const int n=vsnprintf(b,sizeof(b),f,a);va_end(a);all+=b;return n;
  }
  void println(const char *s){all+=s;all+='\n';}
};
inline SerialPort Serial;
inline constexpr int pdPASS=1;
inline bool taskFails=false;
inline int xTaskCreatePinnedToCore(void (*run)(void *),const char *,uint32_t,void *arg,int,void *,int){if(taskFails)return 0;run(arg);return pdPASS;}
inline void vTaskDelete(void *){}
inline size_t heap_caps_get_free_size(unsigned){return 100000;}
inline constexpr int ESP_MAC_BT=2;
inline int esp_read_mac(uint8_t *mac,int){for(unsigned i=0;i<6;++i)mac[i]=uint8_t(0xa0+i);return 0;}

// ---- NimBLE
struct ble_addr_t {uint8_t val[6]={};};
struct ble_gap_sec_state {unsigned encrypted=0,authenticated=0,bonded=0;};
struct ble_gap_conn_desc {uint16_t conn_handle=0;ble_addr_t peer_id_addr;ble_gap_sec_state sec_state;};
struct ble_gap_event {
  int type=0;struct {struct {int action=0;uint32_t numcmp=0;}params;}passkey;
  struct {const uint8_t *data=nullptr;uint8_t length_data=0;int8_t rssi=0;}disc;
};
inline constexpr int BLE_GAP_EVENT_PASSKEY_ACTION=1,BLE_SM_IOACT_NUMCMP=4,BLE_HS_IO_DISPLAY_YESNO=1,BLE_SM_PAIR_KEY_DIST_ENC=1,BLE_SM_PAIR_KEY_DIST_ID=2;
inline constexpr int BLE_HS_ENOMEM=6,BLE_HS_ENOTCONN=7;
inline constexpr int BLE_STORE_OBJ_TYPE_OUR_SEC=1,BLE_STORE_OBJ_TYPE_PEER_SEC=2;
struct ble_store_value_sec {uint8_t bytes[80]={};};
union ble_store_value {ble_store_value_sec sec;ble_store_value(){} };
union ble_store_key {int any;};
using ble_store_write_fn=int(int,const ble_store_value *);
using ble_store_delete_fn=int(int,const ble_store_key *);
struct ble_sm_io {int action=0;int numcmp_accept=0;};
struct {int sm_io_cap,sm_bonding,sm_mitm,sm_sc,sm_sc_only,sm_our_key_dist,sm_their_key_dist;ble_store_write_fn *store_write_cb;ble_store_delete_fn *store_delete_cb;} inline ble_hs_cfg;
namespace FakeBle {
struct Packet {uint16_t handle;std::vector<uint8_t> bytes;};
inline std::vector<Packet> air;          // everything sent, in order
inline unsigned buffers=1000;            // sends the stack still has a buffer for
inline bool initFails=false,advertising=false;
inline int bonds=0;
inline std::vector<int> answered;        // numeric comparisons: 1 accepted, 0 refused
inline std::function<void()> meanwhile;  // the host task's turn, inside the library's notify()
inline uint16_t mtu=185;
inline unsigned nullSends=0;             // a NULL buffer makes the real stack read the attribute instead
}
inline int ble_store_util_count(int,int *out){*out=FakeBle::bonds;return 0;}
inline int ble_store_util_delete_peer(const ble_addr_t *){return 0;}
inline int ble_store_clear(){FakeBle::bonds=0;return 0;}
inline int ble_store_iterate(int,int (*)(int,ble_store_value *,void *),void *){return 0;}
inline int ble_store_write_our_sec(const ble_store_value_sec *){return 0;}
inline int ble_store_write_peer_sec(const ble_store_value_sec *){return 0;}
inline int ble_sm_inject_io(uint16_t,ble_sm_io *io){FakeBle::answered.push_back(io->numcmp_accept);return 0;}
inline bool ble_gap_adv_active(){return FakeBle::advertising;}
// The advertisement as battle_radio.h drives it, and the scan: a test hears frames through its callback.
inline constexpr int BLE_GAP_EVENT_DISC=7,BLE_GAP_CONN_MODE_NON=0,BLE_GAP_DISC_MODE_NON=0,BLE_OWN_ADDR_PUBLIC=0,BLE_HS_FOREVER=0x7fffffff;
struct ble_gap_adv_params {int conn_mode=0,disc_mode=0;uint16_t itvl_min=0,itvl_max=0;};
struct ble_gap_disc_params {uint16_t itvl=0,window=0;int passive=0,filter_duplicates=0;};
namespace FakeBle {inline int (*scan)(ble_gap_event *,void *)=nullptr;}
inline bool ble_hs_synced(){return true;}
inline int ble_gap_adv_stop(){FakeBle::advertising=false;return 0;}
inline int ble_gap_adv_set_data(const uint8_t *,int){return 0;}
inline int ble_gap_adv_start(int,const ble_addr_t *,int32_t,const ble_gap_adv_params *,int (*)(ble_gap_event *,void *),void *){FakeBle::advertising=true;return 0;}
inline bool ble_gap_disc_active(){return FakeBle::scan;}
inline int ble_gap_disc_cancel(){FakeBle::scan=nullptr;return 0;}
inline int ble_gap_disc(int,int32_t,const ble_gap_disc_params *,int (*cb)(ble_gap_event *,void *),void *){FakeBle::scan=cb;return 0;}
struct os_mbuf {std::vector<uint8_t> bytes;};
inline os_mbuf *ble_hs_mbuf_from_flat(const void *data,uint16_t n) {
  if(!FakeBle::buffers)return nullptr;
  --FakeBle::buffers;const auto *p=static_cast<const uint8_t *>(data);return new os_mbuf{{p,p+n}};
}

// ---- The library
class BLECharacteristic;class BLEServer;
struct BLECharacteristicCallbacks {
  virtual ~BLECharacteristicCallbacks()=default;
  virtual void onWrite(BLECharacteristic *){}
  virtual void onWrite(BLECharacteristic *c,ble_gap_conn_desc *){onWrite(c);}
  virtual void onSubscribe(BLECharacteristic *,ble_gap_conn_desc *,uint16_t){}
};
struct BLEServerCallbacks {
  virtual ~BLEServerCallbacks()=default;
  virtual void onConnect(BLEServer *){}
  virtual void onConnect(BLEServer *,ble_gap_conn_desc *){}
  virtual void onDisconnect(BLEServer *){}
  virtual void onAuthenticationComplete(ble_gap_conn_desc *){}
};
class BLECharacteristic {
public:
  static constexpr uint32_t PROPERTY_READ=1,PROPERTY_WRITE=2,PROPERTY_NOTIFY=4,PROPERTY_WRITE_NR=8,PROPERTY_READ_ENC=16,PROPERTY_READ_AUTHEN=32,PROPERTY_WRITE_ENC=64,PROPERTY_WRITE_AUTHEN=128;
  std::string uuid;uint16_t handle=0;bool subscribed=false;std::string value;BLECharacteristicCallbacks *callbacks=nullptr;
  void setCallbacks(BLECharacteristicCallbacks *c){callbacks=c;}
  void setValue(uint8_t *p,size_t n){value.assign(reinterpret_cast<char *>(p),n);}
  String getValue()const{return String(value);}
  uint16_t getHandle()const{return handle;}
  void notify(bool=true) {
    if(FakeBle::meanwhile)FakeBle::meanwhile();
    if(!subscribed || !FakeBle::buffers)return;
    --FakeBle::buffers;FakeBle::air.push_back({handle,{value.begin(),value.end()}});
  }
};
struct BLEService {
  std::vector<BLECharacteristic *> *all;
  BLECharacteristic *createCharacteristic(const char *uuid,uint32_t){auto *c=new BLECharacteristic;c->uuid=uuid;c->handle=uint16_t(10+3*all->size());all->push_back(c);return c;}
  void start(){}
};
class BLEServer {
public:
  std::vector<BLECharacteristic *> all;BLEServerCallbacks *callbacks=nullptr;ble_gap_conn_desc link;bool up=false;unsigned disconnectsAsked=0;
  void setCallbacks(BLEServerCallbacks *c){callbacks=c;}
  BLEService *createService(const char *){return new BLEService{&all};}
  uint16_t getConnId()const{return link.conn_handle;}
  uint16_t getPeerMTU(uint16_t)const{return up?FakeBle::mtu:0;}
  void disconnect(uint16_t){++disconnectsAsked;drop();}
  // The phone's side.
  void connect(){up=true;FakeBle::advertising=false;++link.conn_handle;link.sec_state={};callbacks->onConnect(this);callbacks->onConnect(this,&link);}
  void drop() {
    if(!up)return;
    for(auto *c:all)if(c->subscribed)subscribe(c,false);
    up=false;callbacks->onDisconnect(this);
  }
  void subscribe(BLECharacteristic *c,bool on){c->subscribed=on;if(c->callbacks)c->callbacks->onSubscribe(c,&link,on);}
  void write(BLECharacteristic *c,std::vector<uint8_t> bytes) {
    if(!up)return;
    c->value.assign(bytes.begin(),bytes.end());if(c->callbacks)c->callbacks->onWrite(c,&link);
  }
  void secure(){link.sec_state={1,1,1};callbacks->onAuthenticationComplete(&link);}
  BLECharacteristic *find(const char *uuid){for(auto *c:all)if(c->uuid==uuid)return c;return nullptr;}
private:
  static int handleGATTServerEvent(ble_gap_event *,void *){return 0;}
  template<int(*H)(ble_gap_event *,void *)> friend struct ExposeForTest;
};
struct BLEAdvertising {void addServiceUUID(const char *){}void setMinInterval(uint16_t){}void setMaxInterval(uint16_t){}void setScanResponse(bool){}bool start(){return FakeBle::advertising=true;}void stop(){FakeBle::advertising=false;}};
struct BLEDevice {
  static inline bool ready=false;static inline BLEServer *owner=nullptr;static inline BLEAdvertising ad;
  static void init(const char *){ready=!FakeBle::initFails;}
  static bool getInitialized(){return ready;}
  static int setMTU(uint16_t){return 0;}
  static BLEServer *createServer(){if(!ready){std::fprintf(stderr,"a server on a stack that never started\n");std::abort();}return owner=new BLEServer;}
  static BLEAdvertising *getAdvertising(){return &ad;}
};
inline int (*gapCallback)(ble_gap_event *,void *)=nullptr;
inline int ble_gap_set_event_cb(uint16_t,int (*cb)(ble_gap_event *,void *),void *){gapCallback=cb;return 0;}
// Takes the buffer whatever happens, as the real one does.
inline int ble_gatts_notify_custom(uint16_t conn,uint16_t handle,os_mbuf *om) {
  if(!om){++FakeBle::nullSends;return 0;}
  if(FakeBle::meanwhile)FakeBle::meanwhile();
  const bool up=BLEDevice::owner && BLEDevice::owner->up && conn==BLEDevice::owner->link.conn_handle;
  if(up)FakeBle::air.push_back({handle,om->bytes});
  delete om;return up?0:BLE_HS_ENOTCONN;
}
