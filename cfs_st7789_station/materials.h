// materials.h - списки для экрана WRITE. Правь здесь и перепрошивай.
//
// Как добавить:
//  * производителя: строку  static const char V8[] PROGMEM = "Имя";  и V8 в VENDORS
//    (имя латиницей, до ~16 символов, чтобы влезло на экран);
//  * материал: {номер_производителя, "ID", "Название"} в MATS. Номер = позиция в VENDORS
//    (0 Generic, 1 Creality, 2 StarPlast ...). ID из material_database принтера; для своих брендов
//    бери Generic: PLA 00001, PETG 00003, ABS 00004, TPU 00005, ASA 00007. Название до 13 символов.
//    Порядок MATS лучше не менять у уже записанных меток (в серийнике хранится номер строки) -
//    новые добавляй в конец.
//  * цвет: 0xRRGGBB в COLORS и имя в COLOR_NAMES (тот же порядок, через '|'); полоска показывает 7 соседних.
// Счётчики (NVEND, NMATS, NCOL) считаются сами. Материалов не больше 99 (номер идёт в серийник).
// Материал ~20 байт флеша, цвет 4 байта + имя.
//  * HIST_CAP: сколько последних операций хранит экран HISTORY - 20 (скетч cfs_st7789_station).
//    Хранится в EEPROM (6 байт на запись), оперативку и флеш не занимает.
//    3mf_to_printer это значение не меняет.
#pragma once
#define HIST_CAP 20
// Brands: 0 Generic, 1 Creality, 2+ user brands (no own IDs on the printer -> mapped to Generic IDs).
static const char V0[] PROGMEM = "Generic";
static const char V1[] PROGMEM = "Creality";
static const char V2[] PROGMEM = "StarPlast";
static const char V3[] PROGMEM = "PlastOFF";
static const char V4[] PROGMEM = "FDPlast";
static const char V5[] PROGMEM = "Kingroon";
static const char V6[] PROGMEM = "Codex";
static const char V7[] PROGMEM = "Elegoo";
static const char* const VENDORS[] PROGMEM = {V0, V1, V2, V3, V4, V5, V6, V7};
#define NVEND (sizeof(VENDORS) / sizeof(VENDORS[0]))

struct Mat { uint8_t v; char id[6]; char name[14]; };
// IDs from the printer's material_database.json (base.id).
static const Mat MATS[] PROGMEM = {
  {0,"00001","PLA"},{0,"00002","PLA-Silk"},{0,"00003","PETG"},{0,"00004","ABS"},{0,"00005","TPU"},
  {0,"00006","PLA-CF"},{0,"00007","ASA"},{0,"00014","PETG-CF"},{0,"00026","TPU 64D"},
  {1,"01001","Hyper PLA"},{1,"02001","Hyper PLA-CF"},{1,"06002","Hyper PETG"},{1,"06003","Hyper PETG-CF"},
  {1,"03001","Hyper ABS"},{1,"01004","Hyper Stardst"},{1,"29001","Hyper Marble"},{1,"01003","Hyper Lumin."},
  {1,"09002","EnderFast PLA"},{1,"04001","CR-PLA"},{1,"14001","CR-PLA Matte"},{1,"15001","CR-PLA Fluo"},
  {1,"05001","CR-Silk"},{1,"06001","CR-PETG"},{1,"07001","CR-ABS"},{1,"16001","CR-TPU"},
  {1,"08001","Ender-PLA"},{1,"09001","EN-PLA+"},{1,"10001","HP-TPU"},{1,"19001","HP-ASA"},
  {1,"01601","Soleyin PLA"},{1,"06005","Soleyin PETG"},
  {2,"90001","PETG"},{2,"90002","PLA"},{2,"90003","PLA HS"},
  {3,"90004","PETG"},{3,"90005","PLA"},
  {4,"90006","PETG"},
  {5,"90007","TPU"},
  {6,"90008","PLA"},
  {7,"90009","PLA"},
};
#define NMATS (sizeof(MATS) / sizeof(MATS[0]))

// Colours sampled from photos of the owner's own spools (14.12.2026); the old base set was removed.
static const uint32_t COLORS[] PROGMEM = {
  0xF2F2EE, 0xD7DADD, 0xD1C6BB, 0x8894A5, 0x93999C, 0x36414E, 0x2B2C2D, 0xDA0702,
  0xCF3509, 0xDFB233, 0x259F40, 0x0E4A4F, 0x108F96, 0x0C64A1, 0x1949AE, 0x13368A,
  0x6A4A92, 0x993172, 0x4C3932,
};
#define NCOL (sizeof(COLORS) / sizeof(COLORS[0]))
// Colour names, same order as COLORS, separated by '|'. Optional: missing names -> only #hex is shown.
static const char COLOR_NAMES[] PROGMEM =
  "White|Clear|Lt Beige|Silver|Grey|Dk Grey|Black|Red|"
  "Orange|Yellow|Green|Black Sea|Turquoise|Light Blue|Nezabudka|Blue|"
  "Purple|Fuchsia|Dk Brown";
