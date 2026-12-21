// buttons.h - опрос кнопок: антидребезг, удержание, автоповтор, двойное нажатие.
// Чистая логика без Arduino-вызовов: btnStep(маска_нажатых, millis()) -> событие.
// (так её можно проверить тестом на ПК: test/test_buttons.cpp)
#pragma once
#include <stdint.h>

enum { EV_NONE = 0, EV_NEXT, EV_PREV, EV_OK, EV_BACK };

#ifndef BUTTONS
#define BUTTONS 3
#endif
#ifndef DEBOUNCE_MS
#define DEBOUNCE_MS 25      // антидребезг
#endif
#ifndef LONG_MS
#define LONG_MS 600         // удержание = OK
#endif
#ifndef GAP_MS
#define GAP_MS 280          // 1 кнопка: пауза, после которой одиночное нажатие = NEXT
#endif
#ifndef HOLD2_MS
#define HOLD2_MS 250        // 1 кнопка: второе нажатие держат дольше -> быстрая прокрутка
#endif
#ifndef ENABLE_MULTITAP
#define ENABLE_MULTITAP 0   // 1 кнопка: 3+ быстрых нажатия = столько же NEXT (2 нажатия = BACK после паузы GAP_MS)
#endif
#ifndef REPEAT_DELAY_MS
#define REPEAT_DELAY_MS 450 // автоповтор начинается через
#endif
#ifndef REPEAT_MS
#define REPEAT_MS 130       // период автоповтора
#endif
#ifndef REPEAT_FAST_MS
#define REPEAT_FAST_MS 60   // ... и после 1.5 с удержания
#endif

// бит 0 = кнопка на D2, бит 1 = D3, бит 2 = D4 (1 = нажата)
struct BtnState {
  uint8_t raw, stable;          // антидребезг
  uint32_t tRaw;
  uint32_t tDown, tRep;         // время нажатия, следующего повтора
  uint8_t st;                   // состояние автомата
#if ENABLE_MULTITAP
  uint8_t pend;                 // сколько NEXT ещё выдать (3-е нажатие = сразу 3 шага)
#endif
};
static BtnState bs;

static uint16_t repPeriod(uint32_t held) { return held > 1500 ? REPEAT_FAST_MS : REPEAT_MS; }

static uint8_t btnStep(uint8_t mask, uint32_t now) {
  // --- debounce
  if (mask != bs.raw) { bs.raw = mask; bs.tRaw = now; }
  uint8_t prev = bs.stable;
  if ((uint32_t)(now - bs.tRaw) >= DEBOUNCE_MS) bs.stable = bs.raw;
  uint8_t down = bs.stable & ~prev, cur = bs.stable;
#if ENABLE_MULTITAP
  if (bs.pend) { bs.pend--; return EV_NEXT; }
#endif

#if BUTTONS == 1
  // st: 0 idle, 1 first press, 2 gap after tap, 3 second press, 4 auto-repeat, 5 wait release
  //     (ENABLE_MULTITAP) 6 gap after 2nd tap, 7 rapid-click press, 8 rapid-click gap
  bool b = cur & 1;
  switch (bs.st) {
    case 0: if (down & 1) { bs.st = 1; bs.tDown = now; } break;
    case 1:
      if (!b) { bs.st = 2; bs.tDown = now; }
      else if ((uint32_t)(now - bs.tDown) >= LONG_MS) { bs.st = 5; return EV_OK; }
      break;
    case 2:
      if (down & 1) { bs.st = 3; bs.tDown = now; }
      else if ((uint32_t)(now - bs.tDown) >= GAP_MS) { bs.st = 0; return EV_NEXT; }
      break;
    case 3:
#if ENABLE_MULTITAP
      if (!b) { bs.st = 6; bs.tDown = now; break; }                // 2 нажатия: ждём, не будет ли 3-го
#else
      if (!b) { bs.st = 0; return EV_BACK; }                       // double tap
#endif
      if ((uint32_t)(now - bs.tDown) >= HOLD2_MS) {                 // tap + hold = fast NEXT
        bs.st = 4; bs.tRep = now + REPEAT_MS; return EV_NEXT;
      }
      break;
    case 4:
      if (!b) { bs.st = 0; break; }
      if ((int32_t)(now - bs.tRep) >= 0) { bs.tRep = now + repPeriod(now - bs.tDown); return EV_NEXT; }
      break;
#if ENABLE_MULTITAP
    case 6:                                                        // пауза после 2-го нажатия
    case 8:                                                        // пауза между быстрыми кликами
      if (down & 1) {                                              // 3-е нажатие = сразу 3x NEXT,
        if (bs.st == 6) bs.pend = 2;                               // 4-е, 5-е... = NEXT сразу
        bs.st = 7; return EV_NEXT;
      }
      if ((uint32_t)(now - bs.tDown) >= GAP_MS) {                  // ровно 2 нажатия = BACK,
        uint8_t e = bs.st == 6 ? EV_BACK : EV_NONE; bs.st = 0; return e;  // после быстрых кликов - тихо в покой
      }
      break;
    case 7: if (!b) { bs.st = 8; bs.tDown = now; } break;          // быстрые клики: удержание игнорируется
#endif
    default: if (!b) bs.st = 0; break;
  }
  return EV_NONE;
#else
  #if BUTTONS == 3
    const uint8_t MP = 1, MN = 2, MO = 4;     // режим нескольких кнопок (не используется)
  #else
    const uint8_t MP = 0, MN = 1, MO = 2;     // NEXT D2, OK D3
  #endif
  // st bit0 = OK long already fired
  if (down & MO) { bs.tDown = now; bs.st = 0; }
  if (cur & MO) {
    bs.tRep = now + REPEAT_DELAY_MS;                               // NEXT, нажатая вместе с OK, не повторяется сразу
    if (!(bs.st & 1) && (uint32_t)(now - bs.tDown) >= LONG_MS) { bs.st |= 1; return EV_BACK; }
    return EV_NONE;                                                // OK held: ignore others
  }
  if (prev & ~cur & MO) return (bs.st & 1) ? EV_NONE : EV_OK;
  uint8_t ar = MN | MP;
  if (down & ar) { bs.tDown = now; bs.tRep = now + REPEAT_DELAY_MS; return (down & MN) ? EV_NEXT : EV_PREV; }
  if (cur & ar) {
    if ((int32_t)(now - bs.tRep) >= 0) { bs.tRep = now + repPeriod(now - bs.tDown); return (cur & MN) ? EV_NEXT : EV_PREV; }
  }
  return EV_NONE;
#endif
}
