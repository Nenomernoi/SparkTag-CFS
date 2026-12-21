# SparkTag-CFS

**English** · [Русский](#sparktag-cfs-ru)

**Contents (EN):** [About](#about) · [3D print on Creality Cloud](#creality-cloud-3d-model) · [System overview](#system-overview) · [Videos](#videos) · [Components / BOM](#components--bill-of-materials) · [Root access on SparkX i7](#root-access-on-sparkx-i7) · [Result on the printer](#result-on-the-printer) · [UI & app screenshots](#ui--app-screenshots) · [Repository layout](#repository-layout) · [Arduino station](#quick-start--arduino-station) · [Desktop app](#quick-start--desktop-app) · [License](#license--contributions)

<img src="docs/images/preview_real_photo.jpg" alt="SparkTag CFS RFID station (real photo)" width="380">

Standalone **RFID tag read/write station** (Arduino Nano or Uno + MFRC522 + round ST7789) and a **desktop 3MF → printer utility** for **Creality SparkX i7** with CFS / CFS Lite: sync filaments from Creality Print projects to the printer database, the on-screen brand menu, and the station’s `materials.h`.

<a id="about"></a>

## About SparkTag-CFS

The whole system gives third-party filament spools (FDplast, StarPlast, PlastOFF, Codex, and any others) full RFID support in Creality CFS / CFS Lite: you put a spool into the slot — and SparkX i7 itself detects the brand, plastic type, color, and required print settings without manual selection on the screen.

You can easily find ready-made solutions, but they did not suit the author: using an ESP felt unnecessary when an Arduino Nano was already on hand. Other systems often lack third-party manufacturers. After enabling root on the printer, filament data turned out to live in ordinary JSON files that are straightforward to extend. The desktop program loads a prepared `.3mf` (with all your third-party filaments, or one at a time — duplicates are detected and only new entries are added), pushes profiles to the printer and updates the station firmware lists.

| Component | Role |
|-----------|------|
| **RFID station** | On-desk device to program and verify MIFARE Classic 1K tags used with CFS, with a round TFT menu (read, write, history, theme). |
| **3MF → printer** | Python tool (`3mf_to_printer`) that reads a Creality Print `.3mf`, updates `material_database.json` / `material_option.brands.json` on the printer (SSH) or locally, and keeps `cfs_st7789_station/materials.h` in sync. |

Hardware and firmware are self-contained in `cfs_st7789_station/` (no external Arduino libraries). The GUI supports drag-and-drop via bundled `tkinterdnd2/` (optional).

<a id="creality-cloud-3d-model"></a>

### 3D model on Creality Cloud

Download the printable enclosure and RFID spool holders: **[SparkTag CFS on Creality Cloud](https://www.crealitycloud.com/model-detail/sparktag-cfs?profileId=6b27bd2588760e9b0b0841d6)** (CC BY).

**Suggested print settings:** layer height **0.2 mm**, **3** walls, **20%** infill, **2** plates, about **50.6 g** filament (per the published profile).

<a id="system-overview"></a>

## System overview (four blocks)

1. **PC program (Windows / Linux)** — Takes ready-made filament profiles directly from Creality Print `.3mf` projects, loads them into the printer database and brand menu (with protection against cloud reset), stores backups, and updates `materials.h` for the station firmware so lists on the printer and on the device always match.

2. **Standalone RFID programmer (Arduino Nano + RC522 + 1.9″ IPS display + button + LED + buzzer, v5B enclosure)** — Runs from USB-C without a PC. Reads existing tags and writes new ones in Creality CFS format from the on-device menu: pick brand, material, and color; hold the tag against the bottom of the enclosure — done.

3. **Unified firmware (`cfs_st7789_station`)** — Single-button control (short press, double press, hold), color UI, color list with central cursor, quick **WRITE SAME** re-write, write history, and CFS-compatible encoding.

4. **Printed RFID tag holders for spools** — Snap onto third-party spool flanges (several spool types) and position the tag in the CFS Lite antenna read zone.

**Typical workflow:** run the `.3mf` through the desktop app once → profiles go to the printer and the station → write a tag on the station → clip the tag into the holder on the spool → load the spool into the CFS → the printer recognizes it automatically.

Full project archive: **[github.com/Nenomernoi/SparkTag-CFS](https://github.com/Nenomernoi/SparkTag-CFS)**

<a id="videos"></a>

## Videos

| Writing an RFID tag | Reading an RFID tag | Desktop app walkthrough |
|:---:|:---:|:---:|
| [![Writing RFID tag](https://img.youtube.com/vi/ESD1b81Ofxs/hqdefault.jpg)](https://youtu.be/ESD1b81Ofxs) | [![Reading RFID tag](https://img.youtube.com/vi/bELTPwwh-OM/hqdefault.jpg)](https://youtu.be/bELTPwwh-OM) | [![Desktop app walkthrough](https://img.youtube.com/vi/O1cSZ-LPnIg/hqdefault.jpg)](https://youtu.be/O1cSZ-LPnIg) |

- Writing: [https://youtu.be/ESD1b81Ofxs](https://youtu.be/ESD1b81Ofxs)
- Reading: [https://youtu.be/bELTPwwh-OM](https://youtu.be/bELTPwwh-OM)
- How to use the app: [https://youtu.be/O1cSZ-LPnIg](https://youtu.be/O1cSZ-LPnIg)

<a id="components--bill-of-materials"></a>

## Components / Bill of Materials

![Components and BOM overview](docs/images/components_bom.jpg)

| Part | Qty |
|------|-----|
| IPS ST7789 display 1.9″ (170×320, SPI, 8-pin) | 1 |
| Arduino Nano (ATmega328P, USB-C) | 1 |
| RFID module MFRC522 (13.56 MHz) | 1 |
| Breadboard 50×70 mm | 1 |
| RGB LED 5 mm (common cathode, 4-pin) | 1 |
| Passive piezo buzzer 5 V | 1 |
| Tactile switch 6×6 mm (8 mm stem) | 1 |
| Resistors 1 kΩ (R1–R5, R12) | 6 |
| Resistors 2 kΩ (R6–R10, R13) | 6 |
| Resistors 4.7 kΩ (R14–R16) | 3 |
| Resistor 100 Ω (R11) | 1 |
| Electrolytic capacitors Ø5 mm: 220 µF 16 V (C1), 100 µF 10 V (C3), 22 µF 10 V (C5) | 1 each |
| Ceramic capacitors 100 nF / 104 (C2, C4, C6) | 3 |
| Self-tapping screws M2×6 (display) | 4 |
| Self-tapping screws M3×20/22 (enclosure) | 4 |

Assembly: [`schematic/`](schematic/) (KiCad, EasyEDA, [EN PDF](schematic/CFS_RFID_assembly_EN.pdf), [RU PDF](schematic/CFS_RFID_sborka_RU.pdf)).

<a id="root-access-on-sparkx-i7"></a>

## How to find Root access in SparkX i7 settings

![Root access setting (English UI)](docs/images/root_access_en.png)

<a id="result-on-the-printer"></a>

## Result on the printer

**Filaments** after sync:

![Filament list on SparkX i7](docs/images/printer_filaments_result.jpg)

**Brands** on the printer:

![Brand menu on SparkX i7](docs/images/printer_brands_result.jpg)

<a id="ui--app-screenshots"></a>

## UI & app screenshots

**Station (dark theme):**

![Station UI (dark theme)](design_final/overview_dark.png)

**Desktop app (filament upload to printer):**

![Desktop app overview (EN, light)](design_final/app/overview_en_light.png)

![Desktop app overview (EN, dark)](design_final/app/overview_en_dark.png)

More UI flows: [`design_final/light/`](design_final/light/), [`design_final/dark/`](design_final/dark/), [`design_final/app/`](design_final/app/).

---

<a id="repository-layout"></a>

## Repository layout

| Path | Contents |
|------|----------|
| [`cfs_st7789_station/`](cfs_st7789_station/) | Unified firmware (10 files). Open `cfs_st7789_station.ino` in Arduino IDE. |
| [`3mf_to_printer/`](3mf_to_printer/) | `3mf_to_printer_gui.py`, `3mf_to_printer.py`, [`tkinterdnd2/`](3mf_to_printer/tkinterdnd2/) |
| [`schematic/`](schematic/) | EasyEDA JSON, KiCad schematic, netlist, preview PNG, [EN](schematic/CFS_RFID_assembly_EN.pdf) / [RU](schematic/CFS_RFID_sborka_RU.pdf) assembly PDFs |
| [`docs/`](docs/) | Creality Print `.3mf` guides: [EN](docs/Creality_Print_3MF_guide_EN.pdf), [RU](docs/Creality_Print_3MF_guide_RU.pdf); [documentation photos](docs/images/) |
| [`models/`](models/) | Printable `.3mf` holders / enclosure parts |
| [`design_final/`](design_final/) | UI screenshots and app screen flows (`light/`, `dark/`, `app/`) |
| [`SparkX_RFID_Station.exe`](SparkX_RFID_Station.exe) | Prebuilt Windows desktop app |
| [`SparkX_RFID_Station-x86_64.AppImage`](SparkX_RFID_Station-x86_64.AppImage) | Prebuilt Linux x86_64 app (`chmod +x` if needed) |
| [`README_ru.txt`](README_ru.txt) | Russian quick reference (wiring, flash, run) |

Wiring diagram (preview): [`schematic/cfs_st7789_station_preview.png`](schematic/cfs_st7789_station_preview.png)

---

<a id="quick-start--arduino-station"></a>

## Quick start — Arduino station

1. Install **Arduino IDE** 2.x (or 1.8.x).
2. Open **`cfs_st7789_station/cfs_st7789_station.ino`** — all code is in the sketch folder; **no library Manager installs**.
3. **Board:**
   - Typical Nano: *Arduino Nano*, processor *ATmega328P (Old Bootloader)* or *ATmega328P* (match your board).
   - Nano with Optiboot or **Arduino Uno**: *Arduino Uno*.
4. Select the serial port → **Upload**.

Tunable defines at the top of the `.ino`: buzzer type, RGB common cathode/anode, `TFT_ROTATION`, `TFT_SPI_HZ` (lower if the display shows noise).

### Wiring (summary)

| Module | Connections |
|--------|----------------|
| **RC522** | SDA (SS) → D10, SCK → D13, MOSI → D11, MISO → D12, RST → A5, **3.3 V** |
| **ST7789** | CS → D9, DC → D8, RES → D7, SCL → D13, SDA → D11, BLK → D6 (logic via 1 kΩ / 2 kΩ dividers), **3.3 V** |
| **Button** | D2 → GND |
| **Buzzer** | D4 |
| **RGB LED (common cathode)** | R → A0, G → A1, B → A2 |

Full details: [`README_ru.txt`](README_ru.txt) and [`schematic/`](schematic/).

---

<a id="quick-start--desktop-app"></a>

## Quick start — desktop app

**Option A — prebuilt**

- **Windows:** run [`SparkX_RFID_Station.exe`](SparkX_RFID_Station.exe).
- **Linux:** `./SparkX_RFID_Station-x86_64.AppImage` (executable bit should be set in the repo).

Keep `3mf_to_printer/` and `cfs_st7789_station/` **next to each other** (same layout as this repository) so the app finds `materials.h` and reports Nano flash usage.

**Option B — from source**

- **Python 3.8+** with **Tkinter** (on Ubuntu: `sudo apt install python3-tk`).
- From repo root:

```bash
cd 3mf_to_printer
python3 3mf_to_printer_gui.py
```

CLI (printer over SSH, default IP placeholder `192.168.1.100`):

```bash
python3 3mf_to_printer.py your_project.3mf --printer
python3 3mf_to_printer.py your_project.3mf --printer 192.168.1.100
```

After editing filament lists in the GUI, **re-flash** the station so `materials.h` changes take effect on the device.

---

<a id="license--contributions"></a>

## License & contributions

Source and docs are provided as-is for the SparkTag-CFS community project. Open issues or PRs on GitHub for fixes and improvements.

---

<a id="sparktag-cfs-ru"></a>

# SparkTag-CFS (RU)

[English](#sparktag-cfs) · **Русский**

**Содержание (RU):** [О проекте](#о-проекте) · [3D-модель на Creality Cloud](#creality-cloud-3d-модель) · [Состав системы](#состав-системы) · [Видео](#видео-инструкции) · [Элементная база](#элементная-база) · [Root-доступ](#как-включить-root-доступ-на-принтере) · [На принтере](#как-это-выглядит-на-принтере) · [Скриншоты](#скриншоты-ui-и-приложения) · [Репозиторий](#состав-репозитория) · [Arduino](#быстрый-старт--станция-arduino) · [Программа для ПК](#быстрый-старт--программа-для-пк) · [Лицензия](#лицензия)

<img src="docs/images/preview_real_photo.jpg" alt="Станция SparkTag CFS (фото)" width="380">

Автономная **станция чтения/записи RFID-меток** (Arduino Nano или Uno + MFRC522 + круглый ST7789) и **настольная утилита 3MF → принтер** для **Creality SparkX i7** с CFS / CFS Lite: перенос филаментов из проекта Creality Print в базу принтера, меню брендов на экране и в `materials.h` станции.

<a id="о-проекте"></a>

## О проекте

Вся система даёт сторонним катушкам филамента (FDplast, StarPlast, PlastOFF, Codex и любым другим) полноценную поддержку RFID в Creality CFS / CFS Lite: ставите катушку в слот — и SparkX i7 сам определяет бренд, тип пластика, цвет и нужные настройки печати без ручного выбора на экране.

Готовые решения есть, но автору они не подошли: использовать ESP показалось лишним, когда в запасе уже лежит Arduino Nano. В других системах часто нет сторонних производителей. После включения root на принтере оказалось, что данные хранятся в обычных JSON-файлах, которые легко дополнять. Программа для ПК загружает подготовленный `.3mf` со всеми сторонними филаментами (можно добавлять и по одному — дубликаты отфильтровываются, в базу попадает только новое), заливает профили в принтер и синхронизирует списки на станции.

| Компонент | Назначение |
|-----------|------------|
| **RFID-станция** | Настольное устройство для программирования и проверки меток MIFARE Classic 1K под CFS, круглый TFT-меню (чтение, запись, история, тема). |
| **3MF → принтер** | Python (`3mf_to_printer`): читает `.3mf` Creality Print, обновляет `material_database.json` / `material_option.brands.json` на принтере (SSH) или локально, синхронизирует `cfs_st7789_station/materials.h`. |

Прошивка в `cfs_st7789_station/` — без внешних библиотек Arduino. В GUI есть перетаскивание файлов через `tkinterdnd2/` (необязательно).

<a id="creality-cloud-3d-модель"></a>

### 3D-модель на Creality Cloud

Корпус станции и держатели меток на катушки: **[СпаркТэг CFS на Creality Cloud](https://www.crealitycloud.com/ru/model-detail/sparktag-cfs?profileId=6b27bd2588760e9b0b0841d6)** (CC BY).

**Рекомендуемые настройки печати:** слой **0,2 мм**, **3** стенки, **20%** заполнение, **2** пластины, около **50,6 г** пластика (по опубликованному профилю).

<a id="состав-системы"></a>

## Состав системы (четыре блока)

1. **Программа для ПК (Windows / Linux)** — Берёт готовые профили филаментов из `.3mf`-проектов Creality Print, загружает их в базу принтера и меню брендов (с защитой от сброса облаком), хранит резервные копии и обновляет `materials.h` для прошивки станции, чтобы списки на принтере и в приборе совпадали.

2. **Автономный прибор-программатор RFID (Arduino Nano + RC522 + IPS-экран 1,9″ + кнопка + светодиод + пищалка в корпусе v5B)** — Работает без ПК от USB-C. Считывает существующие метки и записывает новые в формате Creality CFS с экрана прибора: выбираете бренд, материал и цвет, прикладываете метку к низу корпуса — готово.

3. **Единая прошивка (`cfs_st7789_station`)** — Управление одной кнопкой (короткое, двойное нажатие и удержание), цветной интерфейс, прокрутка цветов с центральным курсором, быстрая повторная запись той же метки (**WRITE SAME**), история записей и кодирование в формат CFS.

4. **Печатные вставки-держатели RFID-меток на катушки** — Защёлкиваются на фланец сторонней катушки (под разные типы) и фиксируют метку в зоне считывания антенн CFS Lite.

**Цепочка работы:** один раз прогнали `.3mf` через программу → профили на принтере и в приборе → записали метку на станции → вставили в держатель на катушке → поставили катушку в CFS → принтер узнал её сам.

Полный архив: **[github.com/Nenomernoi/SparkTag-CFS](https://github.com/Nenomernoi/SparkTag-CFS)**

<a id="видео-инструкции"></a>

## Видео-инструкции

| Запись RFID-метки | Чтение RFID-метки | Как пользоваться приложением |
|:---:|:---:|:---:|
| [![Видео записи](https://img.youtube.com/vi/ESD1b81Ofxs/hqdefault.jpg)](https://youtu.be/ESD1b81Ofxs) | [![Видео чтения](https://img.youtube.com/vi/bELTPwwh-OM/hqdefault.jpg)](https://youtu.be/bELTPwwh-OM) | [![Обзор приложения](https://img.youtube.com/vi/O1cSZ-LPnIg/hqdefault.jpg)](https://youtu.be/O1cSZ-LPnIg) |

- Видео записи: [https://youtu.be/ESD1b81Ofxs](https://youtu.be/ESD1b81Ofxs)
- Видео чтения: [https://youtu.be/bELTPwwh-OM](https://youtu.be/bELTPwwh-OM)
- Как пользоваться приложением: [https://youtu.be/O1cSZ-LPnIg](https://youtu.be/O1cSZ-LPnIg)

<a id="элементная-база"></a>

## Элементная база

![Элементная база прибора](docs/images/components_bom.jpg)

| Деталь | Кол-во |
|--------|--------|
| Дисплей IPS ST7789 1,9″ (170×320, SPI, 8-контактный) | 1 |
| Arduino Nano (ATmega328P, USB-C) | 1 |
| Модуль RFID MFRC522 (13,56 МГц) | 1 |
| Макетная плата 50×70 мм | 1 |
| Светодиод RGB 5 мм (общий катод, 4-контактный) | 1 |
| Пассивный пьезоизлучатель 5 В | 1 |
| Тактовая кнопка 6×6 мм (шток 8 мм) | 1 |
| Резисторы 1 кОм (R1–R5, R12) | 6 |
| Резисторы 2 кОм (R6–R10, R13) | 6 |
| Резисторы 4,7 кОм (R14–R16) | 3 |
| Резистор 100 Ом (R11) | 1 |
| Электролиты Ø5 мм: 220 мкФ 16 В (C1), 100 мкФ 10 В (C3), 22 мкФ 10 В (C5) | по 1 |
| Керамика 100 нФ / 104 (C2, C4, C6) | 3 |
| Саморезы M2×6 (дисплей) | 4 |
| Саморезы M3×20/22 (корпус) | 4 |

Сборка: [`schematic/`](schematic/) (KiCad, EasyEDA, [PDF RU](schematic/CFS_RFID_sborka_RU.pdf), [PDF EN](schematic/CFS_RFID_assembly_EN.pdf)).

<a id="как-включить-root-доступ-на-принтере"></a>

## Как включить Root-доступ на принтере

![Root-доступ в настройках (русский интерфейс)](docs/images/root_access_ru.png)

<a id="как-это-выглядит-на-принтере"></a>

## Как это выглядит на принтере

**Филаменты** после синхронизации:

![Список филаментов на SparkX i7](docs/images/printer_filaments_result.jpg)

**Бренды** на принтере:

![Меню брендов на SparkX i7](docs/images/printer_brands_result.jpg)

<a id="скриншоты-ui-и-приложения"></a>

## Скриншоты UI и приложения

**Станция (тёмная тема):**

![Интерфейс станции (тёмная тема)](design_final/overview_dark.png)

**Программа заливки брендов в принтер:**

![Обзор программы (RU, светлая)](design_final/app/overview_ru_light.png)

![Обзор программы (RU, тёмная)](design_final/app/overview_ru_dark.png)

Другие экраны: [`design_final/light/`](design_final/light/), [`design_final/dark/`](design_final/dark/), [`design_final/app/`](design_final/app/).

---

<a id="состав-репозитория"></a>

## Состав репозитория

| Путь | Содержимое |
|------|------------|
| [`cfs_st7789_station/`](cfs_st7789_station/) | Единая прошивка (10 файлов). Открыть `cfs_st7789_station.ino` в Arduino IDE. |
| [`3mf_to_printer/`](3mf_to_printer/) | `3mf_to_printer_gui.py`, `3mf_to_printer.py`, [`tkinterdnd2/`](3mf_to_printer/tkinterdnd2/) |
| [`schematic/`](schematic/) | EasyEDA JSON, схема KiCad, netlist, превью PNG, PDF сборки [RU](schematic/CFS_RFID_sborka_RU.pdf) / [EN](schematic/CFS_RFID_assembly_EN.pdf) |
| [`docs/`](docs/) | Инструкции по `.3mf` Creality Print: [RU](docs/Creality_Print_3MF_guide_RU.pdf), [EN](docs/Creality_Print_3MF_guide_EN.pdf); [фото для документации](docs/images/) |
| [`models/`](models/) | Печатные `.3mf` (держатели / корпус) |
| [`design_final/`](design_final/) | Скриншоты UI станции и экранов программы |
| [`SparkX_RFID_Station.exe`](SparkX_RFID_Station.exe) | Сборка для Windows |
| [`SparkX_RFID_Station-x86_64.AppImage`](SparkX_RFID_Station-x86_64.AppImage) | AppImage Linux x86_64 |
| [`README_ru.txt`](README_ru.txt) | Краткая справка на русском |

Схема (превью): [`schematic/cfs_st7789_station_preview.png`](schematic/cfs_st7789_station_preview.png)

---

<a id="быстрый-старт--станция-arduino"></a>

## Быстрый старт — станция Arduino

1. **Arduino IDE** 2.x (или 1.8.x).
2. Открыть **`cfs_st7789_station/cfs_st7789_station.ino`** — библиотеки из Менеджера **не нужны**.
3. **Плата:**
   - Обычная Nano: *Arduino Nano*, процессор *ATmega328P (Old Bootloader)* или *ATmega328P*;
   - Nano с Optiboot или **Uno**: *Arduino Uno*.
4. Порт → **Загрузить**.

Параметры в начале `.ino`: тип пищалки, RGB (катод/анод), `TFT_ROTATION`, `TFT_SPI_HZ`.

### Подключение (кратко)

| Модуль | Соединения |
|--------|------------|
| **RC522** | SDA (SS) → D10, SCK → D13, MOSI → D11, MISO → D12, RST → A5, **3.3 V** |
| **ST7789** | CS → D9, DC → D8, RES → D7, SCL → D13, SDA → D11, BLK → D6 (делители 1 кΩ / 2 kΩ), **3.3 V** |
| **Кнопка** | D2 → GND |
| **Пищалка** | D4 |
| **RGB (общий катод)** | R → A0, G → A1, B → A2 |

Подробнее: [`README_ru.txt`](README_ru.txt), [`schematic/`](schematic/).

---

<a id="быстрый-старт--программа-для-пк"></a>

## Быстрый старт — программа для ПК

**Вариант А — готовые сборки**

- **Windows:** [`SparkX_RFID_Station.exe`](SparkX_RFID_Station.exe).
- **Linux:** `./SparkX_RFID_Station-x86_64.AppImage`.

Папки `3mf_to_printer/` и `cfs_st7789_station/` должны лежать **рядом**, как в этом репозитории.

**Вариант Б — из исходников**

- **Python 3.8+** и **Tkinter** (Ubuntu: `sudo apt install python3-tk`).

```bash
cd 3mf_to_printer
python3 3mf_to_printer_gui.py
```

CLI (принтер по SSH, IP по умолчанию — заглушка `192.168.1.100`):

```bash
python3 3mf_to_printer.py проект.3mf --printer
python3 3mf_to_printer.py проект.3mf --printer 192.168.1.100
```

После правки списков филаментов в программе — **перепрошейте** станцию из Arduino IDE.

---

<a id="лицензия"></a>

## Лицензия

Материалы публикуются как есть для проекта SparkTag-CFS. Замечания и PR — на GitHub.