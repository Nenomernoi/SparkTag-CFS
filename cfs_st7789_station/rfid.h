// rfid.h - работа с меткой (логика из cfs_touch_station / cfs_tag_writer, проверена на принтере).
//   сектор 1, блоки 4-6 = AES-128-ECB(d_key) payload; Key A = Key B = ключ из UID (TRAILER_MODE 0)
//   сектор 2, блоки 8-10 = "sparkx i7" (открытый текст, ключ FFFFFFFFFFFF)
#pragma once
#include "cfs_logic.h"

static const char PRINTER_TAG[] = "sparkx i7";
static const char DATE_CODE[]   = "AB124";
static const char VENDOR_ID[]   = "0276";
static const char BATCH_CODE[]  = "A2";
static const char LEN_1KG[]     = "0330";        // вес всегда 1 кг
static const uint8_t ACCESS_BITS[4] = {0xFF, 0x07, 0x80, 0x69};

static uint8_t bufPlain[CFS_PAYLOAD_LEN];
static uint8_t bufEnc[CFS_PAYLOAD_LEN];
static uint8_t bufRead[18];

typedef void (*TickFn)(uint8_t);                 // прогресс: номер шага / кадр анимации

// метка на антенне? WUPA будит и "уснувшую" (HALT) метку, поэтому READ перечитывает ту же метку
static bool __attribute__((noinline)) cardPresent() {
  byte atqa[2]; byte sz = sizeof(atqa);
  if (rc.PICC_WakeupA(atqa, &sz) == MFRC522::STATUS_OK && rc.PICC_ReadCardSerial()) return true;
  return rc.PICC_IsNewCardPresent() && rc.PICC_ReadCardSerial();
}
static bool reselectCard() { rc.PCD_StopCrypto1(); rc.PICC_HaltA(); return cardPresent(); }
static bool authKey(uint8_t cmd, uint8_t block, const MFRC522::MIFARE_Key* key) {
  MFRC522::MIFARE_Key k = *key;
  return rc.PCD_Authenticate(cmd, block, &k, &(rc.uid)) == MFRC522::STATUS_OK;
}
static bool authA(uint8_t block, const MFRC522::MIFARE_Key* key) { return authKey(MFRC522::PICC_CMD_MF_AUTH_KEY_A, block, key); }
static bool authB(uint8_t block, const MFRC522::MIFARE_Key* key) { return authKey(MFRC522::PICC_CMD_MF_AUTH_KEY_B, block, key); }
static bool writeBlock(uint8_t block, const uint8_t* data) {
  if (block == 0 || block == 3 || block >= 11) return false;     // UID и чужие трейлеры не трогаем
  return rc.MIFARE_Write(block, (byte*)data, 16) == MFRC522::STATUS_OK;
}
static bool readBlock(uint8_t block, uint8_t* out16) {
  byte sz = sizeof(bufRead);
  if (rc.MIFARE_Read(block, bufRead, &sz) != MFRC522::STATUS_OK) return false;
  memcpy(out16, bufRead, 16);
  return true;
}
static bool readThree(uint8_t first, uint8_t* out48) {
  for (uint8_t i = 0; i < 3; i++) if (!readBlock(first + i, out48 + 16 * i)) return false;
  return true;
}
// режим ключа: 1 = A FFFFFFFFFFFF (чистая), 2 = A из UID (CFS), 3 = A 000000000000 (оригинал), 4 = B из UID, 5 = B FFFF.., 0 = нет
static bool openM(uint8_t m, uint8_t block, const MFRC522::MIFARE_Key* defKey, const MFRC522::MIFARE_Key* derKey) {
  MFRC522::MIFARE_Key zero; memset(zero.keyByte, 0x00, 6);
  return m <= 3 ? authA(block, m == 1 ? defKey : m == 2 ? derKey : &zero) : authB(block, m == 4 ? derKey : defKey);
}
static uint8_t tryOpen(uint8_t block, const MFRC522::MIFARE_Key* defKey, const MFRC522::MIFARE_Key* derKey) {
  for (uint8_t m = 1; m <= 5; m++) if ((m == 1 || reselectCard()) && openM(m, block, defKey, derKey)) return m;
  reselectCard();
  return 0;
}
// Запись блока сектора 1. Метка отвечает NAK / обрывается (например, оригинальная катушка, где данные пишет только другой ключ,
// или сбой поля): переоткрываем сектор тем же ключом, затем всеми остальными, и повторяем запись. mode = ключ, на котором записалось.
static bool writeKeep(uint8_t block, const uint8_t* d, uint8_t& mode, const MFRC522::MIFARE_Key* defKey, const MFRC522::MIFARE_Key* derKey) {
  if (writeBlock(block, d)) return true;
  for (uint8_t i = 0; i <= 5; i++) {
    uint8_t k = i ? i : mode;
    if (i && i == mode) continue;
    if (reselectCard() && openM(k, 7, defKey, derKey) && writeBlock(block, d)) { mode = k; return true; }
  }
  return false;
}
static void endCard() { rc.PICC_HaltA(); rc.PCD_StopCrypto1(); }
static void keys(uint8_t* kb, MFRC522::MIFARE_Key* defKey, MFRC522::MIFARE_Key* derKey) {
  cfs_derive_key(rc.uid.uidByte, kb);
  memset(defKey->keyByte, 0xFF, 6);
  memcpy(derKey->keyByte, kb, 6);
}

// коды результата
enum { R_OK = 0, R_TYPE, R_UID7, R_KEY, R_BLANK, R_LOST, R_BADDATA, R_NOTAG, R_FOREIGN };
static void buildPayload();
// MIFARE Classic 1K (SAK 08/88) с 4-байтным UID - единственное, что умеет CFS
static bool tagOk() { return (rc.uid.sak & 0x7F) == 0x08 && rc.uid.size == 4; }
static uint8_t failStep;     // на каком шаге 1..6 остановилась запись

// Запись bufPlain. Шаги (кольцо/полоса "Block n/6"): 1 доступ, 2-4 блоки 4-6, 5 трейлер + сектор 2, 6 проверка.
static uint8_t doWrite(TickFn step) {
  failStep = 1;
  if (!tagOk()) return R_TYPE;
  uint8_t kb[6]; MFRC522::MIFARE_Key defKey, derKey;
  keys(kb, &defKey, &derKey);
  uint8_t mode = tryOpen(7, &defKey, &derKey);
  if (mode == 0) return R_KEY;
  if (mode == 1) {                                 // ключ FF..FF: в блоках 4-6 должны быть нули или данные CFS
    if (!readThree(4, bufEnc)) return R_LOST;
    uint8_t i = 0; while (i < 48 && !bufEnc[i]) i++;
    if (i < 48) { cfs_decrypt48(bufEnc, bufEnc); for (i = 0; i < 34; i++) if (bufEnc[i] < '0' || bufEnc[i] > 'Z') return R_FOREIGN; }
  }
  buildPayload();                                  // серийник тратится только на годную метку
  step(1);
  cfs_encrypt48(bufPlain, bufEnc);
  for (uint8_t i = 0; i < 3; i++) {
    failStep = 2 + i;
    if (!writeKeep(4 + i, bufEnc + 16 * i, mode, &defKey, &derKey)) return R_LOST;
    step(2 + i);
  }
  failStep = 5;
  bool haveKeyA = (mode <= 3);
  if (haveKeyA) {
    uint8_t tr[16];
    memcpy(tr, kb, 6); memcpy(tr + 6, ACCESS_BITS, 4); memcpy(tr + 10, kb, 6);
    if (!writeKeep(7, tr, mode, &defKey, &derKey)) return R_LOST;
  }
  bool s2 = authA(11, &defKey);                         // сектор 2: строка принтера (не критично)
  if (!s2 && reselectCard()) s2 = authA(11, &defKey);
  if (s2) {
    uint8_t line[48];
    memset(line, ' ', sizeof(line));
    memcpy(line, PRINTER_TAG, sizeof(PRINTER_TAG) - 1);
    for (uint8_t i = 0; i < 3; i++) if (!writeBlock(8 + i, line + 16 * i)) break;
  }
  step(5);
  failStep = 6;
  bool va = reselectCard() && authA(7, &derKey);
  if (!va && !haveKeyA && reselectCard()) va = authB(7, &derKey);
  if (!va || !readThree(4, bufEnc)) return R_LOST;
  cfs_decrypt48(bufEnc, bufEnc);
  if (memcmp(bufEnc, bufPlain, CFS_PAYLOAD_LEN) != 0) return R_BADDATA;
  step(6);
  return R_OK;
}

// Чтение: расшифрованные 48 байт -> bufPlain. tick() вызывается между операциями (анимация).
static uint8_t doRead(TickFn tick) {
  if ((rc.uid.sak & 0x7F) != 0x08) return R_TYPE;
  if (rc.uid.size != 4) return R_UID7;
  uint8_t kb[6]; MFRC522::MIFARE_Key defKey, derKey;
  keys(kb, &defKey, &derKey);
  tick(0);
  uint8_t mode = tryOpen(7, &defKey, &derKey);
  if (mode == 0) return R_KEY;
  if (mode == 1) return R_BLANK;
  tick(0);
  if (!readThree(4, bufEnc)) return R_LOST;
  tick(0);
  cfs_decrypt48(bufEnc, bufPlain);
  for (uint8_t i = 0; i < 34; i++) if (bufPlain[i] < '0' || bufPlain[i] > 'Z') return R_BADDATA;
  return R_OK;
}
