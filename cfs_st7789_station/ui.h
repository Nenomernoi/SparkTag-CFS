// ui.h - рисование: палитры тем, текст (2 моноширинных шрифта + встроенный), кольцо из треугольников.
// Без кадрового буфера: всё рисуется по частям поверх старого.
#pragma once
#ifndef COMPACT_UI
#define COMPACT_UI 0            // 1 = Full logic: 2 шрифта, кольца кружками, без fillTriangle / arcC / thickLine
#endif
#include "fonts_mono.h"

#define W 170
#define H 320
#define CX 85          // круг-превью катушки (как в макете make_final.py)
#define CY 110
#define R  76
#define RW 12

#define RGB(h) (uint16_t)((((h) >> 8) & 0xF800) | (((h) >> 5) & 0x07E0) | (((h) >> 3) & 0x001F))
enum { C_BG, C_PANEL, C_HL, C_FG, C_DIM, C_ACC, C_OKC, C_OKD, C_ERR, C_LINE, NPAL };
static const uint16_t PALETTES[2][NPAL] PROGMEM = {
  { RGB(0x101418), RGB(0x20262E), RGB(0x2EB82E), RGB(0xFFFFFF), RGB(0x8A94A0),       // DARK
    RGB(0xFFB000), RGB(0x2EC27E), RGB(0x1E7A50), RGB(0xE01B24), RGB(0x3A424C) },
  { RGB(0xF4F5F7), RGB(0xE2E5EA), RGB(0x228B22), RGB(0x14181C), RGB(0x6A727C),       // LIGHT
    RGB(0xB86E00), RGB(0x1E9E5E), RGB(0x15724A), RGB(0xC8202C), RGB(0xBCC3CB) },
};
#define WHITE 0xFFFF
static uint16_t pal[NPAL];
static uint8_t theme;            // 0 dark, 1 light
#define BG    pal[C_BG]
#define PANEL pal[C_PANEL]
#define HL    pal[C_HL]
#define FG    pal[C_FG]
#define DIM   pal[C_DIM]
#define ACC   pal[C_ACC]
#define OKC   pal[C_OKC]
#define OKD   pal[C_OKD]
#define ERRC  pal[C_ERR]
#define LINE  pal[C_LINE]

static void setTheme(uint8_t t) {
  theme = t;
  for (uint8_t i = 0; i < NPAL; i++) pal[i] = pgm_read_word(&PALETTES[t][i]);
}
static uint16_t c565(uint32_t c) { return RGB(c); }
// яркость 0..255 (0.299 R + 0.587 G + 0.114 B)
static uint8_t __attribute__((noinline)) lum(uint32_t c) {
  return (299UL * (uint8_t)(c >> 16) + 587UL * (uint8_t)(c >> 8) + 114UL * (uint8_t)c) / 1000;
}
// цвет для названия цвета: сам цвет, а если он сливается с фоном темы - обычный FG
static uint16_t colText(uint32_t c) {
  uint8_t l = lum(c);
  return (theme ? l > 170 : l < 66) ? FG : RGB(c);
}
// mix(a, b, t/256): как mix() в макете
static uint16_t mix565(uint16_t a, uint16_t b, uint8_t t) {
  int16_t r1 = a >> 11, g1 = (a >> 5) & 63, b1 = a & 31;
  int16_t r2 = b >> 11, g2 = (b >> 5) & 63, b2 = b & 31;
  r1 += ((r2 - r1) * t) >> 8; g1 += ((g2 - g1) * t) >> 8; b1 += ((b2 - b1) * t) >> 8;
  return (r1 << 11) | (g1 << 5) | b1;
}
// "светлый цвет на светлом / тёмный на тёмном" -> тонкая серая кайма вокруг кольца (arc_edge в макете)
static bool needEdge(uint32_t c) {
  uint8_t l = lum(c);
  return l > 185 || (theme == 0 && l < 45);
}

// ------------------------------------------------ text
#if COMPACT_UI
enum { FS = 0, FM = 1, FL = 1 };   // DejaVu Sans Mono Bold 10 / 13 px; крупный шрифт FL = FM (FontL не компилируется)
static const uint8_t FADV[2] = { FONTS_ADV, FONTM_ADV };
static const int8_t FMID[2] = { FONTS_MID, FONTM_MID };
static const MonoFont* const FONTS[2] = { &FontS, &FontM };
#else
enum { FS = 0, FM = 1, FL = 2 };   // DejaVu Sans Mono Bold 10 / 13 / 18 px (как в макетах)
static const uint8_t FADV[3] = { FONTS_ADV, FONTM_ADV, FONTL_ADV };
static const int8_t FMID[3] = { FONTS_MID, FONTM_MID, FONTL_MID };
static const MonoFont* const FONTS[3] = { &FontS, &FontM, &FontL };
#endif
static char sbuf[32];

static int16_t textW(const char* s, uint8_t f) { return strlen(s) * FADV[f]; }
// подобрать шрифт: начиная с f, уменьшать, пока строка не влезет в maxw
static uint8_t fitF(const char* s, int16_t maxw, uint8_t f) {
  while (f && textW(s, f) > maxw) f--;
  return f;
}
// al: 0 = left, 1 = centre, 2 = right;  y = вертикальный центр строки (anchor "mm" в макете)
static void text(int16_t x, int16_t y, const char* s, uint8_t f, uint16_t col, uint8_t al = 1) {
  int16_t w = textW(s, f);
  if (al == 1) x -= w / 2; else if (al == 2) x -= w;
  tft.drawText(x, y + FMID[f], s, FONTS[f], col);
}
static void textP(int16_t x, int16_t y, const char* p, uint8_t f, uint16_t col, uint8_t al = 1) {
  strncpy_P(sbuf, p, sizeof(sbuf) - 1); sbuf[sizeof(sbuf) - 1] = 0;
  text(x, y, sbuf, f, col, al);
}
#define TP(x, y, s, f, c) textP(x, y, PSTR(s), f, c)

#if COMPACT_UI
// ------------------------------------------------ кольца кружками (без fillTriangle / arcC)
// полное кольцо: внешний диск, внутренний диск (кайма DIM для цветов, сливающихся с фоном)
static void ringFull(uint16_t col, bool edge) {
  tft.fillCircle(CX, CY, R + 2, BG);
  if (edge) tft.fillCircle(CX, CY, R + 1, DIM);
  tft.fillCircle(CX, CY, R, col);
  if (edge) tft.fillCircle(CX, CY, R - RW + 1, DIM);
  tft.fillCircle(CX, CY, R - RW, PANEL);
}
// волна RFID: верхняя полуокружность толщиной 2 px (circ() не рисует крайние точки - верх добавляем)
static void wave(int16_t x, int16_t y, int16_t r, uint16_t c) {
  for (uint8_t k = 0; k < 2; k++) { tft.circ(x, y, r + k, 3, false, 0, 0, c); tft.drawPixel(x, y - r - k, c); }
}
// треугольник линиями: остриё (x, y), s = +1/-1 куда расходится, vert: основание горизонтальное; len - длина, hw - полуширина основания
static void tri(int16_t x, int16_t y, int8_t s, bool vert, uint8_t len, uint8_t hw, uint16_t c) {
  for (uint8_t d = 0; d <= len; d++) {
    int8_t h = d * hw / len;
    if (vert) tft.drawFastHLine(x - h, y + s * d, 2 * h + 1, c);
    else tft.drawFastVLine(x + s * d, y - h, 2 * h + 1, c);
  }
}
#else
// ------------------------------------------------ arcs (angles: degrees clockwise from top)
static const uint8_t SIN90[91] PROGMEM = {0,4,9,13,18,22,27,31,35,40,44,49,53,57,62,66,70,75,79,83,87,91,96,100,104,108,112,116,120,124,127,131,135,139,143,146,150,153,157,160,164,167,171,174,177,180,183,186,190,192,195,198,201,204,206,209,211,214,216,219,221,223,225,227,229,231,233,235,236,238,240,241,243,244,245,246,247,248,249,250,251,252,253,253,254,254,254,255,255,255,255};
static int16_t isin(int16_t a) {          // sin * 255
  a %= 360; if (a < 0) a += 360;
  if (a <= 90) return pgm_read_byte(&SIN90[a]);
  if (a <= 180) return pgm_read_byte(&SIN90[180 - a]);
  if (a <= 270) return -(int16_t)pgm_read_byte(&SIN90[a - 180]);
  return -(int16_t)pgm_read_byte(&SIN90[360 - a]);
}
static int16_t rnd510(int32_t v) { return (v + (v >= 0 ? 255 : -255)) / 510; }
// точка на окружности радиуса r2/2 (r2 = удвоенный радиус, чтобы были полпикселя)
static void apt(int16_t cx, int16_t cy, int16_t a, uint8_t r2, int16_t* x, int16_t* y) {
  *x = cx + rnd510((int32_t)r2 * isin(a));
  *y = cy - rnd510((int32_t)r2 * isin(a + 90));
}
// сектор кольца [a0, a1] между радиусами ri2/2 и ro2/2, треугольниками по 3 градуса
static void arcC(int16_t cx, int16_t cy, int16_t a0, int16_t a1, uint8_t ro2, uint8_t ri2, uint16_t col) {
  int16_t xo, yo, xi, yi, xo2, yo2, xi2, yi2;
  apt(cx, cy, a0, ro2, &xo, &yo); apt(cx, cy, a0, ri2, &xi, &yi);
  while (a0 < a1) {
    int16_t b = a0 + 3; if (b > a1) b = a1;
    apt(cx, cy, b, ro2, &xo2, &yo2); apt(cx, cy, b, ri2, &xi2, &yi2);
    tft.fillTriangle(xo, yo, xo2, yo2, xi, yi, col);
    tft.fillTriangle(xi, yi, xo2, yo2, xi2, yi2, col);
    xo = xo2; yo = yo2; xi = xi2; yi = yi2; a0 = b;
  }
}
#define RO2 (2 * R + 1)            // наружный край кольца
#define RI2 (2 * (R - RW))         // внутренний край
static void arc(int16_t a0, int16_t a1, uint16_t col) { arcC(CX, CY, a0, a1, RO2, RI2, col); }
// полоски по краям кольца: кайма (DIM) для светлых цветов или фон, чтобы стереть старую кайму
static void edges(int16_t a0, int16_t a1, bool edge) {
  arcC(CX, CY, a0, a1, RO2 + 4, RO2 - 1, BG);
  arcC(CX, CY, a0, a1, RI2 + 1, RI2 - 4, PANEL);
  if (edge) { arcC(CX, CY, a0, a1, RO2 + 2, RO2 - 1, DIM); arcC(CX, CY, a0, a1, RI2 + 1, RI2 - 2, DIM); }
}
static void ringFull(uint16_t col, bool edge) { edges(0, 360, edge); arc(0, 360, col); }
static void ringPoint(int16_t a, uint8_t r2, int16_t* x, int16_t* y) { apt(CX, CY, a, r2, x, y); }
#endif
static void ringTrack() {                    // серая дорожка + очистка внутреннего круга
  tft.fillCircle(CX, CY, R + 2, BG);
  tft.fillCircle(CX, CY, R, LINE);
  tft.fillCircle(CX, CY, R - RW, PANEL);
}

// ------------------------------------------------ small shapes
#if COMPACT_UI
enum { B_CHECK, B_X, B_EXCL };
// значок: цветной круг с текстом OK / X / !
static void badge(int16_t x, int16_t y, int16_t r, uint16_t fill, uint8_t kind) {
  tft.fillCircle(x, y, r + 2, BG);
  tft.fillCircle(x, y, r, fill);
  textP(x, y, kind == B_CHECK ? PSTR("OK") : kind == B_X ? PSTR("X") : PSTR("!"), FM, WHITE);
}
#else
static void thickLine(int16_t x0, int16_t y0, int16_t x1, int16_t y1, uint16_t c) {   // ~4 px
  int16_t dx = x1 - x0, dy = y1 - y0, ax = abs(dx), ay = abs(dy);
  int16_t L = max(ax, ay) + min(ax, ay) * 3 / 8;           // ~длина
  int16_t ox = -dy * 2 / L, oy = dx * 2 / L;
  tft.fillTriangle(x0 + ox, y0 + oy, x1 + ox, y1 + oy, x0 - ox, y0 - oy, c);
  tft.fillTriangle(x0 - ox, y0 - oy, x1 + ox, y1 + oy, x1 - ox, y1 - oy, c);
  tft.fillCircle(x0, y0, 2, c); tft.fillCircle(x1, y1, 2, c);
}
enum { B_CHECK, B_X, B_EXCL };
static void badge(int16_t x, int16_t y, int16_t r, uint16_t fill, uint8_t kind) {
  tft.fillCircle(x, y, r + 2, BG);
  tft.fillCircle(x, y, r, fill);
  int16_t k = r * 42 / 100;
  if (kind == B_CHECK) {
    thickLine(x - r / 2, y, x - r / 8, y + r * 2 / 5, WHITE);
    thickLine(x - r / 8, y + r * 2 / 5, x + r * 55 / 100, y - k, WHITE);
  } else if (kind == B_X) {
    thickLine(x - k, y - k, x + k, y + k, WHITE); thickLine(x + k, y - k, x - k, y + k, WHITE);
  } else {
    tft.fillRect(x - 2, y - r / 2, 4, r * 6 / 10, WHITE);
    tft.fillRect(x - 2, y + r * 3 / 10, 4, 4, WHITE);
  }
}
#endif
static void header(const char* p, uint16_t col) {
  tft.fillRect(0, 0, W, 21, PANEL);
  textP(85, 10, p, FM, col);
}
