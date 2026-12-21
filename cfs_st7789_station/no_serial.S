; no_serial.S - заглушка символа Serial.
; MFRC522.cpp упоминает Serial только в отладочных Dump-функциях (их скетч не вызывает), но из-за этого
; линкер подтягивал из ядра HardwareSerial0 с прерываниями UART: ~0.8 КБ флеша и 157 Б ОЗУ впустую.
; Здесь Serial определён пустым: ядро UART не подключается, а сам символ выкидывается (--gc-sections).
.section .bss.no_serial_stub,"aw",@nobits
.global Serial
Serial: .skip 1
