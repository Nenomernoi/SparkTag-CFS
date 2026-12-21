// cfs_logic.h — логика формата метки Creality CFS (без привязки к Arduino, тестируется на ПК).
//
// Источник ключей и формата: https://github.com/DnG-Crafts/K2-RFID
//   Arduino/ESP32/Spool_ID/src/AES/AES.cpp  (u_key, d_key)
//   Arduino/ESP32/Spool_ID/Spool_ID.ino     (createKey(), запись блоков 4-6 и трейлера 7, сборка payload)
//   Android/SpoolID/.../MainActivity.java   (WriteSpoolData(), WriteTag(): сектор 2 = тип принтера)
// Те же ключи в talyguryn/rfid-tool-for-spool-tags и mitchsurp/K2-RFID-Flipper.
#ifndef CFS_LOGIC_H
#define CFS_LOGIC_H

#include <stdbool.h>
#include "aes128.h"

// u_key = "q3bu^t1nqfZ(pf$1" — ключ для вывода Key A сектора 1 из UID.
static const uint8_t CFS_U_KEY[16] PROGMEM = {
  113, 51, 98, 117, 94, 116, 49, 110, 113, 102, 90, 40, 112, 102, 36, 49
};
// d_key = "H@CFkRnz@KAtBJp2" — ключ AES-128-ECB для данных (блоки 4-6).
static const uint8_t CFS_D_KEY[16] PROGMEM = {
  72, 64, 67, 70, 107, 82, 110, 122, 64, 75, 65, 116, 66, 74, 112, 50
};

#define CFS_PAYLOAD_LEN 48

// Key A сектора 1 = первые 6 байт AES-128-ECB(u_key, UID[0..3] x4).
static void cfs_derive_key(const uint8_t uid[4], uint8_t keyOut[6]) {
  uint8_t buf[16];
  for (uint8_t i = 0; i < 16; i++) buf[i] = uid[i & 3];
  aes_set_key_P(CFS_U_KEY);
  aes_encrypt_block(buf, buf);
  memcpy(keyOut, buf, 6);
}

// Копирование строки фиксированной длины (без завершающего нуля) в буфер.
static uint8_t* cfs_put(uint8_t* p, const char* s, uint8_t n) {
  for (uint8_t i = 0; i < n; i++) *p++ = (uint8_t)s[i];
  return p;
}

// Сборка 48-байтного ASCII payload:
//  "AB124" + vendor(4) + batch(2) + "1" + materialId(5) + "0" + RRGGBB + length(4) + serial(6) + 14 нулей
static void cfs_build_payload(uint8_t out[CFS_PAYLOAD_LEN], const char* date5, const char* vendor4,
                              const char* batch2, const char* materialId5, const char* rgb6,
                              const char* length4, const char* serial6) {
  uint8_t* p = out;
  p = cfs_put(p, date5, 5);
  p = cfs_put(p, vendor4, 4);
  p = cfs_put(p, batch2, 2);
  *p++ = '1';
  p = cfs_put(p, materialId5, 5);
  *p++ = '0';
  p = cfs_put(p, rgb6, 6);
  p = cfs_put(p, length4, 4);
  p = cfs_put(p, serial6, 6);
  while (p < out + CFS_PAYLOAD_LEN) *p++ = '0';
}

// Шифрование/расшифровка 48 байт по d_key (три блока AES-ECB).
static void cfs_encrypt48(const uint8_t in[CFS_PAYLOAD_LEN], uint8_t out[CFS_PAYLOAD_LEN]) {
  aes_set_key_P(CFS_D_KEY);
  for (uint8_t i = 0; i < CFS_PAYLOAD_LEN; i += 16) aes_encrypt_block(in + i, out + i);
}
static void cfs_decrypt48(const uint8_t in[CFS_PAYLOAD_LEN], uint8_t out[CFS_PAYLOAD_LEN]) {
  aes_set_key_P(CFS_D_KEY);
  for (uint8_t i = 0; i < CFS_PAYLOAD_LEN; i += 16) aes_decrypt_block(in + i, out + i);
}

// Проверка строки: только символы 0-9, A-F, a-f (или только цифры, если digitsOnly).
__attribute__((unused)) static bool cfs_check_chars(const char* s, uint8_t n, bool digitsOnly) {
  if (strlen(s) != n) return false;
  for (uint8_t i = 0; i < n; i++) {
    char c = s[i];
    bool dig = (c >= '0' && c <= '9');
    bool hex = (c >= 'A' && c <= 'F') || (c >= 'a' && c <= 'f');
    if (!(dig || (!digitsOnly && hex))) return false;
  }
  return true;
}

#endif
