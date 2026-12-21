// aes128.h — минимальная реализация AES-128 (только ECB, шифрование и расшифровка).
// Написана в стиле tiny-AES: без внешних библиотек, S-box строится в ОЗУ (256 байт),
// плюс расширенный ключ (176 байт). Алгоритм проверен на векторе FIPS-197
// и сверен с OpenSSL (см. test/test_cfs.c).
#ifndef AES128_H
#define AES128_H

#include <stdint.h>
#include <string.h>

#if defined(ARDUINO) || defined(__AVR__)
  #include <avr/pgmspace.h>
#else
  // Для теста на ПК: PROGMEM не нужен.
  #define PROGMEM
  #define pgm_read_byte(p) (*(const uint8_t*)(p))
#endif

// S-box не хранится во флеше (экономия ~0.1 КБ): строится в ОЗУ (256 байт) при первой установке ключа
// (стандартный способ: обход GF(2^8) по степеням 3 и обратным элементам + аффинное преобразование).
static uint8_t AES_SBOX[256];
static inline uint8_t aes_rotl8(uint8_t x, uint8_t n) { return (uint8_t)((x << n) | (x >> (8 - n))); }
static void aes_init_sbox() {
  uint8_t p = 1, q = 1;
  do {
    p = p ^ (uint8_t)(p << 1) ^ ((p & 0x80) ? 0x1B : 0);           // p *= 3
    q ^= q << 1; q ^= q << 2; q ^= q << 4; if (q & 0x80) q ^= 0x09;   // q /= 3
    AES_SBOX[p] = q ^ aes_rotl8(q, 1) ^ aes_rotl8(q, 2) ^ aes_rotl8(q, 3) ^ aes_rotl8(q, 4) ^ 0x63;
  } while (p != 1);
  AES_SBOX[0] = 0x63;
}

// обратная S-box не хранится: ищем v в AES_SBOX (это перестановка)
static uint8_t aes_rsbox(uint8_t v) {
  uint8_t i = 0;
  while (AES_SBOX[i] != v) i++;
  return i;
}

// Расширенный ключ раундов (11 раундов * 16 байт). Общий буфер, чтобы экономить ОЗУ.
static uint8_t aes_rk[176];

static inline uint8_t aes_xtime(uint8_t x) {
  return (uint8_t)((x << 1) ^ ((x & 0x80) ? 0x1B : 0x00));
}

static inline uint8_t aes_mul(uint8_t x, uint8_t y) {
  uint8_t r = 0;
  while (y) {
    if (y & 1) r ^= x;
    x = aes_xtime(x);
    y >>= 1;
  }
  return r;
}

// Загрузка 16-байтного ключа (из ОЗУ) и расширение.
static void aes_set_key(const uint8_t key[16]) {
  if (AES_SBOX[0] != 0x63) aes_init_sbox();          // первый вызов: строим S-box
  memcpy(aes_rk, key, 16);
  uint8_t rcon = 1;
  for (uint8_t i = 16; i < 176; i += 4) {
    uint8_t t[4];
    memcpy(t, aes_rk + i - 4, 4);
    if ((i & 15) == 0) {
      uint8_t k = t[0];
      t[0] = AES_SBOX[t[1]] ^ rcon;
      t[1] = AES_SBOX[t[2]];
      t[2] = AES_SBOX[t[3]];
      t[3] = AES_SBOX[k];
      rcon = aes_xtime(rcon);
    }
    for (uint8_t j = 0; j < 4; j++) aes_rk[i + j] = aes_rk[i - 16 + j] ^ t[j];
  }
}

// Загрузка ключа, лежащего во флеше (PROGMEM).
static void aes_set_key_P(const uint8_t* keyP) {
  uint8_t k[16];
  for (uint8_t i = 0; i < 16; i++) k[i] = pgm_read_byte(keyP + i);
  aes_set_key(k);
  memset(k, 0, 16);
}

static void aes_add_rk(uint8_t* s, uint8_t round) {
  for (uint8_t i = 0; i < 16; i++) s[i] ^= aes_rk[round * 16 + i];
}

// Состояние хранится в порядке байтов блока: s[4*c + r].
static void aes_sub_shift(uint8_t* s) {
  uint8_t t[16];
  for (uint8_t c = 0; c < 4; c++)
    for (uint8_t r = 0; r < 4; r++)
      t[4 * c + r] = AES_SBOX[s[4 * ((c + r) & 3) + r]];
  memcpy(s, t, 16);
}

static void aes_inv_shift_sub(uint8_t* s) {
  uint8_t t[16];
  for (uint8_t c = 0; c < 4; c++)
    for (uint8_t r = 0; r < 4; r++)
      t[4 * ((c + r) & 3) + r] = aes_rsbox(s[4 * c + r]);
  memcpy(s, t, 16);
}

static void aes_mix_columns(uint8_t* s) {
  for (uint8_t c = 0; c < 4; c++) {
    uint8_t* p = s + 4 * c;
    uint8_t a0 = p[0], a1 = p[1], a2 = p[2], a3 = p[3];
    p[0] = aes_xtime(a0) ^ (aes_xtime(a1) ^ a1) ^ a2 ^ a3;
    p[1] = a0 ^ aes_xtime(a1) ^ (aes_xtime(a2) ^ a2) ^ a3;
    p[2] = a0 ^ a1 ^ aes_xtime(a2) ^ (aes_xtime(a3) ^ a3);
    p[3] = (aes_xtime(a0) ^ a0) ^ a1 ^ a2 ^ aes_xtime(a3);
  }
}

static void aes_inv_mix_columns(uint8_t* s) {
  for (uint8_t c = 0; c < 4; c++) {
    uint8_t* p = s + 4 * c;
    uint8_t a0 = p[0], a1 = p[1], a2 = p[2], a3 = p[3];
    p[0] = aes_mul(a0, 14) ^ aes_mul(a1, 11) ^ aes_mul(a2, 13) ^ aes_mul(a3, 9);
    p[1] = aes_mul(a0, 9) ^ aes_mul(a1, 14) ^ aes_mul(a2, 11) ^ aes_mul(a3, 13);
    p[2] = aes_mul(a0, 13) ^ aes_mul(a1, 9) ^ aes_mul(a2, 14) ^ aes_mul(a3, 11);
    p[3] = aes_mul(a0, 11) ^ aes_mul(a1, 13) ^ aes_mul(a2, 9) ^ aes_mul(a3, 14);
  }
}

// Шифрование одного блока 16 байт (in и out могут совпадать). Ключ уже задан aes_set_key*.
static void aes_encrypt_block(const uint8_t in[16], uint8_t out[16]) {
  uint8_t s[16];
  memcpy(s, in, 16);
  aes_add_rk(s, 0);
  for (uint8_t r = 1; r < 10; r++) {
    aes_sub_shift(s);
    aes_mix_columns(s);
    aes_add_rk(s, r);
  }
  aes_sub_shift(s);
  aes_add_rk(s, 10);
  memcpy(out, s, 16);
}

static void aes_decrypt_block(const uint8_t in[16], uint8_t out[16]) {
  uint8_t s[16];
  memcpy(s, in, 16);
  aes_add_rk(s, 10);
  for (uint8_t r = 9; r >= 1; r--) {
    aes_inv_shift_sub(s);
    aes_add_rk(s, r);
    aes_inv_mix_columns(s);
  }
  aes_inv_shift_sub(s);
  aes_add_rk(s, 0);
  memcpy(out, s, 16);
}

#endif
