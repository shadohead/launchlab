#pragma once
#include "esp_adc/adc_continuous.h"
#include "esp_clk_tree.h"
#include "hal/adc_ll.h"
#include "esp_timer.h"
#include "driver/gpio.h"
#include "soc/soc_caps.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "freertos/queue.h"
#include <atomic>
#include <cstring>
#include "sensor_profile.h"
#include "rpm_estimator.h"
#include "sample_ring.h"
#include "history_checkpoint.h"
#include "adc_clock.h"
#if LAUNCHLAB_HIL
#include "hil_optical.h"
#endif

// All ADC API calls, detector state and recorder writes have ONE owner on core
// 0. M5Unified, drawing, USB and Preferences stay on the Arduino/UI core. No
// sample-by-sample logging, cross-core detector reads, or ADC calls from UI.
class StickS3Acquisition {
public:
  static constexpr uint32_t SAMPLE_HZ=AnalogTachometer::SAMPLE_HZ;
  static constexpr uint32_t RING_SAMPLES=SAMPLE_HZ*60;
  // DMA frames of 1023 samples: the driver's five-frame ring holds about
  // 100 ms, so a flash erase or program on the UI core (14-30 ms with the
  // cache off, which holds back the DMA interrupt) loses nothing (83201,
  // 2026-10-21). With 1 KB frames a 20 ms stall lapped the 25 ms ring and the
  // DMA stopped without an overflow event.
  static constexpr uint32_t FRAME_BYTES=4092;
  // No frame for this long while sampling: the DMA stopped; restart it.
  static constexpr int64_t SILENCE_US=250000;
  enum class Action:uint8_t { Pin, Suspend, Resume, Reset, CheckpointBegin, CheckpointEnd, ShutdownBegin, IdleCheckpointBegin, Estimator, HistoryIdleCheckpointBegin, SensorProfile, IdlePause, IdleResume, Retime, ShutdownForce };
  struct Snapshot {
    AnalogTachometer::Phase phase=AnalogTachometer::Phase::Settling;
    AnalogTachometer::End ended=AnalogTachometer::End::None;
    bool ready=false,suspended=false,enabled=true,valid=false,signalFault=false;
    bool opticalIdle=false;
    bool resting=false;
    uint8_t pin=1;
    esp_err_t error=ESP_OK;
    uint64_t samples=0,detectorUs=0,ringFirst=0;
    uint64_t burstStartHostUs=0,burstEndHostUs=0;
    // The detector's strong turns so far (AnalogTachometer::strongTurns).
    uint32_t strongTurns=0;
    uint32_t ringCount=0,revision=0,launches=0,revolutions=0,edges=0;
    uint32_t weak=0,slow=0,shape=0,inconsistent=0,rearmExtensions=0,rearmMs=0;
    uint32_t singlePeakUpdates=0,singlePeakRejected=0;
    uint32_t last=0,minimum=0,maximum=0,overflows=0,readErrors=0,invalidFrames=0;
    uint32_t lostEvents=0,maxBatchUs=0,maxReadGapUs=0,stackFree=0,stalls=0,retimes=0;
    float mean=0,rate=0,processingPercent=0,resultRpm=0,peakRpm=0;
    float sustainedPeakRpm=0,singlePeakRpm=0;
    RpmEstimator::Mode estimator=RpmEstimator::DEFAULT_MODE;
    StickS3SensorProfile::Mode sensorProfile=StickS3SensorProfile::DEFAULT_MODE;
    float candidateRpm=0,noise=0,amplitude=0,startNoise=0,contrast=0,hysteresis=0;
    // The start floor in force and the last launch's weakest start mark
    // (StartMarkReference), and the windows the floor held back.
    float startFloor=0,startMark=0;uint32_t soundHeld=0;
    // Min RPM (Settings): the floor in force (0: none), the results it kept
    // from being published since boot, and the last of them.
    float minRpm=0,belowMinRpm=0;uint32_t belowMin=0;
    // The latest burst was such a result (0.21.1): the screen says so while
    // the detector rearms after it, instead of REARM.
    bool belowMinLatest=false;
    // The latest burst began with String wear check open: its result is the
    // string's, whatever page is open when the UI takes its event.
    bool wearCheck=false;
    const char *stateName() const {
      if(suspended)return resting?"RESTING":"EXPORT";
      if(!ready)return "ADC ERROR";
      if(signalFault)return "CHECK SENSOR";
      switch(phase){case AnalogTachometer::Phase::Paused:return "PAUSED";
        case AnalogTachometer::Phase::Settling:return "STARTING";
        case AnalogTachometer::Phase::Ready:return "READY";
        case AnalogTachometer::Phase::Launch:return "MEASURING";default:return "REARM";}
    }
    // The status line on screen. Through 0.21.0 a pull Min RPM kept back
    // showed REARM and then READY with the earlier result, as if the unit had
    // not seen it. USB lines keep stateName().
    bool tooSlow() const {
      return belowMinLatest && ready && !suspended && !signalFault && phase==AnalogTachometer::Phase::Hold;
    }
    const char *statusName() const {return tooSlow()?"TOO SLOW":stateName();}
    const char *endName() const {
      switch(ended){case AnalogTachometer::End::Slowdown:return "slowdown";
        case AnalogTachometer::End::Gap:return "gap";
        case AnalogTachometer::End::Signal:return "signal_fault";
        case AnalogTachometer::End::DataLoss:return "data_loss";
        case AnalogTachometer::End::Cancel:return "cancelled";default:return "none";}
    }
  };
  bool begin(uint8_t pin,RpmEstimator::Mode estimator=RpmEstimator::DEFAULT_MODE,
             StickS3SensorProfile::Mode profile=StickS3SensorProfile::DEFAULT_MODE) {
    if(!StickS3SensorProfile::valid(uint8_t(profile)))return false;
    pin_=pin;estimator_=estimator;sensorProfile_=profile;
    storage_=static_cast<uint16_t *>(heap_caps_malloc(RING_SAMPLES*sizeof(uint16_t),MALLOC_CAP_SPIRAM|MALLOC_CAP_8BIT));
    ring_=SampleRing(storage_,RING_SAMPLES);
    commands_=xQueueCreate(4,sizeof(Command));
    replies_=xQueueCreate(4,sizeof(Reply));
    events_=xQueueCreate(16,sizeof(Snapshot));
    if(!commands_ || !replies_ || !events_)return false;
#if LAUNCHLAB_HIL
    if(Hil::skipOwner==Hil::SKIP_OWNER){Hil::skipOwner=0;return false;}
#endif
    return xTaskCreatePinnedToCore(taskEntry,"optical",8192,this,3,&task_,0)==pdPASS;
  }
  // Called before each request is sent (returning false vetoes it: nothing is
  // enqueued and no completion follows) and after its reply or failure.
  using RequestHook=bool(*)(Action action,bool done,bool ok);
  void setRequestHook(RequestHook hook){hook_=hook;}
  // From the UI loop: the marks a launch must start on while a sound plays
  // (0: the profile's own floor). The optical task applies it before each batch.
  void setStartFloor(float floor){uint32_t bits;std::memcpy(&bits,&floor,4);startFloor_.store(bits,std::memory_order_relaxed);}
  // From the UI loop: Min RPM (0.21.0), the slowest result published (0:
  // every result). The detector measures every burst as before; a valid
  // result reading slower, as the estimator selects it, is never published:
  // the snapshot's revision and launch count skip it and it keeps showing
  // the result before it, so no record, best, recap, phone or battle ever
  // sees it. One optical channel cannot tell a pull from the string fed back
  // into the launcher (owner captures, 2026-10-27: retractions measured
  // 3,515-3,991 rpm), so a pull slower than the floor goes the same way.
  // Requests carry the published launch count, as the snapshot gives it.
  // WEAR_CHECK: String wear check is open, every result is the string's. A
  // burst goes by what was set as its first turn began: the page can open or
  // close before the burst is confirmed, has ended or its event is taken,
  // which made a retraction a launch and lost a pull (1.0.0).
  static constexpr float WEAR_CHECK=-1;
  void setLaunchFloor(float rpm){uint32_t bits;std::memcpy(&bits,&rpm,4);launchFloor_.store(bits,std::memory_order_relaxed);}
  bool request(Action action,uint32_t value=0) {
    if(hook_ && !hook_(action,false,false))return false;
    const bool ok=send(action,value);
    if(hook_)hook_(action,true,ok);
    return ok;
  }
  Snapshot snapshot() {
    portENTER_CRITICAL(&snapshotMux_);Snapshot copy=snapshot_;portEXIT_CRITICAL(&snapshotMux_);return copy;
  }
  bool takeEvent(Snapshot &event){return events_ && xQueueReceive(events_,&event,0)==pdTRUE;}
  // The last valid launch's RPM curve, when `revision` is that launch's
  // result (an event's Snapshot::revision). Kept apart from the snapshot,
  // which every event copies.
  bool curve(uint32_t revision,AnalogTachometer::Curve &out) {
    portENTER_CRITICAL(&curveMux_);const bool match=curveRevision_==revision;if(match)out=curve_;portEXIT_CRITICAL(&curveMux_);
    return match;
  }
  const uint16_t *storage() const{return storage_;}
  // Recorder markers describe the first acquired batch consumed after each UI
  // boundary (one DMA frame, about 20 ms resolution). They do not invoke the Waveshare's
  // empirically measured 2.5-14 ms electrical blanking on a different board.
  void displayBoundary(bool start) {
    portENTER_CRITICAL(&marksMux_);pendingMarks_|=start?0x8000:0x4000;portEXIT_CRITICAL(&marksMux_);
  }
private:
  RequestHook hook_=nullptr;
  bool send(Action action,uint32_t value) {
    // Only this task can start DMA. Its absence already satisfies a shutdown stop.
    if(!task_)return action==Action::ShutdownBegin || action==Action::ShutdownForce;
    const Command command{action,value,++requestId_};
    if(xQueueSend(commands_,&command,pdMS_TO_TICKS(100))!=pdTRUE)return false;
    const TickType_t started=xTaskGetTickCount(),timeout=pdMS_TO_TICKS(2000);
    Reply reply{};
    while(xTaskGetTickCount()-started<timeout) {
      if(xQueueReceive(replies_,&reply,pdMS_TO_TICKS(20))==pdTRUE && reply.id==command.id)return reply.ok;
    }
    return false;
  }
  struct Command {Action action;uint32_t value;uint32_t id;};
  struct Reply {uint32_t id;bool ok;};
  uint16_t *storage_=nullptr;
  SampleRing ring_{nullptr,0};
  AnalogTachometer detector_;
  std::atomic<uint32_t> startFloor_{0},launchFloor_{0};
  // The floor in force, the one before it and the detector's time of the
  // change, and the floor the latest burst began under.
  float floor_=0,floorBefore_=0,burstFloor_=0;uint64_t floorSince_=0;
  // Min RPM: results judged so far (by the detector's revision), how many it
  // kept back, whether the detector's latest result is one of them, and the
  // last launch's result fields, which the snapshot shows meanwhile.
  uint32_t judgedRevision_=0,hidden_=0;bool hidingLatest_=false;float hiddenRpm_=0;
  struct Shown {
    bool valid=false;AnalogTachometer::End ended=AnalogTachometer::End::None;uint32_t revolutions=0;
    float resultRpm=0,peakRpm=0,sustainedPeakRpm=0,singlePeakRpm=0,amplitude=0,startNoise=0,startMark=0;
    uint64_t burstStartHostUs=0,burstEndHostUs=0;
    void take(const Snapshot &s) {
      valid=s.valid;ended=s.ended;revolutions=s.revolutions;resultRpm=s.resultRpm;peakRpm=s.peakRpm;
      sustainedPeakRpm=s.sustainedPeakRpm;singlePeakRpm=s.singlePeakRpm;amplitude=s.amplitude;
      startNoise=s.startNoise;startMark=s.startMark;burstStartHostUs=s.burstStartHostUs;burstEndHostUs=s.burstEndHostUs;
    }
    void give(Snapshot &s)const {
      s.valid=valid;s.ended=ended;s.revolutions=revolutions;s.resultRpm=resultRpm;s.peakRpm=peakRpm;
      s.sustainedPeakRpm=sustainedPeakRpm;s.singlePeakRpm=singlePeakRpm;s.amplitude=amplitude;
      s.startNoise=startNoise;s.startMark=startMark;s.burstStartHostUs=burstStartHostUs;s.burstEndHostUs=burstEndHostUs;
    }
  } shown_;
  float launchFloor()const {
    const uint32_t bits=launchFloor_.load(std::memory_order_relaxed);float rpm;std::memcpy(&rpm,&bits,4);return rpm;
  }
  // Each result once, as the detector publishes it: a valid one slower than
  // the floor is kept back. Anything else (a measured pull, a cleared or lost
  // result) is published and ends the hiding.
  void judge() {
    if(detector_.resultRevision==judgedRevision_)return;
    judgedRevision_=detector_.resultRevision;
    const float rpm=RpmEstimator::select(estimator_,detector_.sustainedPeakRpm,detector_.singlePeakRpm);
    hidingLatest_=detector_.resultValid && rpm>0 && rpm<burstFloor_;
    if(hidingLatest_){++hidden_;hiddenRpm_=rpm;}
  }
  // The detector's count for a launch count the UI read from a snapshot.
  uint32_t detectorLaunches(uint32_t published)const{return published+hidden_;}
  RpmEstimator::Mode estimator_=RpmEstimator::DEFAULT_MODE;
  StickS3SensorProfile::Mode sensorProfile_=StickS3SensorProfile::DEFAULT_MODE;
  adc_continuous_handle_t adc_=nullptr;
  QueueHandle_t commands_=nullptr,replies_=nullptr,events_=nullptr;
  TaskHandle_t task_=nullptr;
  portMUX_TYPE snapshotMux_=portMUX_INITIALIZER_UNLOCKED;
  portMUX_TYPE overflowMux_=portMUX_INITIALIZER_UNLOCKED;
  portMUX_TYPE marksMux_=portMUX_INITIALIZER_UNLOCKED;
  portMUX_TYPE curveMux_=portMUX_INITIALIZER_UNLOCKED;
  AnalogTachometer::Curve curve_;uint32_t curveRevision_=0;
  Snapshot snapshot_;
  uint32_t requestId_=0,overflows_=0,seenOverflows_=0,readErrors_=0,invalidFrames_=0,lostEvents_=0,stalls_=0,retimes_=0;
  alignas(4) uint8_t frame_[FRAME_BYTES]={};
#if LAUNCHLAB_HIL
  uint16_t hilValues_[FRAME_BYTES/SOC_ADC_DIGI_RESULT_BYTES]={};
#endif
  uint16_t pendingMarks_=0;
  uint8_t pin_=1,channel_=0;
  bool ready_=false,suspended_=false,idlePaused_=false;
  bool checkpoint_=false;
  HistoryCheckpoint checkpointResult_;
  esp_err_t error_=ESP_OK;
  uint64_t samples_=0,sum_=0;
  uint64_t burstStartHostUs_=0,burstEndHostUs_=0;
  // The result revision burstEndHostUs_ ended. Any other revision (a burst
  // lost to a sample gap, USB R or a forced stop, a sensor fault, a cleared
  // result) has no burst end: its events carry 0, never the last pull's end.
  uint32_t burstEndRevision_=0;
  uint32_t count_=0,minimum_=4095,maximum_=0,last_=0,maxBatchUs_=0,maxReadGapUs_=0;
  int64_t windowStart_=0,lastRead_=0,lastPublish_=0,retryAt_=0,checkpointAt_=0;
  int64_t dmaEndUs_=0,nextStackScan_=0;
  uint32_t unreadBytes_=0;
  uint32_t stackFree_=0;
  uint64_t processingUs_=0;
  float mean_=0,rate_=0,processingPercent_=0;
  uint32_t displayMin_=0,displayMax_=0,previousRevision_=0;
  AnalogTachometer::Phase previousPhase_=AnalogTachometer::Phase::Paused;
  bool previousFault_=false;
  // Changes the event queue could not take, oldest first. The UI records a
  // launch only from these events, and a full queue can last past the next
  // burst's start, when the live snapshot no longer holds the result. When
  // the buffer is full, a change whose result the next one repeats (same
  // revision and validity: phase only) gives way first, then one without a
  // result.
  static constexpr unsigned HELD_EVENTS=4;
  Snapshot held_[HELD_EVENTS];unsigned heldCount_=0;
  void sendHeld() {
    unsigned sent=0;
    while(sent<heldCount_ && xQueueSend(events_,&held_[sent],0)==pdTRUE)++sent;
    if(sent){std::copy(held_+sent,held_+heldCount_,held_);heldCount_-=sent;}
  }
  void hold(const Snapshot &s) {
    ++lostEvents_;
    if(heldCount_<HELD_EVENTS){held_[heldCount_++]=s;return;}
    unsigned drop=HELD_EVENTS;
    for(unsigned i=0;i<HELD_EVENTS && drop==HELD_EVENTS;++i) {
      const Snapshot &next=i+1<HELD_EVENTS?held_[i+1]:s;
      if(held_[i].revision==next.revision && held_[i].valid==next.valid)drop=i;
    }
    for(unsigned i=0;i<HELD_EVENTS && drop==HELD_EVENTS;++i)if(!held_[i].valid)drop=i;
    if(drop==HELD_EVENTS)drop=HELD_EVENTS-1;
    std::copy(held_+drop+1,held_+HELD_EVENTS,held_+drop);held_[HELD_EVENTS-1]=s;
  }
  static void taskEntry(void *self){static_cast<StickS3Acquisition *>(self)->run();}
  static bool IRAM_ATTR frameDone(adc_continuous_handle_t,const adc_continuous_evt_data_t *frame,void *self) {
    auto &owner=*static_cast<StickS3Acquisition *>(self);
    portENTER_CRITICAL_ISR(&owner.overflowMux_);
    owner.dmaEndUs_=esp_timer_get_time();owner.unreadBytes_+=frame->size;
    portEXIT_CRITICAL_ISR(&owner.overflowMux_);return false;
  }
  int64_t readEnd(uint32_t bytes) {
    // Subtract the conversions still queued behind this read from the DMA clock.
    portENTER_CRITICAL(&overflowMux_);
    unreadBytes_-=bytes;const auto us=dmaEndUs_;const auto queued=unreadBytes_;
    portEXIT_CRITICAL(&overflowMux_);
    return us-int64_t(queued/SOC_ADC_DIGI_RESULT_BYTES)*(1000000/SAMPLE_HZ);
  }
  esp_err_t startAdc() {
    unreadBytes_=0; // stopped and flushed, before the first completion interrupt
    return adc_continuous_start(adc_);
  }
  static bool IRAM_ATTR overflow(adc_continuous_handle_t,const adc_continuous_evt_data_t *,void *self) {
    auto &owner=*static_cast<StickS3Acquisition *>(self);
    portENTER_CRITICAL_ISR(&owner.overflowMux_);++owner.overflows_;portEXIT_CRITICAL_ISR(&owner.overflowMux_);
    return false;
  }
  uint32_t overflowCount() {
    portENTER_CRITICAL(&overflowMux_);const uint32_t copy=overflows_;portEXIT_CRITICAL(&overflowMux_);return copy;
  }
  uint16_t takeMarks() {
    portENTER_CRITICAL(&marksMux_);const uint16_t copy=pendingMarks_;pendingMarks_=0;portEXIT_CRITICAL(&marksMux_);return copy;
  }
  void resetWindow() {
    count_=0;sum_=0;minimum_=4095;maximum_=0;processingUs_=0;
    windowStart_=esp_timer_get_time();lastRead_=0;
  }
  // Explicit resets (Pin, Reset, Resume) restart the detector. Lost samples
  // (overflow, read error, malformed frame) keep a completed result and Ready.
  void discontinuity(bool samplesLost=false) {
#if LAUNCHLAB_HIL
    Hil::optical().resync();
#endif
    ring_.discontinuity();
    if(samplesLost)HistoryCheckpoint::sampleGap(detector_);else detector_.dataLoss();
    takeMarks();resetWindow();}
  void closeAdc() {
    if(adc_) {
      if(ready_)adc_continuous_stop(adc_);
      adc_continuous_deinit(adc_);adc_=nullptr;
    }
    ready_=false;
  }
  // IDF times the ADC from the APB clock it read at configure time, but the
  // ADC samples at the APB its power lock holds once started (adc_clock.h).
  // Called with the ADC running: re-times it to that clock when they differ.
  // True when it changed anything, which the caller treats as a sample gap.
  bool retime() {
    uint32_t apbHz=0;
    if(esp_clk_tree_src_get_freq_hz(SOC_MOD_CLK_APB,ESP_CLK_TREE_SRC_FREQ_PRECISION_EXACT,&apbHz)!=ESP_OK)return false;
    const auto t=AdcClock::timing(apbHz,SAMPLE_HZ);
    if(!t.valid || (HAL_FORCE_READ_U32_REG_FIELD(APB_SARADC.apb_adc_clkm_conf,clkm_div_num)==t.divider &&
       APB_SARADC.ctrl2.timer_target==t.interval))return false;
    adc_ll_digi_trigger_disable();
    adc_ll_digi_controller_clk_div(t.divider,ADC_LL_CLKM_DIV_B_DEFAULT,ADC_LL_CLKM_DIV_A_DEFAULT);
    adc_ll_digi_set_trigger_interval(t.interval);
    adc_ll_digi_trigger_enable();
    ++retimes_;return true;
  }
  bool initAdc() {
    adc_unit_t unit;adc_channel_t channel;
    error_=adc_continuous_io_to_channel(pin_,&unit,&channel);
    if(error_!=ESP_OK || unit!=ADC_UNIT_1 || pin_<1 || pin_>10) {
      error_=ESP_ERR_INVALID_ARG;return false;
    }
    channel_=uint8_t(channel);
    gpio_set_direction(static_cast<gpio_num_t>(pin_),GPIO_MODE_INPUT);
    gpio_set_pull_mode(static_cast<gpio_num_t>(pin_),GPIO_FLOATING);
    adc_continuous_handle_cfg_t handle={};
    handle.max_store_buf_size=32768;handle.conv_frame_size=FRAME_BYTES;
    error_=adc_continuous_new_handle(&handle,&adc_);
    adc_digi_pattern_config_t pattern={};
    pattern.atten=ADC_ATTEN_DB_12;pattern.channel=channel_;
    pattern.unit=ADC_UNIT_1;pattern.bit_width=12;
    adc_continuous_config_t config={};
    config.sample_freq_hz=SAMPLE_HZ;config.conv_mode=ADC_CONV_SINGLE_UNIT_1;
    config.format=ADC_DIGI_OUTPUT_FORMAT_TYPE2;config.pattern_num=1;config.adc_pattern=&pattern;
    if(error_==ESP_OK)error_=adc_continuous_config(adc_,&config);
    adc_continuous_evt_cbs_t callbacks={};callbacks.on_pool_ovf=overflow;callbacks.on_conv_done=frameDone;
    if(error_==ESP_OK)error_=adc_continuous_register_event_callbacks(adc_,&callbacks,this);
    if(error_==ESP_OK)error_=startAdc();
    ready_=error_==ESP_OK;
    if(ready_)retime();
    if(!ready_)closeAdc();
    seenOverflows_=overflowCount();resetWindow();return ready_;
  }
  bool recover() {
    discontinuity(true);closeAdc();
    const bool ok=initAdc();retryAt_=esp_timer_get_time()+1000000;return ok;
  }
  void process(const uint8_t *buffer,uint32_t bytes,int64_t frameEndUs) {
    {const uint32_t bits=startFloor_.load(std::memory_order_relaxed);std::memcpy(&detector_.startFloor,&bits,4);}
    if(const float floor=launchFloor();floor!=floor_){floorBefore_=floor_;floor_=floor;floorSince_=detector_.nowUs;}
    // Reject malformed/foreign frames as sample loss, rather than silently
    // compressing timestamps by skipping samples and inventing faster RPM.
    if(!bytes || bytes%SOC_ADC_DIGI_RESULT_BYTES){++invalidFrames_;discontinuity(true);return;}
    for(uint32_t i=0;i<bytes;i+=SOC_ADC_DIGI_RESULT_BYTES) {
      const auto *sample=reinterpret_cast<const adc_digi_output_data_t *>(buffer+i);
      if(sample->type2.unit!=0 || sample->type2.channel!=channel_) {
        ++invalidFrames_;discontinuity(true);return;
      }
    }
    const int64_t started=esp_timer_get_time();
    const uint32_t attempts=detector_.attempts,revision=detector_.resultRevision;
    uint32_t begun=attempts;
    uint16_t marks=takeMarks();
#if LAUNCHLAB_HIL
    // Test builds may replace the values of this real DMA frame (cadence kept).
    auto &hilValues=hilValues_;
    const bool hil=bytes<=sizeof(hilValues)/sizeof(hilValues[0])*SOC_ADC_DIGI_RESULT_BYTES &&
      Hil::optical().fill(hilValues,bytes/SOC_ADC_DIGI_RESULT_BYTES,frameEndUs);
#endif
    for(uint32_t i=0;i<bytes;i+=SOC_ADC_DIGI_RESULT_BYTES) {
      const uint16_t value=
#if LAUNCHLAB_HIL
        hil?hilValues[i/SOC_ADC_DIGI_RESULT_BYTES]:
#endif
        reinterpret_cast<const adc_digi_output_data_t *>(buffer+i)->type2.data;
      ring_.record(value|marks);marks=0;
      detector_.feed(value);
      // Before judge(): a short pull is confirmed and over inside one frame.
      if(detector_.attempts!=begun){begun=detector_.attempts;burstFloor_=detector_.firstTurnUs()<floorSince_?floorBefore_:floor_;}
      if(detector_.resultRevision!=judgedRevision_)judge();
      last_=value;sum_+=value;++count_;++samples_;
      minimum_=std::min(minimum_,uint32_t(value));maximum_=std::max(maximum_,uint32_t(value));
    }
    // Map optical sample time to the consumed DMA frame's host clock once,
    // preserving event times across later flash/export gaps. Alignment is
    // approximate at DMA-frame/IMU-poll resolution, not a hardware sync pulse.
    if(detector_.attempts!=attempts && detector_.nowUs>=detector_.burstStartUs) {
      burstStartHostUs_=uint64_t(frameEndUs)-(detector_.nowUs-detector_.burstStartUs);
    }
    if(detector_.resultRevision!=revision && (detector_.ended==AnalogTachometer::End::Slowdown || detector_.ended==AnalogTachometer::End::Gap) &&
       detector_.nowUs>=detector_.burstEndUs) {
      burstEndHostUs_=uint64_t(frameEndUs)-(detector_.nowUs-detector_.burstEndUs);burstEndRevision_=detector_.resultRevision;
    }
    if(detector_.resultRevision!=revision && detector_.resultValid && !hidingLatest_) {
      portENTER_CRITICAL(&curveMux_);curve_=detector_.curve;curveRevision_=detector_.resultRevision-hidden_;portEXIT_CRITICAL(&curveMux_);
    }
    const uint32_t duration=uint32_t(esp_timer_get_time()-started);
    processingUs_+=duration;maxBatchUs_=std::max(maxBatchUs_,duration);
  }
  void command(const Command &c) {
    bool ok=true;
    switch(c.action) {
      case Action::Estimator:
      case Action::SensorProfile:
        if(!checkpoint_ || !suspended_ || !(c.action==Action::Estimator?
          RpmEstimator::valid(c.value):StickS3SensorProfile::valid(c.value))){ok=false;break;}
        if(c.action==Action::Estimator)estimator_=RpmEstimator::Mode(c.value);
        else {sensorProfile_=StickS3SensorProfile::Mode(c.value);StickS3SensorProfile::configure(detector_,sensorProfile_);}
        // Clear the live number until the next pull; do not reinterpret history.
        checkpointResult_.valid=false;checkpointResult_.rpm=checkpointResult_.peak=0;
        checkpointResult_.three=checkpointResult_.single=0;
        checkpointResult_.threeAmplitude=checkpointResult_.singleAmplitude=0;
        ++checkpointResult_.revision;
        break;
      case Action::Reset:discontinuity();break;
      case Action::Pin:
        if(c.value<1 || c.value>10){ok=false;break;}
        closeAdc();pin_=c.value;suspended_=idlePaused_=checkpoint_=false;discontinuity();ok=initAdc();break;
      case Action::Suspend:
        if(!ready_ || suspended_){ok=false;break;}
        error_=adc_continuous_stop(adc_);ok=error_==ESP_OK;
        if(ok){ready_=false;suspended_=true;}
        break;
      case Action::IdleCheckpointBegin:
        if(!ready_){ok=false;break;}
        [[fallthrough]];
      case Action::ShutdownBegin:
      case Action::ShutdownForce: {
        // A verified Ready idle pause already owns a stopped ADC and checkpoint.
        // Convert it into ordinary shutdown ownership without restarting ADC.
        if(c.action!=Action::IdleCheckpointBegin && idlePaused_ && checkpoint_ && adc_ && detector_.launches==detectorLaunches(c.value)) {
          idlePaused_=false;break;
        }
        if(suspended_ || detector_.launches!=detectorLaunches(c.value)){ok=false;break;}
        // A sleep the detector refused again and again (OpticalSleepGuard):
        // marks that never became a pull, or a Launch long past any pull.
        // They are dropped as a sample gap drops them (a completed result
        // is kept), and sampling stops.
        if(c.action==Action::ShutdownForce)HistoryCheckpoint::sampleGap(detector_);
        // Recheck on the detector's owner: a burst can start after the UI
        // reads its snapshot. Never let an idle shutdown interrupt that burst.
        // Ready can already hold the first strong marks of an unconfirmed pull.
        else if(detector_.phase==AnalogTachometer::Phase::Launch ||
           (detector_.phase==AnalogTachometer::Phase::Ready && !detector_.historyCheckpointIdle())){ok=false;break;}
        if(ready_){error_=adc_continuous_stop(adc_);ok=error_==ESP_OK;}
        if(ok){checkpointResult_=HistoryCheckpoint(detector_);checkpointAt_=esp_timer_get_time();ready_=false;suspended_=true;checkpoint_=adc_!=nullptr;}
        break;
      }
      case Action::IdlePause:
      case Action::HistoryIdleCheckpointBegin:
        // Automatic coalesced history saves may flush after Ready. Recheck
        // candidates and the accepted counter on the ADC owner before stopping.
        if(!ready_ || suspended_ || !HistoryCheckpoint::allowedIdle(detector_,detectorLaunches(c.value)) ||
           (c.action==Action::IdlePause && detector_.phase!=AnalogTachometer::Phase::Ready)){ok=false;break;}
        error_=adc_continuous_stop(adc_);ok=error_==ESP_OK;
        if(ok){checkpointResult_=HistoryCheckpoint(detector_);checkpointAt_=esp_timer_get_time();ready_=false;suspended_=checkpoint_=true;
          idlePaused_=c.action==Action::IdlePause;}
        break;
      case Action::Resume:
        if(!suspended_ || !adc_){ok=false;break;}
        suspended_=idlePaused_=checkpoint_=false;discontinuity();
        error_=adc_continuous_flush_pool(adc_);
        if(error_==ESP_OK)error_=startAdc();
        ready_=error_==ESP_OK;ok=ready_;seenOverflows_=overflowCount();
        if(ready_)retime();
        break;
      case Action::CheckpointBegin:
        if(!ready_ || suspended_ || !HistoryCheckpoint::allowed(detector_)){ok=false;break;}
        error_=adc_continuous_stop(adc_);ok=error_==ESP_OK;
        if(ok){checkpointResult_=HistoryCheckpoint(detector_);checkpointAt_=esp_timer_get_time();ready_=false;suspended_=checkpoint_=true;}
        break;
      case Action::IdleResume:
        if(!idlePaused_){ok=false;break;}
        [[fallthrough]];
      case Action::CheckpointEnd:
        if(!checkpoint_ || !suspended_ || !adc_){ok=false;break;}
        checkpoint_=suspended_=idlePaused_=false;
#if LAUNCHLAB_HIL
        Hil::optical().resync();
#endif
        ring_.discontinuity();checkpointResult_.restore(detector_,uint64_t(esp_timer_get_time()-checkpointAt_));
        takeMarks();resetWindow();
        error_=adc_continuous_flush_pool(adc_);
        if(error_==ESP_OK)error_=startAdc();
        ready_=error_==ESP_OK;ok=ready_;seenOverflows_=overflowCount();
        if(ready_)retime();
        break;
      case Action::Retime:
        // The CPU's top frequency changed under a running ADC (the battery
        // lab's 40 MHz knob): the samples since were at the wrong rate.
        if(ready_ && retime())discontinuity(true);
        break;
    }
    publish(true);
    const Reply reply{c.id,ok};
    if(xQueueSend(replies_,&reply,0)!=pdTRUE)++lostEvents_;
  }
  void publish(bool force=false) {
    if(heldCount_)sendHeld();
    judge();
    const int64_t now=esp_timer_get_time();
    const bool changed=detector_.resultRevision-hidden_!=previousRevision_ || detector_.phase!=previousPhase_ || detector_.signalFault!=previousFault_;
    if(!force && !changed && now-lastPublish_<10000)return;
    Snapshot s;
    s.phase=detector_.phase;s.ended=detector_.ended;s.ready=ready_;s.suspended=suspended_;s.resting=idlePaused_;
    s.enabled=detector_.enabled;s.valid=detector_.resultValid;s.signalFault=detector_.signalFault;
    s.opticalIdle=detector_.historyCheckpointIdle();
    s.pin=pin_;s.error=error_;s.samples=samples_;s.detectorUs=detector_.nowUs;s.strongTurns=detector_.strongTurns;
    s.ringCount=ring_.count();s.ringFirst=ring_.first();
    s.burstStartHostUs=burstStartHostUs_;s.burstEndHostUs=burstEndRevision_==detector_.resultRevision?burstEndHostUs_:0;
    s.revision=detector_.resultRevision;s.launches=detector_.launches;s.revolutions=detector_.revolutions;
    s.edges=detector_.opticalEdges;s.weak=detector_.weakWindows;s.slow=detector_.slowWindows;
    s.shape=detector_.rejectedShape;s.inconsistent=detector_.inconsistentWindows;
    s.rearmExtensions=detector_.rearmExtensions;s.rearmMs=detector_.rearmMs();
    s.last=last_;s.mean=mean_;s.rate=idlePaused_?0:rate_;s.minimum=displayMin_;s.maximum=displayMax_;
    s.processingPercent=idlePaused_?0:processingPercent_;s.overflows=overflowCount();s.readErrors=readErrors_;s.stalls=stalls_;s.retimes=retimes_;
    s.invalidFrames=invalidFrames_;s.lostEvents=lostEvents_;s.maxBatchUs=maxBatchUs_;
    s.maxReadGapUs=maxReadGapUs_;s.stackFree=stackFree_;
    if(now>=nextStackScan_){s.stackFree=stackFree_=uxTaskGetStackHighWaterMark(nullptr);nextStackScan_=now+1000000;}
    s.estimator=estimator_;s.sensorProfile=sensorProfile_;
    s.resultRpm=detector_.resultValid?RpmEstimator::select(estimator_,detector_.sustainedPeakRpm,detector_.singlePeakRpm):0;
    s.valid=detector_.resultValid && s.resultRpm>0;
    s.peakRpm=RpmEstimator::select(estimator_,detector_.sustainedPeakRpm,detector_.singlePeakRpm);
    s.candidateRpm=detector_.candidateRpm;
    s.sustainedPeakRpm=detector_.sustainedPeakRpm;s.singlePeakRpm=detector_.singlePeakRpm;s.singlePeakUpdates=detector_.singlePeakUpdates;s.singlePeakRejected=detector_.singlePeakRejected;
    s.noise=detector_.noiseBand;s.amplitude=RpmEstimator::select(estimator_,detector_.sustainedPeakAmplitude,detector_.singlePeakAmplitude);s.startNoise=detector_.startNoiseBand;
    s.startFloor=detector_.startFloor;s.startMark=detector_.startMark;s.soundHeld=detector_.soundHeldWindows;
    s.contrast=detector_.signalContrast;s.hysteresis=detector_.hysteresis;
    // A kept-back result: the published count and revision skip it, and
    // after its burst the result before it shows again. The string's is
    // published for String wear check, but the screens keep the last launch.
    s.revision=detector_.resultRevision-hidden_;s.launches=detector_.launches-hidden_;
    s.wearCheck=burstFloor_<0;
    const bool measured=detector_.phase!=AnalogTachometer::Phase::Launch,string=measured && s.valid && s.wearCheck;
    if(measured && !string){if(hidingLatest_)shown_.give(s);else shown_.take(s);}
    s.minRpm=std::max(0.0f,launchFloor());s.belowMin=hidden_;s.belowMinRpm=hiddenRpm_;s.belowMinLatest=hidingLatest_;
    portENTER_CRITICAL(&snapshotMux_);snapshot_=s;if(string)shown_.give(snapshot_);portEXIT_CRITICAL(&snapshotMux_);
    // A change the queue cannot take is held and sent in order on the next
    // publish (every batch); dropping it lost a counted launch's record.
    if(changed && (heldCount_ || xQueueSend(events_,&s,0)!=pdTRUE))hold(s);
    previousRevision_=s.revision;previousPhase_=s.phase;previousFault_=s.signalFault;lastPublish_=now;
  }
  void run() {
    StickS3SensorProfile::configure(detector_,sensorProfile_);initAdc();publish(true);
    auto &buffer=frame_;int64_t lastFrame=esp_timer_get_time();
    for(;;) {
      Command c;
      bool commanded=false;
      // A stopped owner wakes only for commands or to retry a queued result.
      const TickType_t wait=!suspended_?0:heldCount_?pdMS_TO_TICKS(10):portMAX_DELAY;
      if(xQueueReceive(commands_,&c,wait)==pdTRUE) {
        do {command(c);commanded=true;} while(xQueueReceive(commands_,&c,0)==pdTRUE);
      }
      // Silence counts from the latest start or command, not from before a stop.
      if(commanded)lastFrame=esp_timer_get_time();
      if(!ready_) {
        if(!suspended_ && esp_timer_get_time()>=retryAt_)recover();
        publish();if(!suspended_)vTaskDelay(pdMS_TO_TICKS(10));
        lastFrame=esp_timer_get_time();continue;
      }
      if(overflowCount()!=seenOverflows_){recover();publish(true);continue;}
      uint32_t bytes=0;
#if LAUNCHLAB_HIL
      const auto backlog=Hil::adcBacklogAt.load();
      if(backlog && esp_timer_get_time()>=backlog && Hil::adcBacklogAt.exchange(0)){
        vTaskDelay(pdMS_TO_TICKS(65));++Hil::adcBacklogs;
      }
#endif
      error_=adc_continuous_read(adc_,buffer,sizeof(buffer),&bytes,10);
      const int64_t frameEndUs=error_==ESP_OK?readEnd(bytes):0;
#if LAUNCHLAB_HIL
      if(error_==ESP_OK && esp_timer_get_time()<Hil::adcSilentUntil.load())error_=ESP_ERR_TIMEOUT;
#endif
      if(error_==ESP_ERR_TIMEOUT) {
        error_=ESP_OK;
        if(esp_timer_get_time()-lastFrame>SILENCE_US){++stalls_;recover();lastFrame=esp_timer_get_time();publish(true);continue;}
        publish();continue;
      }
      lastFrame=esp_timer_get_time();
      if(error_!=ESP_OK){++readErrors_;recover();publish(true);continue;}
      if(overflowCount()!=seenOverflows_){recover();publish(true);continue;}
      const int64_t now=esp_timer_get_time();
      if(lastRead_)maxReadGapUs_=std::max(maxReadGapUs_,uint32_t(now-lastRead_));
      lastRead_=now;process(buffer,bytes,frameEndUs);
      if(overflowCount()!=seenOverflows_){recover();publish(true);continue;}
      const int64_t elapsed=esp_timer_get_time()-windowStart_;
      if(elapsed>=500000) {
        mean_=count_?float(sum_)/count_:0;rate_=count_*1000000.0f/elapsed;
        processingPercent_=float(processingUs_)*100/elapsed;
        displayMin_=minimum_;displayMax_=maximum_;resetWindow();
      }
      publish();
    }
  }
};
