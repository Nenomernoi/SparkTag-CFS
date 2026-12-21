# SparkTag-CFS

**English** · [Русский](#sparktag-cfs-ru)

Standalone **RFID tag read/write station** (Arduino Nano or Uno + MFRC522 + round ST7789) and a **desktop 3MF → printer utility** for **Creality SparkX i7** with CFS: sync filaments from Creality Print projects to the printer database, the on-screen brand menu, and the station’s `materials.h`.

![Station UI (light theme)](design_final/overview_light.png)

![Desktop app overview](design_final/app/overview_en_light.png)

---

## What is SparkTag-CFS?

| Component | Role |
|-----------|------|
| **RFID station** | On-desk device to program and verify MIFARE Classic 1K tags used with CFS, with a round TFT menu (read, write, history, theme). |
| **3MF → printer** | Python tool (`3mf_to_printer`) that reads a Creality Print `.3mf`, updates `material_database.json` / `material_option.brands.json` on the printer (SSH) or locally, and keeps `cfs_st7789_station/materials.h` in sync. |

Hardware and firmware are self-contained in `cfs_st7789_station/` (no external Arduino libraries). The GUI supports drag-and-drop via bundled `tkinterdnd2/` (optional).

---

## Repository layout

| Path | Contents |
|------|----------|
| [`cfs_st7789_station/`](cfs_st7789_station/) | Unified firmware (10 files). Open `cfs_st7789_station.ino` in Arduino IDE. |
| [`3mf_to_printer/`](3mf_to_printer/) | `3mf_to_printer_gui.py`, `3mf_to_printer.py`, [`tkinterdnd2/`](3mf_to_printer/tkinterdnd2/) |
| [`schematic/`](schematic/) | EasyEDA JSON, KiCad schematic, netlist, preview PNG, [EN](schematic/CFS_RFID_assembly_EN.pdf) / [RU](schematic/CFS_RFID_sborka_RU.pdf) assembly PDFs |
| [`docs/`](docs/) | Creality Print `.3mf` guides: [EN](docs/Creality_Print_3MF_guide_EN.pdf), [RU](docs/Creality_Print_3MF_guide_RU.pdf) |
| [`models/`](models/) | Printable `.3mf` holders / enclosure parts |
| [`design_final/`](design_final/) | UI screenshots and app screen flows (`light/`, `dark/`, `app/`) |
| [`SparkX_RFID_Station.exe`](SparkX_RFID_Station.exe) | Prebuilt Windows desktop app |
| [`SparkX_RFID_Station-x86_64.AppImage`](SparkX_RFID_Station-x86_64.AppImage) | Prebuilt Linux x86_64 app (`chmod +x` if needed) |
| [`README_ru.txt`](README_ru.txt) | Russian quick reference (wiring, flash, run) |

Wiring diagram (preview): [`schematic/cfs_st7789_station_preview.png`](schematic/cfs_st7789_station_preview.png)

---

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

## License & contributions

Source and docs are provided as-is for the SparkTag-CFS community project. Open issues or PRs on GitHub for fixes and improvements.

---

<a id="sparktag-cfs-ru"></a>

# SparkTag-CFS (RU)

[English](#sparktag-cfs) · **Русский**

Автономная **станция чтения/записи RFID-меток** (Arduino Nano или Uno + MFRC522 + круглый ST7789) и **настольная утилита 3MF → принтер** для **Creality SparkX i7** с CFS: перенос филаментов из проекта Creality Print в базу принтера, меню брендов на экране и в `materials.h` станции.

![Интерфейс станции (светлая тема)](design_final/overview_light.png)

![Обзор программы для ПК](design_final/app/overview_ru_light.png)

---

## Что такое SparkTag-CFS?

| Компонент | Назначение |
|-----------|------------|
| **RFID-станция** | Настольное устройство для программирования и проверки меток MIFARE Classic 1K под CFS, круглый TFT-меню (чтение, запись, история, тема). |
| **3MF → принтер** | Python (`3mf_to_printer`): читает `.3mf` Creality Print, обновляет `material_database.json` / `material_option.brands.json` на принтере (SSH) или локально, синхронизирует `cfs_st7789_station/materials.h`. |

Прошивка в `cfs_st7789_station/` — без внешних библиотек Arduino. В GUI есть перетаскивание файлов через `tkinterdnd2/` (необязательно).

---

## Состав репозитория

| Путь | Содержимое |
|------|------------|
| [`cfs_st7789_station/`](cfs_st7789_station/) | Единая прошивка (10 файлов). Открыть `cfs_st7789_station.ino` в Arduino IDE. |
| [`3mf_to_printer/`](3mf_to_printer/) | `3mf_to_printer_gui.py`, `3mf_to_printer.py`, [`tkinterdnd2/`](3mf_to_printer/tkinterdnd2/) |
| [`schematic/`](schematic/) | EasyEDA JSON, схема KiCad, netlist, превью PNG, PDF сборки [RU](schematic/CFS_RFID_sborka_RU.pdf) / [EN](schematic/CFS_RFID_assembly_EN.pdf) |
| [`docs/`](docs/) | Инструкции по `.3mf` Creality Print: [RU](docs/Creality_Print_3MF_guide_RU.pdf), [EN](docs/Creality_Print_3MF_guide_EN.pdf) |
| [`models/`](models/) | Печатные `.3mf` (держатели / корпус) |
| [`design_final/`](design_final/) | Скриншоты UI станции и экранов программы |
| [`SparkX_RFID_Station.exe`](SparkX_RFID_Station.exe) | Сборка для Windows |
| [`SparkX_RFID_Station-x86_64.AppImage`](SparkX_RFID_Station-x86_64.AppImage) | AppImage Linux x86_64 |
| [`README_ru.txt`](README_ru.txt) | Краткая справка на русском |

Схема (превью): [`schematic/cfs_st7789_station_preview.png`](schematic/cfs_st7789_station_preview.png)

---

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

## Лицензия

Материалы публикуются как есть для проекта SparkTag-CFS. Замечания и PR — на GitHub.