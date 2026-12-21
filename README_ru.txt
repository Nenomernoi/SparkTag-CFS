CFS RFID-станция для Creality SparkX i7 — итоговый комплект (13.12.2026)
=====================================================================

Что внутри
----------
cfs_st7789_station/   — единая прошивка станции (Arduino Nano / Uno), 10 файлов.
                        Открывать сразу cfs_st7789_station/cfs_st7789_station.ino в Arduino IDE.
3mf_to_printer/       — программа для ПК: 3mf_to_printer_gui.py (окно) + 3mf_to_printer.py (ядро)
                        + tkinterdnd2/ (перетаскивание файлов в окно, необязательно).
schematic/            — схема станции:
                        cfs_st7789_station_easyeda.json — импорт в EasyEDA (File -> Import -> EasyEDA);
                        cfs_st7789_station.kicad_sch    — то же для KiCad;
                        cfs_st7789_station_netlist.txt  — список соединений (для проверки проводки);
                        cfs_st7789_station_preview.png  — картинка схемы.
3D-модели держателей меток лежат отдельно, файлом .3mf (не в этом архиве).

Подключение (кратко, подробно — на схеме)
------------------------------------------
RC522:  SDA(SS) -> D10, SCK -> D13, MOSI -> D11, MISO -> D12, RST -> A5, питание 3.3V.
ST7789: CS -> D9, DC -> D8, RES -> D7, SCL -> D13, SDA -> D11, BLK -> D6
        (сигналы дисплея через делители 1 кОм / 2 кОм), VCC 3.3V.
Кнопка: D2 -> GND.   Пищалка: D4.   RGB-светодиод (общий катод): R -> A0, G -> A1, B -> A2.

Как прошить станцию
-------------------
1. Arduino IDE 2.x (или 1.8.x). Библиотеки ставить не нужно — всё уже внутри папки скетча.
2. Открыть cfs_st7789_station/cfs_st7789_station.ino.
3. Плата:
   - обычная Nano: Tools -> Board -> Arduino Nano, Processor -> ATmega328P (Old Bootloader)
     или ATmega328P (новый загрузчик) — какой подходит вашей плате;
   - Nano с прошитым Optiboot или Uno: Board -> Arduino Uno.
4. Выбрать порт и нажать Upload.
Размер: 27 516 Б Flash (Nano: из 30 720 Б, Uno/Optiboot: из 32 256 Б), RAM 766 Б из 2 048 Б.
Настройки в начале .ino: BUZZ_ACTIVE (0 — пассивная пищалка, 1 — активный зуммер),
RGB_COMMON_ANODE (0 — общий катод, 1 — общий анод), TFT_ROTATION (0 / 2),
TFT_SPI_HZ (4000000UL, если на экране «снег»).

Как запустить программу для принтера
------------------------------------
Нужен Python 3.8+ с Tkinter.
  Windows: python.org (галочка "tcl/tk" включена по умолчанию), затем двойной клик по
           3mf_to_printer/3mf_to_printer_gui.py или в консоли:  py 3mf_to_printer_gui.py
  Linux (Ubuntu): sudo apt install python3-tk
           cd 3mf_to_printer && python3 3mf_to_printer_gui.py
Папки 3mf_to_printer/ и cfs_st7789_station/ держите рядом (как в архиве): программа сама находит
cfs_st7789_station/materials.h, показывает расчёт Flash для Nano (лимит 30 720 Б) и записывает
туда изменённые списки производителей / материалов / цветов. После правки списка — заново
прошить станцию из Arduino IDE.
Без tkinterdnd2 программа тоже работает — файлы добавляются кнопкой «Добавить…».
