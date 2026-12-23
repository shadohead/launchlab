// BestEffectUI::Renderer::draw() with every effect it reaches, compiled once for the host suite.
// Its machine code takes half a minute with the sanitizers, and seventeen suites draw with it: they
// see only its declaration (BEST_EFFECT_DRAW_LINKED) and link this object (scripts/firmware_tests.py).
#include "best_effect_ui.h"
#ifdef BEST_EFFECT_DRAW_LINKED
#error "this file holds the body"
#endif

// An inline member is emitted only where it is used.
[[gnu::used]] static constexpr auto DRAW=static_cast<void (BestEffectUI::Renderer::*)(
  const BestEffectUI::Surface &,Appearance::Effect,uint32_t,uint16_t,const BestEffectUI::Renderer::Anchor &,uint16_t)>(
  &BestEffectUI::Renderer::draw);
