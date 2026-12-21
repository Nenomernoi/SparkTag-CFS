/*
  cfs_st7789_station - станция RFID-меток катушек Creality CFS / CFS Lite (SparkX i7)
  Arduino Nano (ATmega328P) + RC522 + 1.9" ST7789 170x320 SPI (портрет) + одна кнопка.

  ===== НАСТРОЙКА =====
  Одна кнопка на D2, второй вывод на GND, подтяжка внутренняя (INPUT_PULLUP).

  Подключение (Nano 5 В):
    ST7789: VCC 3.3V, GND, SCL D13, SDA D11, CS D9, DC D8, RES D7, BLK D6 (автогашение, см. ниже)
            SCL, SDA, CS, DC, RES - через делители 1 кОм (от Nano) / 2 кОм (на GND) -> 3.3 В
    RC522:  SDA(SS) D10, SCK D13, MOSI D11, MISO D12, RST A5, 3.3V -> 3V3 (НЕ 5V!), GND
  Библиотека: только MFRC522 (miguelbalboa). Драйвер экрана tft_lite.h лежит в папке скетча
  (Adafruit_ST7789 + GFX не влезают во флеш вместе с RC522 и интерфейсом).
  Списки производителей/материалов/цветов - в materials.h.

  ENABLE_HISTORY 1 - экран HISTORY (HIST_CAP последних операций, по умолчанию 20). Влезает в обычную Nano (30720 байт).
  0 - хранится одна последняя операция (меньше флеша: запас под очень длинный materials.h).
  Optiboot (плата "Arduino Uno", 32256 байт) нужен, только если свой materials.h не влезает, см. OPTIBOOT_GUIDE.md.

  Пьезопищалка (ENABLE_BUZZER 1): + к D4 (через резистор 100 Ом), - к GND.
  Пассивная пьезопищалка (без генератора) - BUZZ_ACTIVE 0, активный зуммер 5 В (свой генератор) - BUZZ_ACTIVE 1.
  Звук только в начале и в конце READ / WRITE: короткий сигнал - старт ожидания метки,
  2 ноты вверх - метка прочитана, 3 ноты вверх - метка записана, 2 низких - ошибка / нет метки / чужая метка.

  Автогашение подсветки (ENABLE_AUTODIM 1): BLK дисплея - не на 3.3V, а на D6 через делитель:
    D6 -> резистор 1 кОм -> BLK дисплея, BLK -> резистор 2 кОм -> GND (как SCL/SDA/CS/DC/RES, 5 В -> 3.3 В).
  Через DIM_MS (30 с) без нажатий подсветка приглушается до BLK_DIM (~15%), через SLEEP_MS (60 с) гаснет.
  Первое нажатие на тёмном экране только будит его (само нажатие не срабатывает). На экране ожидания READ не гаснет.

  RGB-светодиод состояния (ENABLE_RGB 1), 4-выводной выводной 5 мм:
    R -> резистор 220..330 Ом -> A0,  G -> резистор 220..330 Ом -> A1,  B -> резистор 220..330 Ом -> A2.
    Общая (самая длинная) ножка: общий катод - на GND (RGB_COMMON_ANODE 0), общий анод - на 5V (RGB_COMMON_ANODE 1).
  WRITE: экран выбора - горит выбранным цветом пластика; ожидание / запись метки - мигает им (чёрный - тусклым белым);
  записано - гаснет; ошибка - мигает красным, пока не уйдёшь с экрана.
  READ: ожидание / чтение - мигает зелёным; прочитано - горит цветом с метки; ошибка - мигает красным.
  Меню / история - выкл. Экран погас (автогашение) - светодиод тоже гаснет. Занят Timer2 (ШИМ светодиода).
  A6 свободен (под делитель напряжения батареи).
*/
#define COMPACT_UI 1             // компактный интерфейс: 2 шрифта (FontM + FontS), кольца кружками, без fillTriangle / arcC / thickLine, минимум подписей
#define BUTTONS 1                // одна кнопка (D2)
#define ENABLE_MULTITAP 1        // 3+ быстрых нажатия листают (каждое = NEXT), ровно 2 = BACK (после паузы GAP_MS)
#define ENABLE_HISTORY 1     // 1 = экран HISTORY на HIST_CAP операций (по умолч. 20), 0 = только последняя операция
#define ENABLE_COLPICK 1     // 1 = TAP на поле цвета в WRITE открывает вертикальный список всех цветов (COLOURS)
#define HIST_ON_ATTEMPT 1    // 1 = WRITE попадает в HISTORY при каждой попытке записи (метка найдена), даже неудачной; 0 = только успешная запись
#define ENABLE_BUZZER 1      // 1 = пьезопищалка на BUZZ_PIN (звук событий), 0 = без звука
#define BUZZ_PIN    4            // D4 (не занимает таймеры: D3/D5/D6 остаются под ШИМ)
#define BUZZ_ACTIVE 0            // 0 = пассивная пьезопищалка (меандр нужной частоты), 1 = активный зуммер (свой генератор)
#define ENABLE_AUTODIM 1     // 1 = автогашение подсветки (BLK экрана на TFT_BLK), 0 = BLK на 3.3V, всегда горит
#define TFT_BLK     6            // D6, ШИМ Timer0 (через делитель 1 кОм / 2 кОм -> BLK дисплея)
#define DIM_MS      30000UL      // столько мс без нажатий - подсветка приглушается до BLK_DIM
#define SLEEP_MS    60000UL      // ... а через столько - гаснет совсем
#define BLK_DIM     40           // яркость в приглушённом режиме, 0..255 (40 = ~15%)
#define ENABLE_RGB 1            // 1 = RGB-светодиод состояния на A0 (R), A1 (G), A2 (B), 0 = без светодиода
#define RGB_COMMON_ANODE 0       // 0 = общий катод (длинная ножка на GND), 1 = общий анод (длинная ножка на 5V)
                                 // на каждую ножку R/G/B - свой резистор 220..330 Ом (общую ножку - без резистора)

// ---- дисплей
#define TFT_ROTATION 0           // 0 = шлейф снизу, 2 = перевернуть на 180 градусов
#define TFT_SPI_HZ 8000000UL     // 4000000UL, если на экране "снег" (длинные провода)
// ---- кнопки, мс
#define LONG_MS         600      // удержание = OK
#define GAP_MS          280      // 1 кнопка: ожидание второго нажатия
#define REPEAT_DELAY_MS 450      // удержание PREV/NEXT: через сколько начинается автоповтор
#define REPEAT_MS       130      // шаг автоповтора (после 1.5 с - 60 мс)
#define WRITE_WAIT_MS   20000UL  // сколько ждать метку при записи

#include <SPI.h>
#include <EEPROM.h>
#include <MFRC522.h>
#include "tft_lite.h"

#define TFT_CS  9
#define TFT_DC  8
#define TFT_RST 7
#define RC_SS  10
#define RC_RST A5

TftLite tft(TFT_CS, TFT_DC, TFT_RST);
MFRC522 rc(RC_SS, MFRC522::UNUSED_PIN);   // RST ведём сами (rcInit): жёсткий сброс при старте, затем пин всегда HIGH

// ---- пьезопищалка: короткие блокирующие сигналы без tone() (не занимает Timer2, в разы меньше флеша).
// Ноты считаются при компиляции (NOTE): во время звука - только переключение вывода и пустой цикл.
#if ENABLE_BUZZER
struct Note { uint16_t a, b; };          // конец мелодии: a = 0
#define PAUSE(ms) { ms, 0 }
#if defined(SIM_BEEP) || BUZZ_ACTIVE
  #define NOTE(hz, ms) { ms, hz }        // длительность, частота
#else
  #include <util/delay_basic.h>          // _delay_loop_2: 4 такта на шаг
  // a = полупериод в шагах _delay_loop_2 (минус ~2 шага на сам цикл), b = число полупериодов (чётное: вывод вернётся в LOW)
  #define NOTE(hz, ms) { (uint16_t)(F_CPU / 8 / (hz) - 2), (uint16_t)(2UL * (hz) * (ms) / 1000 & ~1UL) }
#endif
static const Note SND_START[] PROGMEM = { NOTE(2200, 30), {0, 0} };
static const Note SND_READ[]  PROGMEM = { NOTE(1800, 45), PAUSE(20), NOTE(2600, 65), {0, 0} };
static const Note SND_WRITE[] PROGMEM = { NOTE(1800, 45), PAUSE(15), NOTE(2300, 45), PAUSE(15), NOTE(3100, 70), {0, 0} };
static const Note SND_ERR[]   PROGMEM = { NOTE(500, 90), PAUSE(50), NOTE(380, 120), {0, 0} };
static void __attribute__((noinline)) snd(const Note* p) {
  for (uint16_t a, b; (a = pgm_read_word(&p->a)); p++) {
    b = pgm_read_word(&p->b);
#if defined(SIM_BEEP)
    sim_beep(b, a);                                  // тесты на ПК: звук пишется в журнал
#elif BUZZ_ACTIVE
    digitalWrite(BUZZ_PIN, b ? HIGH : LOW); delay(a);  // активный зуммер: свой генератор, нужно только питание
#else
    if (!b) delay(a);
    else {
      volatile uint8_t* pin = portInputRegister(digitalPinToPort(BUZZ_PIN));   // запись 1 в PINx = переключить вывод
      uint8_t m = digitalPinToBitMask(BUZZ_PIN);
      do { *pin = m; _delay_loop_2(a); } while (--b);
    }
#endif
  }
  digitalWrite(BUZZ_PIN, LOW);           // в покое всегда LOW: через пьезоэлемент не течёт постоянный ток
}
// звук только в начале и в конце READ / WRITE; меню, навигация, тема, история, отмена - тихо
#define sndStart()   snd(SND_START)    // начало: экран ожидания READ / запуск WRITE
#define sndReadOk()  snd(SND_READ)     // метка прочитана: 2 восходящие ноты
#define sndWriteOk() snd(SND_WRITE)    // метка записана: 3 восходящие ноты
#define sndErr()     snd(SND_ERR)      // ошибка чтения / записи, нет метки, чужая метка: 2 низких сигнала
#else
  #define sndStart() ((void)0)
  #define sndReadOk() ((void)0)
  #define sndWriteOk() ((void)0)
  #define sndErr() ((void)0)
#endif

// ---- автогашение подсветки: BRIGHT (255) -> через DIM_MS приглушить -> через SLEEP_MS погасить.
// Нажатие на тёмном экране только будит его и "проглатывается" целиком (до отпускания кнопки).
#if ENABLE_AUTODIM
static uint32_t lastActMs;               // последнее действие (нажатие, конец READ / WRITE)
static uint8_t blk = 255;                // текущая яркость подсветки
static void blkSet(uint8_t v) {
  if (blk == v) return;
  blk = v;
#if TFT_BLK == 6 && !defined(SIM_HOST)
  // D6 = OC0A (Timer0 уже в режиме Fast PWM от init()): напрямую через регистры, analogWrite() в 6 раз больше
  if (v == 0 || v == 255) { TCCR0A &= ~_BV(COM0A1); if (v) PORTD |= _BV(6); else PORTD &= ~_BV(6); }   // 0 / 100% - без ШИМ
  else { OCR0A = v; TCCR0A |= _BV(COM0A1); }
#else
  analogWrite(TFT_BLK, v);
#endif
}
static void wakeAt(uint32_t t) { lastActMs = t; blkSet(255); }
static void wake() { wakeAt(millis()); }
#else
  #define wake() ((void)0)
#endif

// ---- RGB-светодиод состояния: A0/A1/A2 = PC0/PC1/PC2. Программный ШИМ 4 бита (16 уровней на канал) в прерывании Timer2
// (4 кГц, ШИМ 250 Гц - без мерцания, в т.ч. пока READ / WRITE крутятся в своих циклах). Timer2 в скетче больше никто не занимает.
// WRITE: на экране выбора горит выбранный цвет пластика, при ожидании / записи метки мигает им (чёрный - тусклым белым),
// успех - гаснет, ошибка - мигает красным. READ: ожидание / чтение - мигает зелёным, успех - горит прочитанным цветом,
// ошибка - мигает красным. Меню / история - выкл. Подсветка экрана погасла (автогашение) - светодиод тоже не горит.
#if ENABLE_RGB
enum { RGB_ON = 0, RGB_BLINK = 4 };                 // режим = маска старшего байта счётчика: 4 -> 1024 шага = 256 мс горит / 256 мс нет
static volatile uint8_t rgbLv[3], rgbBlink;         // уровни R/G/B 0..15 (все 0 = выкл.), маска мигания
static uint16_t rgbT;                               // счётчик прерываний: биты 0..3 - шаг ШИМ, бит 10 - фаза мигания
static void rgbSet(uint8_t mode, uint32_t rgb) {
  const uint8_t* b = (const uint8_t*)&rgb;          // 0xRRGGBB: b[2] = R, b[1] = G, b[0] = B
  uint8_t z = 0;
  for (uint8_t k = 0; k < 3; k++) {                 // 0..255 -> 0..15, гамма 2 (v*v): цвета на светодиоде ближе к экрану
    uint8_t v = b[2 - k];
    z |= rgbLv[k] = (uint16_t)(v * v) >> 12;
  }
  if (!z && mode) rgbLv[0] = rgbLv[1] = rgbLv[2] = 4;   // мигать "чёрным" нельзя - тусклый белый
  rgbBlink = mode;
}
static void __attribute__((noinline)) rgbOff() { rgbLv[0] = rgbLv[1] = rgbLv[2] = 0; }
static void __attribute__((noinline)) rgbErr() { rgbSet(RGB_BLINK, 0xFF0000UL); }   // ошибка: мигает красным
#ifdef SIM_HOST
static void rgbIsr()                                // тесты на ПК: шаг прерывания вызывается вручную
#else
ISR(TIMER2_COMPA_vect)
#endif
{
  uint8_t p = ++rgbT & 15, c = 0;
  if (!((rgbT >> 8) & rgbBlink)
#if ENABLE_AUTODIM
      && blk                                        // экран спит - светодиод не горит
#endif
     ) {
    if (rgbLv[0] > p) c = 1;
    if (rgbLv[1] > p) c |= 2;
    if (rgbLv[2] > p) c |= 4;
  }
#if RGB_COMMON_ANODE
  c ^= 7;                                           // общий анод: цвет горит при LOW
#endif
  PORTC = (PORTC & ~7) | c;                         // A3..A5 (RST RC522 на A5) не трогаем
}
#else
  #define rgbSet(m, c) ((void)0)
  #define rgbOff() ((void)0)
  #define rgbErr() ((void)0)
#endif

#include "materials.h"
#include "buttons.h"
#include "ui.h"
#include "rfid.h"

// EEPROM: 0-1 счётчик серийника, 2 тема, 3 метка MAGIC_V, 4 материал, 5 цвет (последняя запись), 6 пункт меню последней операции, 12 голова кольца, 13 HIST_CAP (только с историей), 16.. кольцо операций
#define RDC (theme ? c565(0x0A4AB6) : c565(0x3D84F0))   // синий READ: светлая / тёмная тема
#define EE_THEME 2
#define EE_MAGIC 3
#define EE_LASTM 4
#define EE_LASTC 5
#define EE_LASTOP 6    // пункт главного меню последней операции: 0 READ, 1 WRITE, 3 LAST OPERATION/HISTORY; другое (0xFF) -> WRITE
#define EE_HHEAD 12    // кольцо операций: номер самой свежей записи
#define EE_HIST 16     // NHIST записей x 6 байт: 'R'/'W', строка MATS, 0xRRGGBB (4 байта). Без истории NHIST = 1
#ifndef HIST_CAP
  #define HIST_CAP 20  // старый materials.h без HIST_CAP
#endif
#if ENABLE_HISTORY
  #if HIST_CAP < 1 || HIST_CAP > 168
    #error HIST_CAP (materials.h) must be 1..168: EEPROM bytes 16..1023, 6 bytes per entry
  #endif
  #define NHIST HIST_CAP   // 16 .. 16 + 6 * HIST_CAP - 1 (по умолчанию 16..135)
  #define EE_CAP 13        // HIST_CAP, с которым записано кольцо: другой HIST_CAP -> кольцо очищается при старте
#else
  #define NHIST 1      // 16..21
#endif
#define MENU_N (ENABLE_HISTORY ? 4 : 3)   // пункты меню: 0 READ, 1 WRITE, 2 THEME, 3 LAST OPERATION (только с историей)
#define LAST_FOCUS (ENABLE_HISTORY && menuFocus == 3)
#define MAGIC_V 0x5C   // метка "EE_LASTM/EE_LASTC действительны"; 0x5A (42 цвета) и 0x5B (25 базовых цветов) - старые палитры, не подходят

// ------------------------------------------------ hint bar: 3 slots per set, '|' separated
// Одна кнопка: TAP (1x), 2x (двойное), HOLD (удержание). HOLD везде = OK (выбрать / подтвердить / открыть).
enum { HS_MENU, HS_NAV, HS_WAIT, HS_NONE, HS_RES, HS_CANCEL, HS_DONE };   // HS_MENU и в HISTORY
static const char HINTS[] PROGMEM = "TAP:DOWN|2x:UP|HOLD:OK|TAP:NEXT|2x:UP|HOLD:OK|2x:MENU||||||2x:MENU||HOLD:OK|2x:BACK|||TAP:NEXT|2x:MENU|HOLD:OK|";
static void hints(uint8_t set) {
  tft.fillRect(0, H - 20, W, 20, PANEL);
  const char* p = HINTS;
  for (uint8_t n = set * 3; n; p++) if (pgm_read_byte(p) == '|') n--;
  for (uint8_t i = 0; i < 3; i++) {
    uint8_t k = 0; char c;
    while ((c = pgm_read_byte(p++)) != '|') sbuf[k++] = c;
    sbuf[k] = 0;
    text(i == 0 ? 4 : i == 1 ? W / 2 : W - 4, H - 10, sbuf, FS, i == 2 ? FG : DIM, i);
  }
}

// ------------------------------------------------ tables (materials.h)
static uint8_t selV, selM, selC;
static void vendorName(uint8_t v) { strcpy_P(sbuf, (const char*)pgm_read_ptr(&VENDORS[v])); }
static void matName(uint8_t m) { strcpy_P(sbuf, MATS[m].name); }
static uint8_t matVendor(uint8_t m) { return pgm_read_byte(&MATS[m].v); }
static uint32_t colRGB(uint8_t i) { return pgm_read_dword(&COLORS[i]); }
struct __attribute__((packed)) Op { uint8_t op, m; uint32_t rgb; };
static uint8_t histHead() { uint8_t h = EEPROM.read(EE_HHEAD); return h < NHIST ? h : NHIST - 1; }
// k-я с конца запись истории (0 = свежая); op = 0, если пусто/битая
static void __attribute__((noinline)) histGet(uint8_t k, Op& o) {
  EEPROM.get(EE_HIST + (uint8_t)((histHead() + NHIST - k) % NHIST) * 6, o);
  if (!((o.op == 'R' || o.op == 'W') && o.m < NMATS)) o.op = 0;
}
static void saveOp(uint8_t op, uint8_t m, uint32_t rgb) {   // кольцо из HIST_CAP операций в EEPROM
  Op o; histGet(0, o);
  if (o.op == op && o.m == m && o.rgb == rgb) return;      // повтор той же катушки не плодим
  uint8_t h = (histHead() + 1) % NHIST;
  o.op = op; o.m = m; o.rgb = rgb;
  EEPROM.put(EE_HIST + h * 6, o); EEPROM.update(EE_HHEAD, h);
}
static uint8_t colIdx(uint32_t rgb) {                     // номер цвета в COLORS или 0xFF (свой цвет)
  for (uint8_t i = 0; i < NCOL; i++) if (colRGB(i) == rgb) return i;
  return 0xFF;
}
#if ENABLE_HISTORY
static uint8_t colNear(uint32_t rgb) {                    // ближайший цвет палитры (для чужого #RRGGBB)
  uint8_t b = 0; uint16_t bd = 0xFFFF;
  for (uint8_t i = 0; i < NCOL; i++) {
    const uint8_t* c = (const uint8_t*)&COLORS[i]; const uint8_t* q = (const uint8_t*)&rgb; uint16_t d = 0;
    for (uint8_t s = 0; s < 3; s++) { uint8_t x = pgm_read_byte(c + s), y = q[s]; d += x > y ? x - y : y - x; }
    if (d < bd) { bd = d; b = i; }
  }
  return b;
}
#endif
static uint8_t vendMats(uint8_t v) { uint8_t n = 0; for (uint8_t m = 0; m < NMATS; m++) if (matVendor(m) == v) n++; return n; }
static void stepMat(int8_t d) {
  uint8_t m = selM;
  do { m = (m + NMATS + d) % NMATS; } while (matVendor(m) != selV);
  selM = m;
}
static void firstMat() { selM = NMATS - 1; stepMat(1); }
// Бренды по алфавиту (без учёта регистра) только при показе: индексы VENDORS/MATS не меняются
static int16_t __attribute__((noinline)) vcmp(uint8_t a, uint8_t b) {
  const char* p = (const char*)pgm_read_ptr(&VENDORS[a]); const char* q = (const char*)pgm_read_ptr(&VENDORS[b]);
  for (;;) {
    uint8_t x = pgm_read_byte(p++), y = pgm_read_byte(q++);
    if ((uint8_t)(x - 'A') < 26) x += 32;
    if ((uint8_t)(y - 'A') < 26) y += 32;
    if (x != y) return x - y;
    if (!x) return (int16_t)a - b;                         // одинаковые имена: по номеру
  }
}
static bool vlt(uint8_t a, uint8_t b, int8_t d) { return d > 0 ? vcmp(a, b) < 0 : vcmp(a, b) > 0; }
static uint8_t stepV(uint8_t v, int8_t d) {                // соседний бренд по алфавиту (d=+1 A->Z), по кругу
  uint8_t b = 0xFF, e = v;
  for (uint8_t i = 0; i < NVEND; i++) {
    if (vlt(v, i, d) && (b == 0xFF || vlt(i, b, d))) b = i;
    if (vlt(i, e, d)) e = i;
  }
  return b != 0xFF ? b : e;
}
static void wInit() {                                       // вход в WRITE: последняя записанная, иначе первый бренд A-Z
  uint8_t m = EEPROM.read(EE_LASTM), c = EEPROM.read(EE_LASTC);
  if (EEPROM.read(EE_MAGIC) == MAGIC_V && m < NMATS && c < NCOL) { selM = m; selV = matVendor(m); selC = c; }
  else { selV = 0; for (uint8_t i = 1; i < NVEND; i++) if (vlt(i, selV, 1)) selV = i; firstMat(); selC = 14; }   // A-Z первый (Codex), Nezabudka (FDplast голубой)
}
static char* hex6(char* o, uint32_t v) {                   // "#RRGGBB"
  o[0] = '#';
  for (int8_t i = 6; i >= 1; i--) { uint8_t d = v & 15; o[i] = d < 10 ? '0' + d : 'A' + d - 10; v >>= 4; }
  o[7] = 0; return o + 7;
}
// имя цвета i (или "Custom" для 0xFF) в sbuf
static void colName(uint8_t i) {
  const char* p = COLOR_NAMES; uint8_t k = 0, n = 0; char c;
  strcpy_P(sbuf, PSTR("Custom"));
  if (i == 0xFF) return;
  while ((c = pgm_read_byte(p++))) {
    if (c == '|') { if (n == i) break; n++; k = 0; continue; }
    if (n == i && k < 16) { sbuf[k++] = c; sbuf[k] = 0; }
  }
}
// "Blue  #0A4AB6" в sbuf
static void colLine(uint8_t i, uint32_t rgb) {
  colName(i); uint8_t n = strlen(sbuf); sbuf[n] = ' '; sbuf[n + 1] = ' '; hex6(sbuf + n + 2, rgb);
}
static void idLine(const char* id5) { strcpy_P(sbuf, PSTR("ID ")); memcpy(sbuf + 3, id5, 5); sbuf[8] = 0; }

// serial = MM (строка в MATS) + NNNN (счётчик в EEPROM): READ узнаёт бренд по номеру строки
static void nextSerial(char* s) {
  uint16_t n; EEPROM.get(0, n);
  if (n > 9999) n = 0;
  n++; if (n > 9999) n = 1;
  EEPROM.put(0, n);
  s[0] = '0' + selM / 10; s[1] = '0' + selM % 10;
  for (int8_t i = 5; i >= 2; i--) { s[i] = '0' + n % 10; n /= 10; }
  s[6] = 0;
}
static void buildPayload() {
  char serial[7], id[6], rgb[8];
  nextSerial(serial);
  strcpy_P(id, MATS[selM].id);
  hex6(rgb, colRGB(selC));
  cfs_build_payload(bufPlain, DATE_CODE, VENDOR_ID, BATCH_CODE, id, rgb + 1, LEN_1KG, serial);
}

// ------------------------------------------------ screens
enum { SC_MENU, SC_RWAIT, SC_RRES, SC_WRITE, SC_WOK, SC_WERR, SC_HIST, SC_COL };
static uint8_t screen, menuFocus = 1;
enum { F_BRAND, F_MAT, F_COL, F_BTN };
static uint8_t wFocus;
static bool writing;
static bool rcOk;
// RC522: жёсткий сброс (RST: LOW -> HIGH) + ожидание кварца, затем PCD_Init и проверка VersionReg и TxControlReg (антенна TX1/TX2).
// Без этого на холодном включении (питание 3.3 В ещё нарастает, а setup() стартует сразу) чип отвечает версией, но поле выключено / не настроено,
// и работает только после кнопки Reset. Повторяем до 3 раз; вызывается при старте и перед каждым READ / WRITE.
static void rcInit() {
  for (uint8_t t = 0; t < 3; t++) {
    PORTC &= ~_BV(5); DDRC |= _BV(5);                 // RST = A5 = PC5: LOW (выход)
    delay(10);
    PORTC |= _BV(5);                                  // HIGH
    delay(60);
    rc.PCD_Init();
    byte v = rc.PCD_ReadRegister(MFRC522::VersionReg);
    rcOk = !(v == 0 || v == 0xFF) && (rc.PCD_ReadRegister(MFRC522::TxControlReg) & 3) == 3;
    if (rcOk) return;
  }
}


// ---------- иконка WRITE: дискета (утверждённый вариант)
static void writeIcon(int16_t cy, uint16_t ic, uint16_t bg) {
  tft.fillRoundRect(20, cy - 14, 29, 29, 3, ic);
#if COMPACT_UI
  for (int16_t r = 0; r <= 6; r++) tft.drawFastHLine(43 + r, cy - 14 + r, 7 - r, bg);   // срез уголка линиями
#else
  tft.fillTriangle(49, cy - 14, 43, cy - 14, 49, cy - 8, bg);
#endif
  tft.fillRect(26, cy - 14, 15, 10, bg); tft.fillRect(35, cy - 12, 4, 6, ic);
  tft.fillRoundRect(24, cy + 1, 21, 11, 2, bg);
  tft.drawFastHLine(27, cy + 4, 15, ic); tft.drawFastHLine(27, cy + 8, 15, ic);
}

// ---------- main menu
static void menuItem(uint8_t i) {
  // выделение: фон остаётся PANEL, цветом акцента - рамка 2 px, иконка и надпись (READ синий, остальное зелёный)
  bool f = (i == menuFocus);
  uint16_t ac = i ? HL : RDC, ic = f ? ac : FG, bc = f ? ac : LINE;
  int16_t y = i < 2 ? 100 + i * 68 : 236, h = i < 2 ? 60 : 31;
  uint8_t rr = i < 2 ? 10 : 8;
  tft.fillRoundRect(8, y, 154, h, rr, PANEL);
  tft.drawRoundRect(8, y, 154, h, rr, bc);
  if (f) tft.drawRoundRect(9, y + 1, 152, h - 2, rr - 1, bc);
  if (i < 2) {
    int16_t cy = y + 30;
    if (i == 0) {
      tft.drawCircle(34, cy, 15, ic); tft.drawCircle(34, cy, 14, ic);
#if COMPACT_UI
      wave(34, cy + 1, 4, ic); wave(34, cy + 1, 8, ic);
#else
      arcC(34, cy, 290, 430, 12, 8, ic); arcC(34, cy, 290, 430, 22, 18, ic);
#endif
      tft.fillCircle(34, cy + 4, 2, ic);
    } else writeIcon(cy, ic, PANEL);
    textP(60, y + 22, i ? PSTR("WRITE") : PSTR("READ"), FL, ic, 0);
    textP(60, y + 42, i ? PSTR("brand, colour") : PSTR("tag -> info"), FS, DIM, 0);
  } else {
    const int16_t tx = W - 62;
    textP(16, y + 15, PSTR("THEME"), FM, ic, 0);
    tft.fillRoundRect(tx, y + 7, 47, 17, 8, HL);                 // переключатель цвета выделения
    tft.fillCircle(theme ? tx + 38 : tx + 8, y + 15, 6, WHITE);
    textP(tx - 6, y + 15, theme ? PSTR("LIGHT") : PSTR("DARK"), FS, f ? ac : DIM, 2);
  }
}
// бренд+материал и строка "● цвет" (общие для LAST OPERATION и HISTORY); вернёт x конца названия цвета
// "● цвет": кружок радиуса r и имя цвета (или #RRGGBB) шрифтом f; вернёт x конца названия
static int16_t __attribute__((noinline)) colDot(int16_t x, int16_t y, uint8_t r, uint8_t f, const Op& o) {
  tft.fillCircle(x + r, y, r, c565(o.rgb)); tft.drawCircle(x + r, y, r, DIM);
  uint8_t c = colIdx(o.rgb); if (c == 0xFF) hex6(sbuf, o.rgb); else colName(c);
  x += 2 * r + 5; text(x, y, sbuf, f, colText(o.rgb), 0);
  return x + textW(sbuf, f);
}
static int16_t __attribute__((noinline)) opLines(int16_t x, int16_t y, uint8_t dy, uint8_t n, const Op& o) {
  vendorName(matVendor(o.m)); uint8_t k = strlen(sbuf); sbuf[k] = ' '; strcpy_P(sbuf + k + 1, MATS[o.m].name); sbuf[n] = 0;
  text(x, y, sbuf, FS, FG, 0);
  return colDot(x, y + dy, 4, FS, o);
}
static void lastCard() {
  const int16_t cy0 = 28;
  bool f = LAST_FOCUS; uint16_t bc = f ? HL : LINE;
  tft.fillRoundRect(8, cy0, 154, 64, 10, PANEL); tft.drawRoundRect(8, cy0, 154, 64, 10, bc);
  if (f) tft.drawRoundRect(9, cy0 + 1, 152, 62, 9, bc);
  Op o; histGet(0, o); bool rd = o.op == 'R';
  textP(17, cy0 + 13, PSTR("LAST OPERATION"), FS, DIM, 0);
  if (o.op) {
    tft.fillRoundRect(104, cy0 + 6, 50, 15, 7, rd ? RDC : HL);
    textP(129, cy0 + 13, rd ? PSTR("READ") : PSTR("WRITE"), FS, WHITE);
    int16_t xi = opLines(17, cy0 + 33, 16, 23, o);
    strcpy_P(sbuf, PSTR("  ID ")); strcpy_P(sbuf + 5, MATS[o.m].id);
    text(xi, cy0 + 49, sbuf, FS, DIM, 0);
  } else TP(85, cy0 + 38, "none yet", FS, DIM);
}
static void drawMenu() {
  screen = SC_MENU;
  rgbOff();
  tft.fillScreen(BG);
  header(PSTR("Creality CFS RFID"), HL);
  for (uint8_t i = 0; i < 3; i++) menuItem(i);
  lastCard();
  // строка состояния: "● RC522 OK  •  DB: 40 mat"
  strcpy_P(sbuf, PSTR("DB: ")); itoa(NMATS, sbuf + 4, 10); strcat_P(sbuf, PSTR(" mat"));
  uint8_t nb = rcOk ? 8 : 9;
  int16_t x = 85 - (11 + nb * 6 + 18 + textW(sbuf, FS)) / 2;
  uint16_t sc = rcOk ? OKC : ERRC;
  int16_t xs = x + 11 + nb * 6 + 9;
  text(xs + 9, 284, sbuf, FS, DIM, 0);                       // сначала DB (sbuf), потом RC522 (textP портит sbuf)
  tft.fillCircle(xs, 284, 1, DIM);
  tft.fillCircle(x + 3, 284, 3, sc);
  textP(x + 11, 284, rcOk ? PSTR("RC522 OK") : PSTR("RC522 ERR"), FS, sc, 0);
  hints(HS_MENU);
}

// ---------- read
static int16_t spinA;
#if COMPACT_UI
static void spinTick(uint8_t) {              // 5 точек под надписью, одна подсвечена и бежит слева направо
  spinA = (spinA + 1) % 5;
  for (uint8_t k = 0; k < 5; k++) tft.fillCircle(CX - 28 + k * 14, CY + 24, 4, k == spinA ? ACC : LINE);
}
#else
static uint16_t spinCol[5];
static void spinTick(uint8_t) {
  arc(spinA, spinA + 12, LINE);              // хвост уходит
  spinA += 12; if (spinA >= 360) spinA -= 360;
  for (uint8_t k = 0; k < 5; k++) arc(spinA + k * 24, spinA + k * 24 + 24, spinCol[k]);
}
#endif
static void drawReadWait() {
  screen = SC_RWAIT;
  rcInit();                                           // свежий жёсткий сброс RC522 перед каждым READ / WRITE
  rgbSet(RGB_BLINK, 0x00FF00UL);                      // ожидание и чтение метки: мигает зелёным
  tft.fillScreen(BG);
  header(PSTR("READ TAG"), HL);
  ringTrack();
  tft.drawRoundRect(CX - 22, CY - 6, 45, 33, 5, FG); tft.drawRoundRect(CX - 21, CY - 5, 43, 31, 4, FG);
#if COMPACT_UI
  for (uint8_t r = 10; r <= 26; r += 8) wave(CX, CY - 8, r, ACC);
#else
  for (uint8_t r = 10; r <= 26; r += 8) arcC(CX, CY - 8, 305, 415, 2 * r, 2 * r - 4, ACC);
#endif
  tft.fillCircle(CX, CY + 9, 3, FG);
  TP(85, 206, "Place tag", FL, FG);
  TP(85, 224, "on the reader", FS, DIM);
  hints(HS_WAIT);
  sndStart();
}
static void bigInner(const char* l1p, bool pgm1, const char* l2p, bool pgm2) {
  // бренд/материал крупно (экраны результата чтения)
  if (pgm1) strcpy_P(sbuf, l1p); else strcpy(sbuf, l1p);
  text(CX, CY - 17, sbuf, fitF(sbuf, 112, FL), FG);
  if (pgm2) strcpy_P(sbuf, l2p); else strcpy(sbuf, l2p);
  text(CX, CY + 18, sbuf, fitF(sbuf, 112, FL), HL);
}
static void readErr(uint8_t r) {
  rgbErr();
#if COMPACT_UI
  ringFull(mix565(ERRC, BG, 141), false);
  badge(CX, CY - 12, 18, ERRC, B_X);
  const char *w, *l2 = 0;                             // причина - в кольце (w), снизу только то, что делать дальше
  switch (r) {
    case R_TYPE:  w = PSTR("Not 1K");   l2 = PSTR("Use MIFARE 1K"); break;
    case R_UID7:  w = PSTR("7b UID");   l2 = PSTR("Use 4B UID"); break;
    case R_KEY:   w = PSTR("Locked");   l2 = PSTR("Unknown keys"); break;
    case R_BLANK: w = PSTR("Blank");    l2 = PSTR("Empty - WRITE it"); break;
    case R_BADDATA: w = PSTR("Bad data"); l2 = PSTR("Unknown format"); break;
    default:      w = PSTR("No tag"); break;
  }
  textP(CX, CY + 24, w, FM, FG);
  if (l2) textP(85, 210, l2, FM, ERRC);
#else
  arc(0, 360, mix565(ERRC, BG, 141));
  tft.fillCircle(CX, CY, R - RW, PANEL);
  badge(CX, CY - 12, 18, ERRC, B_X);
  const char *w, *l1, *l2;
  switch (r) {
    case R_TYPE:  w = PSTR("Not 1K");   l1 = PSTR("Not MIFARE 1K");   l2 = PSTR("Use MIFARE Classic 1K"); break;
    case R_UID7:  w = PSTR("7b UID");   l1 = PSTR("7-byte UID tag");  l2 = PSTR("Use a 4-byte UID tag"); break;
    case R_KEY:   w = PSTR("Locked");   l1 = PSTR("Not a CFS tag");   l2 = PSTR("Unknown keys"); break;
    case R_BLANK: w = PSTR("Blank");    l1 = PSTR("Blank tag");       l2 = PSTR("No CFS data - WRITE it"); break;
    case R_BADDATA: w = PSTR("Bad data"); l1 = PSTR("Not CFS data");  l2 = PSTR("Unknown format"); break;
    default:      w = PSTR("No tag");   l1 = PSTR("No tag / read error"); l2 = PSTR("Not a CFS tag or moved"); break;
  }
  textP(CX, CY + 24, w, FL, FG);
  textP(85, 206, l1, FM, ERRC);
  textP(85, 224, l2, FS, DIM);
#endif
  tft.fillRoundRect(8, 262, 154, 31, 10, HL);
  TP(85, 277, "READ AGAIN", FM, WHITE);
}
static void readResult() {
  const uint8_t* p = bufPlain;
  uint8_t sm = (p[28] - '0') * 10 + (p[29] - '0');
  int16_t m = -1;
  if (sm < NMATS && memcmp_P(p + 12, MATS[sm].id, 5) == 0) m = sm;
  else for (uint8_t i = 0; i < NMATS; i++) if (memcmp_P(p + 12, MATS[i].id, 5) == 0) { m = i; break; }
  uint32_t rgb = 0;
  for (uint8_t i = 18; i < 24; i++) { uint8_t c = p[i]; rgb = (rgb << 4) | (c <= '9' ? c - '0' : (c | 0x20) - 'a' + 10); }
  uint8_t ci = colIdx(rgb);
  rgbSet(RGB_ON, rgb);                                // горит прочитанным цветом
  header(PSTR("TAG READ"), HL);
  ringFull(c565(rgb), needEdge(rgb));
  tft.fillCircle(CX, CY, R - RW, PANEL);
  if (m >= 0) {
    saveOp('R', m, rgb);
    char b[14]; vendorName(matVendor(m)); strcpy(b, sbuf);
    bigInner(b, false, MATS[m].name, true);
  } else bigInner(PSTR("Unknown"), true, PSTR("?"), true);
  idLine((const char*)p + 12);
  text(85, 212, sbuf, FL, FG);
  colLine(ci, rgb);
  text(85, 240, sbuf, fitF(sbuf, 160, FM), colText(rgb));
  tft.fillRoundRect(8, 262, 154, 31, 10, HL);
  TP(85, 277, "READ", FL, WHITE);
}
static void doReadFlow() {
  // метка найдена: экран "Reading..." со спиннером, затем результат / ошибка
  tft.fillCircle(CX, CY, R - RW, PANEL);
  tft.fillRect(0, 195, W, 104, BG);
  TP(CX, CY, "Reading...", FL, FG);
  TP(85, 206, "Keep the tag still", FM, FG);
  hints(HS_NONE);
#if COMPACT_UI
  spinA = 0;
#else
  for (uint8_t k = 0; k < 5; k++) spinCol[k] = mix565(ACC, PANEL, (4 - k) * 51);
  spinA = 200;
#endif
  uint32_t t0 = millis();
  uint8_t r = doRead(spinTick);
  endCard();
  while (millis() - t0 < 700) { spinTick(0); delay(40); }
  screen = SC_RRES;
  tft.fillRect(0, 195, W, 104, BG);
  if (r == R_OK) readResult(); else readErr(r);
  hints(HS_RES);
  if (r == R_OK) sndReadOk(); else sndErr();
  wake();                                             // результат - на полной яркости, простой считается заново
}

// ---------- write
static uint16_t selCol() { return c565(colRGB(selC)); }
static void wLine(bool mat) {
  int16_t y = mat ? CY + 16 : CY - 15;
  tft.fillRect(CX - 56, y - 13, 113, 27, PANEL); tft.fillRect(CX - 60, y - 6, 121, 13, PANEL);   // внутри кольца (+ место под стрелки)
  if (mat) matName(selM); else vendorName(selV);
  bool single = vendMats(selV) == 1;
  bool on = !writing && screen == SC_WRITE && wFocus == (mat ? F_MAT : F_BRAND) && !(mat && single);
  uint8_t f;
  if (on) f = textW(sbuf, FL) <= 99 ? FL : textW(sbuf, FM) <= 104 ? FM : FS;
  else if (mat || writing) f = fitF(sbuf, 110, FL);   // материал всегда крупно; на анимации/результате и бренд
  else f = fitF(sbuf, 108, FM);
  uint16_t col = mat ? HL : FG;
  text(CX, y, sbuf, f, col);
  if (on) {
    int16_t tw = textW(sbuf, f) / 2 + 3;
#if COMPACT_UI
    tri(CX - tw - 4, y, 1, false, 4, 5, col);              // ◀ ▶ линиями
    tri(CX + tw + 4, y, -1, false, 4, 5, col);
#else
    tft.fillTriangle(CX - tw - 4, y, CX - tw, y - 5, CX - tw, y + 5, col);
    tft.fillTriangle(CX + tw + 4, y, CX + tw, y - 5, CX + tw, y + 5, col);
#endif
  }
}
static void wColLine() {
  tft.fillRect(0, 195, W, 27, BG);
  colName(selC);
  text(85, 201, sbuf, FM, colText(colRGB(selC)));
  char* e = hex6(sbuf, colRGB(selC));
  *e++ = ' '; *e++ = ' '; itoa(selC + 1, e, 10); strcat_P(sbuf, PSTR("/")); itoa(NCOL, sbuf + strlen(sbuf), 10);
  text(85, 215, sbuf, FS, DIM);
}
static void wStrip() {
  tft.fillRect(0, 222, W, 36, BG);
  if (!writing && wFocus == F_COL && screen == SC_WRITE)
#if COMPACT_UI
    tri(85, 232, -1, true, 8, 7, theme ? 0x0000 : WHITE);   // ▼ линиями
#else
    tft.fillTriangle(85, 232, 78, 224, 92, 224, theme ? 0x0000 : WHITE);
#endif
  for (int8_t k = -3; k <= 3; k++) {
    uint16_t c = c565(colRGB((selC + k + NCOL) % NCOL));
    int16_t x = 85 + k * 22; uint8_t r = k ? 7 : 10;
    if (writing && k) c = mix565(c, BG, 154);
    tft.fillCircle(x, 246, r, c);
    if (k) tft.drawCircle(x, 246, r, theme ? DIM : LINE);
    else { tft.drawCircle(x, 246, 10, FG); tft.drawCircle(x, 246, 9, FG); }
  }
}
static void wBtn(uint8_t st) {      // 0 рамка, 1 в фокусе, 2 нажата
  tft.fillRect(6, 260, 158, 36, BG);
  if (st == 2) {
    tft.fillRoundRect(8, 264, 154, 29, 10, mix565(HL, 0x0000, 77)); tft.drawRoundRect(8, 264, 154, 29, 10, HL);
    TP(85, 279, "WRITE", FL, WHITE);
  } else if (st == 1) {
    tft.fillRoundRect(8, 262, 154, 31, 10, HL);
    TP(85, 277, "WRITE", FL, WHITE);
  } else {
    tft.drawRoundRect(8, 262, 154, 31, 10, HL); tft.drawRoundRect(9, 263, 152, 29, 9, HL);
    TP(85, 277, "WRITE", FL, HL);
  }
}
static void wElem(uint8_t e) {
  if (e == F_BRAND) wLine(false);
  else if (e == F_MAT) wLine(true);
  else if (e == F_COL) wStrip();
  else wBtn(wFocus == F_BTN);
}
#if COMPACT_UI
static void wRing() {                 // кольцо выбранного цвета (вход в WRITE, смена цвета): светодиод горит этим цветом
  rgbSet(RGB_ON, colRGB(selC));
  ringFull(selCol(), needEdge(colRGB(selC)));      // диск внутри перекрашен - бренд и материал рисуем заново
  wLine(false); wLine(true);
}
#else
static bool lastEdge;
static void wRing() {                 // кольцо выбранного цвета (вход в WRITE, смена цвета): светодиод горит этим цветом
  rgbSet(RGB_ON, colRGB(selC));
  bool e = needEdge(colRGB(selC));
  if (e || lastEdge) edges(0, 360, e);
  arc(0, 360, selCol());
  lastEdge = e;
}
#endif
static void drawWrite() {
  screen = SC_WRITE; writing = false;
  tft.fillScreen(BG);
  header(PSTR("WRITE TAG"), HL);
  tft.fillCircle(CX, CY, R - RW, PANEL);
#if COMPACT_UI
  wRing();
#else
  lastEdge = true; wRing();
#endif
  wLine(false); wLine(true); wColLine(); wStrip(); wBtn(wFocus == F_BTN); hints(HS_NAV);
}
static void wFocusTo(uint8_t nf) {
  uint8_t of = wFocus; wFocus = nf;
  wElem(of); wElem(nf);
}

// ---------- writing animation
#if !COMPACT_UI
static int16_t headA;
#define HEAD_R2 (2 * R - RW)          // средний радиус кольца
static void moveHead(int16_t a1) {
  int16_t a0 = headA;
  uint32_t rgb = colRGB(selC); bool e = needEdge(rgb); uint16_t col = c565(rgb);
  edges(a0 - 7, a0 + 7, false);
  if (a0 < 7) arc(a0 - 7, 0, LINE);
  int16_t s = a0 < 7 ? 0 : a0 - 7;
  if (e) edges(s, a1, true);
  arc(s, a1, col);
  if (a1 < a0 + 7) arc(a1, a0 + 7, LINE);
  int16_t x, y; ringPoint(a1, HEAD_R2, &x, &y);
  tft.fillCircle(x, y, 6, col); tft.drawCircle(x, y, 6, e ? DIM : BG);
  headA = a1;
}
#endif
static void wBar(uint8_t n) {         // полоса вместо кнопки: "Block n/6"
  tft.fillRect(6, 260, 158, 36, BG);
  tft.fillRoundRect(8, 262, 154, 31, 10, PANEL); tft.drawRoundRect(8, 262, 154, 31, 10, LINE);
  if (n) tft.fillRoundRect(11, 265, 148 * n / 6, 25, 8, theme ? mix565(OKC, BG, 141) : OKD);
  if (n) { strcpy_P(sbuf, PSTR("Block n/6")); sbuf[6] = '0' + n; }
  else strcpy_P(sbuf, PSTR("Place tag..."));
  text(85, 277, sbuf, FM, FG);
}
static void wStep(uint8_t n) {
#if COMPACT_UI
  wBar(n);                            // прогресс - только полоса "Block n/6" (кольцо остаётся серой дорожкой)
#else
  int16_t t = n * 60;
  while (headA < t) { int16_t a = headA + 15; moveHead(a > t ? t : a); }
  wBar(n);
#endif
}
// ---------- results
static void resultBase(const char* title, uint16_t tc) {
  tft.fillScreen(BG);
  header(title, tc);
  ringTrack();
  writing = true;              // внутренние строки без стрелок
}
static void colLineSel() { colLine(selC, colRGB(selC)); }
// DONE: две кнопки. 0 = WRITE SAME (сразу запись тех же значений), 1 = WRITE OTHER (назад в WRITE). TAP - фокус, HOLD - нажать
static uint8_t okF;
static void okBtn(uint8_t i) {
  int16_t y = i ? 263 : 231; bool f = okF == i; uint16_t c = f ? WHITE : HL;
  tft.fillRect(6, y - 2, 158, 30, BG);
  if (f) tft.fillRoundRect(8, y, 154, 26, 10, HL);
  else { tft.drawRoundRect(8, y, 154, 26, 10, HL); tft.drawRoundRect(9, y + 1, 152, 24, 9, HL); }
  if (i) TP(85, y + 13, "WRITE OTHER", FM, c); else TP(85, y + 13, "WRITE SAME", FM, c);
}
static void drawWOk() {
  screen = SC_WOK;
  rgbSet(RGB_ON, colRGB(selC));
  resultBase(PSTR("DONE"), HL);
  ringFull(selCol(), needEdge(colRGB(selC)));
  wLine(false); wLine(true);
#if COMPACT_UI
  badge(136, 161, 15, OKC, B_CHECK);                  // "OK" на кольце справа внизу (заголовок DONE уже говорит, что записано)
  char id[6]; strcpy_P(id, MATS[selM].id); idLine(id);
  text(85, 200, sbuf, FM, FG);
  colLineSel(); text(85, 218, sbuf, fitF(sbuf, 160, FM), colText(colRGB(selC)));
#else
  int16_t x, y; ringPoint(135, 2 * (R - 4), &x, &y);
  badge(x, y, 15, OKC, B_CHECK);
  TP(85, 203, "Written OK", FM, OKC);
  char id[6]; strcpy_P(id, MATS[selM].id); idLine(id);
  text(85, 224, sbuf, FL, FG);
  colLineSel(); text(85, 245, sbuf, FS, colText(colRGB(selC)));
#endif
  okF = 0; okBtn(0); okBtn(1);
  hints(HS_DONE);
}
static void drawWErr(uint8_t r) {
  screen = SC_WERR;
  rgbErr();
  resultBase(PSTR("WRITE FAILED"), ERRC);
#if COMPACT_UI
  ringFull(mix565(ERRC, BG, 141), false);
  wLine(false); wLine(true);
  badge(136, 161, 13, ERRC, B_EXCL);
  const char* m = 0;                                  // одна строка: что случилось (куда писали - в полосе из 6 блоков)
  switch (r) {
    case R_TYPE:  m = PSTR("Use MIFARE 1K"); break;
    case R_UID7:  m = PSTR("Use 4-byte UID tag"); break;
    case R_KEY:   m = PSTR("Unknown tag keys"); break;
    case R_FOREIGN: m = PSTR("Tag has other data"); break;
    case R_NOTAG: m = PSTR("No tag found"); break;
  }
  if (m) textP(85, 208, m, FM, ERRC);
  else {
    strcpy_P(sbuf, r == R_BADDATA ? PSTR("Verify fail n/6") : PSTR("Lost at block n/6"));
    sbuf[strlen(sbuf) - 3] = '0' + failStep;
    text(85, 208, sbuf, FM, ERRC);
    for (uint8_t k = 1; k <= 6; k++)                  // 6 блоков: записаны - зелёные, сбой - красный, остальные - серые
      tft.fillRect(15 + (k - 1) * 24, 220, 20, 8, k < failStep ? OKC : k == failStep ? ERRC : LINE);
  }
  colLineSel(); text(85, 242, sbuf, fitF(sbuf, 160, FM), colText(colRGB(selC)));
#else
  int16_t a = (failStep - 1) * 60; if (a < 14) a = 14;
  uint32_t rgb = colRGB(selC);
  if (needEdge(rgb)) edges(0, a - 4, true);
  arc(0, a - 4, c565(rgb));
  arc(a - 4, a, ERRC);
  arc(a + 10, 360, mix565(ERRC, BG, 179));
  wLine(false); wLine(true);
  int16_t x, y; ringPoint(a + 5, 2 * (R - 4), &x, &y);
  badge(x, y, 13, ERRC, B_EXCL);
  const char* l2 = PSTR("Hold the tag still and retry");
  switch (r) {
    case R_TYPE:  TP(85, 212, "Not MIFARE Classic 1K", FS, ERRC); l2 = PSTR("Use a CFS / MF1K tag"); break;
    case R_UID7:  TP(85, 212, "7-byte UID tag", FS, ERRC); l2 = PSTR("Use a 4-byte UID tag"); break;
    case R_KEY:   TP(85, 212, "Unknown tag keys", FS, ERRC); l2 = PSTR("Tag not changed"); break;
    case R_FOREIGN: TP(85, 212, "Tag has other data", FS, ERRC); l2 = PSTR("Not changed - use blank"); break;
    case R_NOTAG: TP(85, 212, "No tag found", FS, ERRC); l2 = PSTR("Place tag and retry"); break;
    default:
      strcpy_P(sbuf, r == R_BADDATA ? PSTR("Verify failed at n/6") : PSTR("Tag lost at block n/6"));
      sbuf[strlen(sbuf) - 3] = '0' + failStep;
      text(85, 212, sbuf, FS, ERRC);
  }
  textP(85, 227, l2, FS, DIM);
  colLineSel(); text(85, 244, sbuf, FS, colText(colRGB(selC)));
#endif
  tft.fillRoundRect(8, 262, 154, 31, 10, ERRC);
  TP(85, 277, "RETRY", FL, WHITE);
  hints(HS_RES);
}
static void writeFlow() {
  rcInit();                                           // свежий жёсткий сброс RC522 перед каждым READ / WRITE
  if (screen == SC_WRITE) { wBtn(2); delay(120); }
  else drawWrite();                                   // RETRY / AGAIN
  writing = true;
#if COMPACT_UI
  ringTrack();                                        // кольцо -> серая дорожка
#else
  edges(0, 360, false); arc(0, 360, LINE); lastEdge = false;   // кольцо -> серая дорожка
  headA = 0; moveHead(0);
#endif
  wLine(false); wLine(true); wStrip(); wBar(0);
  hints(HS_CANCEL);
  rgbSet(RGB_BLINK, colRGB(selC));                    // ожидание и запись: мигает выбранным цветом
  sndStart();
  uint32_t t0 = millis();
  bool got = false, junk = false;
  while (millis() - t0 < WRITE_WAIT_MS) {
    uint8_t ev = btnStep((~PIND >> 2) & ((1 << BUTTONS) - 1), millis());
    if (ev == EV_BACK) { wake(); drawWrite(); return; }
    if (cardPresent()) {
      if (tagOk()) { got = true; break; }
      if (!junk) { junk = true; tft.fillRoundRect(11, 265, 148, 25, 8, PANEL); TP(85, 277, "Not 1K tag - ignored", FS, ERRC); }
      endCard();
    }
    delay(15);
  }
  uint8_t r = R_NOTAG;
  if (got) {
    hints(HS_NONE); r = doWrite(wStep); endCard();
#if HIST_ON_ATTEMPT
    saveOp('W', selM, colRGB(selC));                    // попытка записи (и неудачная): материал и цвет в HISTORY; подряд одинаковые не дублируются
#endif
  }
  if (r == R_OK) {
    EEPROM.update(EE_MAGIC, MAGIC_V);
#if !HIST_ON_ATTEMPT
    saveOp('W', selM, colRGB(selC));
#endif
    EEPROM.update(EE_LASTM, selM); EEPROM.update(EE_LASTC, selC);
    delay(250);
    drawWOk(); sndWriteOk();
  } else { if (r == R_NOTAG) failStep = 1; drawWErr(r); sndErr(); }
  wake();
}

// ---------- общие помощники вертикальных списков (HISTORY и COLOURS)
#define HY0 24
// полоса прокрутки справа: n строк всего, rows видно, top - первая видимая, h - высота списка
static void sBar(uint8_t top, uint8_t n, uint8_t rows, int16_t h) {
  int16_t th = h, sp = n - rows;
  if (sp > 0) th = h * rows / n; else sp = 1;
  tft.fillRect(164, HY0, 3, h, LINE);
  tft.fillRect(164, HY0 + (uint16_t)(h - th) * top / sp, 3, th, DIM);
}
// курсор вниз (NEXT) / вверх (PREV, 2x) по кругу; окно прокручивается за курсором. true = окно сдвинулось (перерисовать список)
#if ENABLE_COLPICK
  #define LM_NOINL __attribute__((noinline))   // общий для HISTORY и COLOURS - один экземпляр
#else
  #define LM_NOINL                              // только HISTORY: встраивается (меньше флеша)
#endif
static bool LM_NOINL listMove(uint8_t ev, uint8_t& sel, uint8_t& top, uint8_t n, uint8_t rows) {
  uint8_t t = top;
  sel = (sel + (ev == EV_NEXT ? 1 : n - 1)) % n;
  if (sel < top) top = sel; else if (sel >= top + rows) top = sel - rows + 1;
  return t != top;
}

#if ENABLE_COLPICK
// ---------- COLOURS: вертикальный список всех цветов (TAP на поле цвета в WRITE; 2x там - вверх к материалу/бренду). TAP вниз, 2x вверх, HOLD = выбрать -> WRITE
#define CROWS 8
#define CRH 34
#define CLH (CROWS * CRH - 4)
#define CMID 3                                // курсор всегда в 4-й строке (центр); список ездит под ним по кругу
static uint8_t cSel;
static void __attribute__((noinline)) cRow(uint8_t r) {          // r - строка экрана 0..CROWS-1
  uint8_t i = (uint8_t)(cSel + NCOL + r - CMID) % NCOL;
  int16_t y = HY0 + r * CRH; bool f = r == CMID; uint16_t bc = f ? HL : LINE;
  tft.fillRoundRect(4, y, 157, CRH - 4, 8, bc); tft.fillRoundRect(4 + 1 + f, y + 1 + f, 155 - 2 * f, CRH - 6 - 2 * f, 7, PANEL);   // рамка 1 px, у курсора 2 px
  Op o; o.rgb = colRGB(i);
  colDot(12, y + 15, 9, f ? FL : FM, o);
}
static void cList() {
  for (uint8_t r = 0; r < CROWS; r++) cRow(r);
  sBar(cSel, NCOL + CROWS - 1, CROWS, CLH);                          // ползунок: 0 = первый цвет, низ = последний
}
static void drawCol() {
  screen = SC_COL;
  cSel = selC;                                                       // курсор сразу на текущем цвете, в центре
  tft.fillScreen(BG);
  header(PSTR("COLOURS"), HL);
  cList(); hints(HS_MENU);
}
static void onCol(uint8_t ev) {
  if (ev == EV_BACK) ev = EV_PREV;                                     // 2x = вверх по списку
  if (ev == EV_NEXT || ev == EV_PREV) {
    cSel = (cSel + (ev == EV_NEXT ? 1 : NCOL - 1)) % NCOL;
    cList();                                                           // курсор стоит, список сдвигается на 1 строку
    rgbSet(RGB_ON, colRGB(cSel));                                      // светодиод показывает цвет под курсором
  } else if (ev == EV_OK) { selC = cSel; wFocus = F_COL; drawWrite(); }   // выбор -> WRITE, фокус на цвете
}
#endif

#if ENABLE_HISTORY
// ---------- history (HIST_CAP последних операций, по умолчанию 20)
#define HSTR2(x) #x
#define HSTR(x) HSTR2(x)
#define HROWS 4
#define HRH 68
#define HBH 32   // высота < BACK (половина карточки)
static uint8_t hSel, hTop, hN;           // hSel: 0 = < BACK, 1..hN - записи
static void hRow(uint8_t i) {
  int16_t y = HY0 + (i - hTop) * HRH; if (!hTop && i) y -= HRH - 4 - HBH;   // под < BACK карточки поднимаются
  bool f = i == hSel; uint16_t bc = f ? HL : LINE; int16_t h = i ? HRH - 4 : HBH; uint8_t r = i ? 9 : 8;
  tft.fillRoundRect(4, y, 157, h, r, PANEL); tft.drawRoundRect(4, y, 157, h, r, bc);
  if (f) tft.drawRoundRect(5, y + 1, 155, h - 2, r - 1, bc);
  if (!i) { TP(82, y + 16, "< BACK", FL, f ? HL : FG); return; }
  Op o; histGet(i - 1, o);
  tft.fillRoundRect(10, y + 6, 24, 34, 6, o.op == 'R' ? RDC : HL);
  sbuf[0] = o.op; sbuf[1] = 0; text(22, y + 23, sbuf, FL, WHITE);
  vendorName(matVendor(o.m)); text(40, y + 12, sbuf, FM, DIM, 0);
  matName(o.m); text(40, y + 31, sbuf, fitF(sbuf, 118, FL), FG, 0);
  colDot(12, y + 50, 5, FM, o);
}
#define HLH (HROWS * HRH - 4)
static void hList() {
  tft.fillRect(0, HY0, 163, HLH, BG);                                   // высота строк зависит от того, виден ли < BACK
  for (uint8_t i = hTop; i < hTop + HROWS && i <= hN; i++) hRow(i);
  sBar(hTop, hN + 1, HROWS, HLH);                                       // полоса прокрутки
}
static void drawHist() {
  screen = SC_HIST;
  Op o;
  for (hN = 0; hN < NHIST; hN++) { histGet(hN, o); if (!o.op) break; }
  hSel = 1; hTop = 0;
  tft.fillScreen(BG);
  strcpy_P(sbuf, PSTR("HISTORY  ")); itoa(hN, sbuf + 9, 10); strcat_P(sbuf, PSTR("/" HSTR(NHIST)));
  tft.fillRect(0, 0, W, 21, PANEL); text(85, 10, sbuf, FM, HL);
  hList(); hints(HS_MENU);
}
static void onHist(uint8_t ev) {
  if (ev == EV_BACK) ev = EV_PREV;                                     // 2x = вверх по списку
  if (ev == EV_NEXT || ev == EV_PREV) {
    uint8_t o = hSel;
    if (listMove(ev, hSel, hTop, hN + 1, HROWS)) hList(); else { hRow(o); hRow(hSel); }
  } else if (ev == EV_OK && !hSel) drawMenu();                         // HOLD на < BACK
  else if (ev == EV_OK) {                                              // -> WRITE с параметрами записи
    Op o; histGet(hSel - 1, o);
    selM = o.m; selV = matVendor(o.m); selC = colNear(o.rgb);       // точный цвет палитры -> он сам (расстояние 0)
    wFocus = F_BTN; drawWrite();                                    // фокус сразу на WRITE; TAP/2x -> к полям, правка разрешена
  }
}

#endif   // ENABLE_HISTORY

// ------------------------------------------------ input dispatch
static void onWrite(uint8_t ev) {
  bool single = vendMats(selV) == 1;
  if (ev == EV_NEXT || ev == EV_PREV) {
    int8_t d = ev == EV_NEXT ? 1 : -1;
    if (wFocus == F_BRAND) { selV = stepV(selV, d); firstMat(); wLine(false); wLine(true); }
    else if (wFocus == F_MAT) { stepMat(d); wLine(true); }
#if ENABLE_COLPICK
    else if (wFocus == F_COL) drawCol();                               // TAP на цвете -> вертикальный список всех цветов (COLOURS)
#else
    else if (wFocus == F_COL) { selC = (selC + NCOL + d) % NCOL; wRing(); wColLine(); wStrip(); }
#endif
    else wFocusTo(F_BRAND);                                            // TAP на кнопке WRITE -> к полям (после HISTORY фокус на WRITE)
  } else if (ev == EV_OK) {
    if (wFocus == F_BTN) writeFlow();
    else wFocusTo(wFocus == F_BRAND && single ? F_COL : wFocus + 1);
  } else if (ev == EV_BACK) {
    if (wFocus == F_BRAND) drawMenu();
    else wFocusTo(wFocus == F_COL && single ? F_BRAND : wFocus - 1);
  }
}
static void onEvent(uint8_t ev) {
  if (screen == SC_MENU) {
    if (ev == EV_BACK) ev = EV_PREV;                                   // 2x = курсор вверх (1x = вниз), по кругу
    if (ev == EV_NEXT || ev == EV_PREV) {
      uint8_t o = menuFocus; menuFocus = (menuFocus + (ev == EV_NEXT ? 1 : MENU_N - 1)) % MENU_N;
#if ENABLE_HISTORY
      if (o == 3 || menuFocus == 3) lastCard();
      if (o < 3) menuItem(o);
      if (menuFocus < 3) menuItem(menuFocus);
#else
      menuItem(o); menuItem(menuFocus);
#endif
    } else if (ev == EV_OK) {
      if (menuFocus != 2) EEPROM.update(EE_LASTOP, menuFocus);       // запомнить операцию (пишется только при смене; THEME не операция)
#if ENABLE_HISTORY
      if (menuFocus == 3) { Op o; histGet(0, o); if (o.op) drawHist(); }
      else
#endif
      if (menuFocus == 0) drawReadWait();
      else if (menuFocus == 1) { wFocus = F_BRAND; wInit(); drawWrite(); }
      else { setTheme(theme ^ 1); EEPROM.update(EE_THEME, theme); drawMenu(); }
    }
  } else if (screen == SC_WRITE) onWrite(ev);
#if ENABLE_HISTORY
  else if (screen == SC_HIST) onHist(ev);
#endif
#if ENABLE_COLPICK
  else if (screen == SC_COL) onCol(ev);
#endif
  else if (screen == SC_WOK && ev == EV_NEXT) { okF ^= 1; okBtn(0); okBtn(1); }
  else if (ev == EV_BACK) drawMenu();
  else if (ev == EV_OK) {
    if (screen == SC_RRES) drawReadWait();
    else if (screen == SC_WOK) { wFocus = F_BTN; if (okF) drawWrite(); else writeFlow(); }   // WRITE OTHER: в WRITE на кнопке; WRITE SAME: сразу запись
    else if (screen == SC_WERR) writeFlow();
  }
}

#if ENABLE_HISTORY
// Номера записей кольца зависят от HIST_CAP: если его поменяли в materials.h, кольцо очищаем (иначе старые записи перепутались бы).
// EEPROM после прошивки с историей на 20 записей (байт 13 = 0xFF) и HIST_CAP == 20 остаётся как есть.
static void histInit() {
  uint8_t c = EEPROM.read(EE_CAP);
  if (c == HIST_CAP) return;
  if (!(c == 0xFF && HIST_CAP == 20)) for (uint16_t a = EE_HHEAD; a < 1024; a++) EEPROM.update(a, 0xFF);
  EEPROM.update(EE_CAP, HIST_CAP);
}
#endif

void setup() {
  pinMode(TFT_CS, OUTPUT); digitalWrite(TFT_CS, HIGH);     // оба CS в 1 до начала работы SPI
  pinMode(RC_SS, OUTPUT); digitalWrite(RC_SS, HIGH);
#if ENABLE_BUZZER
  digitalWrite(BUZZ_PIN, LOW); pinMode(BUZZ_PIN, OUTPUT);  // сразу LOW, без "щелчка"
#endif
#if ENABLE_AUTODIM
  pinMode(TFT_BLK, OUTPUT); digitalWrite(TFT_BLK, HIGH);   // подсветка 100%
#endif
#if ENABLE_RGB
#if RGB_COMMON_ANODE
  PORTC |= 7;                            // сначала уровень "выкл." (общий анод - HIGH), потом выходы
#endif
  DDRC |= 7;
#ifndef SIM_HOST
  TCCR2A = _BV(WGM21); TCCR2B = _BV(CS22); OCR2A = 62; TIMSK2 = _BV(OCIE2A);   // Timer2 CTC: 16 МГц / 64 / 63 = 4 кГц
#endif
#endif
  for (uint8_t p = 2; p < 2 + BUTTONS; p++) pinMode(p, INPUT_PULLUP);
  SPI.begin();
  delay(100);                                              // холодный старт: 3.3 В и кварц RC522 должны выйти на режим
  rcInit();
  tft.init(170, 320);
  tft.setSPISpeed(TFT_SPI_HZ);
  tft.setRotation(TFT_ROTATION);
  setTheme(EEPROM.read(EE_THEME) == 1 ? 1 : 0);
#if ENABLE_HISTORY
  histInit();
#endif
  { uint8_t f = EEPROM.read(EE_LASTOP); menuFocus = (f < MENU_N && f != 2) ? f : 1; }   // курсор на последней операции
  drawMenu();
#if ENABLE_AUTODIM
  lastActMs = millis();
#endif
}

void loop() {
  static uint32_t tPoll;
#if ENABLE_AUTODIM
  uint8_t mask = (~PIND >> 2) & ((1 << BUTTONS) - 1);
  static bool swallow;                   // нажатие разбудило экран: кнопку игнорируем до отпускания
  static uint32_t tRel;
  uint32_t now = millis();
  if (mask) {
    if (blk != 255) swallow = true;      // тёмный экран: только разбудить, пункт меню не нажимать
    wakeAt(now);                         // на полной яркости нажатие просто продлевает работу (без повторного millis()!)
  }
  if (swallow) {
    if (mask) tRel = now;
    else if (now - tRel > 2 * DEBOUNCE_MS) swallow = false;   // отпущена (с антидребезгом)
    mask = 0;
  }
  if (screen == SC_RWAIT) lastActMs = now;                  // ожидание метки READ: экран не гаснет
  uint32_t idle = now - lastActMs;
  if (idle >= SLEEP_MS) blkSet(0);
  else if (idle >= DIM_MS) blkSet(BLK_DIM);
  uint8_t ev = btnStep(mask, millis());
#else
  uint8_t ev = btnStep((~PIND >> 2) & ((1 << BUTTONS) - 1), millis());
#endif
  if (ev) onEvent(ev);
  if (screen == SC_RWAIT && millis() - tPoll > 80) {
    tPoll = millis();
    if (cardPresent()) doReadFlow();
  }
}

// Свой main(): стандартный из ядра Arduino после каждого loop() опрашивает Serial (serialEventRun),
// из-за этого во флеш попадает весь HardwareSerial (~0.7 КБ флеша и 157 байт ОЗУ), а Serial здесь не нужен.
int main() {
  init();
  setup();
  for (;;) loop();
}
