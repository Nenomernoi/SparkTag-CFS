// tft_lite.h - компактный драйвер ST7789 (SPI) с теми же именами функций, что у Adafruit_GFX.
// Зачем свой: Adafruit_ST7789 + GFX + BusIO (тянет Wire/I2C) занимают ~14.5 КБ из 30 КБ флеша Nano,
// вместе с RC522, AES и интерфейсом это не влезает. Здесь ~2.5 КБ. Шрифты - формат Adafruit GFXfont.
#pragma once
#include <Arduino.h>
#include <SPI.h>
#ifndef COMPACT_UI
#define COMPACT_UI 0     // 1 = Full logic: без fillTriangle (треугольники рисуются линиями, см. ui.h)
#endif
// пины CS/DC зашиты: CS D9 = PB1, DC D8 = PB0 (как на схеме)
#define DC_LO (PORTB &= ~_BV(0))
#define DC_HI (PORTB |= _BV(0))

// моноширинный шрифт (генерирует tools/make_fonts.py): битмапы глифов сплошным потоком бит, таблица по 2 байта на глиф
// (w<<4 | h>>1, (h&1)<<7 | dx<<5 | dy); смещение битмапа не хранится - это сумма w*h предыдущих глифов
typedef struct { const uint8_t* bitmap; const uint8_t* glyph; uint8_t first, last, adv; int8_t xb, yb; } MonoFont;

class TftLite {
 public:
  TftLite(uint8_t cs, uint8_t dc, uint8_t rst) : _cs(cs), _dc(dc), _rst(rst), _hz(8000000UL) {}
  int16_t width() const { return _w; }
  int16_t height() const { return _h; }
  void setSPISpeed(uint32_t hz) { _hz = hz; }

  // w/h - физическое разрешение (170x320). Смещение окна для 170-пиксельной матрицы на контроллере 240x320 = 35.
  void init(uint16_t w, uint16_t h) {
    _w = w; _h = h; _xo = (240 - w) / 2; _yo = (320 - h) / 2;
    pinMode(_cs, OUTPUT); digitalWrite(_cs, HIGH);
    pinMode(_dc, OUTPUT); DC_HI;
    pinMode(_rst, OUTPUT);
    digitalWrite(_rst, HIGH); delay(10); digitalWrite(_rst, LOW); delay(10); digitalWrite(_rst, HIGH); delay(150);
    cmd(0x01); delay(150);                 // SWRESET
    cmd(0x11); delay(120);                 // SLPOUT
    cmd(0x3A); dat(0x55);                  // COLMOD 16 bit
    setRotation(0);
    cmd(0x21);                             // INVON (IPS-матрицы ST7789 почти все требуют инверсию)
    cmd(0x13); delay(10);                  // NORON
    cmd(0x29); delay(50);                  // DISPON
  }
  void setRotation(uint8_t r) {            // 0 = портрет, 2 = портрет на 180 градусов
    cmd(0x36); dat((r & 2) ? 0xC0 : 0x00);
  }
  void invertDisplay(bool i) { cmd(i ? 0x21 : 0x20); }

  void fillRect(int16_t x, int16_t y, int16_t w, int16_t h, uint16_t c) {
    if (x < 0) { w += x; x = 0; }
    if (y < 0) { h += y; y = 0; }
    if (x + w > _w) w = _w - x;
    if (y + h > _h) h = _h - y;
    if (w <= 0 || h <= 0) return;
    begin(); window(x, y, x + w - 1, y + h - 1);
    uint8_t hi = c >> 8, lo = c;
    for (uint32_t n = (uint32_t)w * h; n; n--) { spi(hi); spi(lo); }
    end();
  }
  void fillScreen(uint16_t c) { fillRect(0, 0, _w, _h, c); }
  void drawPixel(int16_t x, int16_t y, uint16_t c) { fillRect(x, y, 1, 1, c); }
  void drawFastHLine(int16_t x, int16_t y, int16_t w, uint16_t c) { fillRect(x, y, w, 1, c); }
  void drawFastVLine(int16_t x, int16_t y, int16_t h, uint16_t c) { fillRect(x, y, 1, h, c); }

  void drawLine(int16_t x0, int16_t y0, int16_t x1, int16_t y1, uint16_t c) {
    int16_t dx = abs(x1 - x0), sx = x0 < x1 ? 1 : -1, dy = -abs(y1 - y0), sy = y0 < y1 ? 1 : -1, e = dx + dy;
    for (;;) {
      drawPixel(x0, y0, c);
      if (x0 == x1 && y0 == y1) break;
      int16_t e2 = 2 * e;
      if (e2 >= dy) { e += dy; x0 += sx; }
      if (e2 <= dx) { e += dx; y0 += sy; }
    }
  }
  // Окружности/скругления: средняя точка (как в Adafruit_GFX). corners: 1 TL, 2 TR, 4 BR, 8 BL.
  // fill: горизонтальные линии между углами, delta - добавка к ширине (для fillRoundRect).
  void circ(int16_t x0, int16_t y0, int16_t r, uint8_t corners, bool fill, int16_t dw, int16_t dh, uint16_t c) {
    int16_t f = 1 - r, ddx = 1, ddy = -2 * r, x = 0, y = r;
    if (!fill) {
      if (corners == 15 && !dw && !dh) { drawPixel(x0, y0 + r, c); drawPixel(x0, y0 - r, c); drawPixel(x0 + r, y0, c); drawPixel(x0 - r, y0, c); }
    } else if (corners == 15) drawFastHLine(x0 - r, y0, 2 * r + 1, c);
    while (x < y) {
      if (f >= 0) { y--; ddy += 2; f += ddy; }
      x++; ddx += 2; f += ddx;
      if (fill) {
        // нижняя половина (y0 + dh), верхняя (y0)
        drawFastHLine(x0 - x, y0 + dh + y, 2 * x + 1 + dw, c); drawFastHLine(x0 - y, y0 + dh + x, 2 * y + 1 + dw, c);
        drawFastHLine(x0 - x, y0 - y, 2 * x + 1 + dw, c);      drawFastHLine(x0 - y, y0 - x, 2 * y + 1 + dw, c);
      } else {
        if (corners & 4) { drawPixel(x0 + x + dw, y0 + y + dh, c); drawPixel(x0 + y + dw, y0 + x + dh, c); }
        if (corners & 2) { drawPixel(x0 + x + dw, y0 - y, c); drawPixel(x0 + y + dw, y0 - x, c); }
        if (corners & 8) { drawPixel(x0 - y, y0 + x + dh, c); drawPixel(x0 - x, y0 + y + dh, c); }
        if (corners & 1) { drawPixel(x0 - y, y0 - x, c); drawPixel(x0 - x, y0 - y, c); }
      }
    }
  }
  void drawCircle(int16_t x, int16_t y, int16_t r, uint16_t c) { circ(x, y, r, 15, false, 0, 0, c); }
  void fillCircle(int16_t x, int16_t y, int16_t r, uint16_t c) { circ(x, y, r, 15, true, 0, 0, c); }
  void drawRoundRect(int16_t x, int16_t y, int16_t w, int16_t h, int16_t r, uint16_t c) {
    drawFastHLine(x + r, y, w - 2 * r, c); drawFastHLine(x + r, y + h - 1, w - 2 * r, c);
    drawFastVLine(x, y + r, h - 2 * r, c); drawFastVLine(x + w - 1, y + r, h - 2 * r, c);
    circ(x + r, y + r, r, 15, false, w - 2 * r - 1, h - 2 * r - 1, c);
  }
  void fillRoundRect(int16_t x, int16_t y, int16_t w, int16_t h, int16_t r, uint16_t c) {
    fillRect(x, y + r, w, h - 2 * r, c);
    circ(x + r, y + r, r, 0, true, w - 2 * r - 1, h - 2 * r - 1, c);
  }
#if !COMPACT_UI
  void fillTriangle(int16_t x0, int16_t y0, int16_t x1, int16_t y1, int16_t x2, int16_t y2, uint16_t c) {
    if (y0 > y1) { sw(y0, y1); sw(x0, x1); }
    if (y1 > y2) { sw(y2, y1); sw(x2, x1); }
    if (y0 > y1) { sw(y0, y1); sw(x0, x1); }
    if (y0 == y2) {
      int16_t a = min(x0, min(x1, x2)), b = max(x0, max(x1, x2));
      drawFastHLine(a, y0, b - a + 1, c); return;
    }
    int32_t dx01 = x1 - x0, dy01 = y1 - y0, dx02 = x2 - x0, dy02 = y2 - y0, dx12 = x2 - x1, dy12 = y2 - y1;
    int32_t sa = 0, sb = 0;
    int16_t last = (y1 == y2) ? y1 : y1 - 1, y;
    for (y = y0; y <= last; y++) {
      int16_t a = x0 + sa / dy01, b = x0 + sb / dy02;
      sa += dx01; sb += dx02;
      if (a > b) sw(a, b);
      drawFastHLine(a, y, b - a + 1, c);
    }
    sa = dx12 * (y - y1); sb = dx02 * (y - y0);
    for (; y <= y2; y++) {
      int16_t a = x1 + sa / dy12, b = x0 + sb / dy02;
      sa += dx12; sb += dx02;
      if (a > b) sw(a, b);
      drawFastHLine(a, y, b - a + 1, c);
    }
  }
#endif
  // текст шрифтом GFXfont, (x, y) = начало базовой линии; прозрачный фон
  void drawText(int16_t x, int16_t y, const char* s, const MonoFont* f, uint16_t c) {
    uint8_t first = pgm_read_byte(&f->first), last = pgm_read_byte(&f->last), adv = pgm_read_byte(&f->adv);
    int8_t xb = pgm_read_byte(&f->xb), yb = pgm_read_byte(&f->yb);
    const uint8_t* bm = (const uint8_t*)pgm_read_ptr(&f->bitmap);
    const uint8_t* gl = (const uint8_t*)pgm_read_ptr(&f->glyph);
    for (; *s; s++, x += adv) {
      uint8_t ch = *s;
      if (ch < first || ch > last) ch = '?';
      const uint8_t* g = gl;
      uint16_t bo = 0;                                     // номер бита начала глифа
      uint8_t b0, b1, w, h;
      for (uint8_t n = ch - first + 1;; g += 2) {
        b0 = pgm_read_byte(g); b1 = pgm_read_byte(g + 1);
        w = b0 >> 4; h = (b0 & 15) << 1 | b1 >> 7;
        if (!--n) break;
        bo += w * h;
      }
      int16_t x0 = x + xb + ((b1 >> 5) & 3), y0 = y + yb + (b1 & 31);
      uint8_t bits = pgm_read_byte(&bm[bo >> 3]) << (bo & 7);
      for (uint8_t yy = 0; yy < h; yy++) {
        int8_t run = -1;
        for (uint8_t xx = 0; xx <= w; xx++) {
          bool on = false;
          if (xx < w) { on = bits & 0x80; bits <<= 1; if (!(++bo & 7)) bits = pgm_read_byte(&bm[bo >> 3]); }
          if (on) { if (run < 0) run = xx; }
          else if (run >= 0) { drawFastHLine(x0 + run, y0 + yy, xx - run, c); run = -1; }
        }
      }
    }
  }

 private:
  uint8_t _cs, _dc, _rst, _xo, _yo;
  int16_t _w = 170, _h = 320;
  uint32_t _hz;
#if !COMPACT_UI
  static void sw(int16_t& a, int16_t& b) { int16_t t = a; a = b; b = t; }
#endif
  static inline void spi(uint8_t b) { SPDR = b; asm volatile("nop"); while (!(SPSR & _BV(SPIF))); }
  // транзакция SPI: шина общая с RC522 (у того свои настройки 4 МГц и свой CS D10)
  // CS = D9 (PB1), DC = D8 (PB0) - прямой доступ к порту: быстрее и короче digitalWrite
  void begin() { SPI.beginTransaction(SPISettings(_hz, MSBFIRST, SPI_MODE0)); PORTB &= ~_BV(1); }
  void end() { PORTB |= _BV(1); SPI.endTransaction(); }
  void cmd(uint8_t c) { begin(); DC_LO; spi(c); DC_HI; end(); }
  void dat(uint8_t d) { begin(); spi(d); end(); }
  void window(uint16_t x0, uint16_t y0, uint16_t x1, uint16_t y1) {
    x0 += _xo; x1 += _xo; y0 += _yo; y1 += _yo;
    DC_LO; spi(0x2A); DC_HI; spi(x0 >> 8); spi(x0); spi(x1 >> 8); spi(x1);
    DC_LO; spi(0x2B); DC_HI; spi(y0 >> 8); spi(y0); spi(y1 >> 8); spi(y1);
    DC_LO; spi(0x2C); DC_HI;
  }
};
