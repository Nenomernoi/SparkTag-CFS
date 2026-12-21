#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
3mf_to_printer_gui.py - окно для 3mf_to_printer.py (Linux и Windows, нужен только Python 3 с Tkinter).

Запуск:  Linux:   python3 3mf_to_printer_gui.py
         Windows: двойной щелчок или  py 3mf_to_printer_gui.py
Файл 3mf_to_printer.py должен лежать рядом.

Окно: боковое меню (Заливка 3MF, Филаменты, materials.h, Бэкапы, Журнал, Настройки), карточка принтера внизу меню.
Проекты .3mf можно перетаскивать в окно (нужна библиотека tkinterdnd2; без неё - только кнопка «Добавить…»).
«Залить на принтер» доступна только после успешной «Проверить»; любая правка проектов/опций требует новой проверки.
Настройки: Linux ~/.config/3mf_to_printer/settings.json, Windows %APPDATA%\\3mf_to_printer\\settings.json
(пароль НЕ сохраняется). Пароль передаётся ssh через SSH_ASKPASS - только в памяти процесса.
"""
import hashlib, importlib, json, os, queue, re, shutil, subprocess, sys, tempfile, threading, time, traceback, zipfile
import tkinter as tk
import tkinter.font as tkfont
from tkinter import filedialog, ttk

# ---------- ПРОФИЛЬ ЭТОГО ПРОЕКТА (фиксированный, переключателя прошивок нет) ----------
FIXED_PROFILE = "nano"        # "nano" - обычная Arduino Nano (30 720 Б) | "optiboot" - Optiboot Uno/Nano (32 256 Б)

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
core = importlib.import_module("3mf_to_printer")        # имя начинается с цифры - через importlib
assert core.FIXED_PROFILE == FIXED_PROFILE, "FIXED_PROFILE в 3mf_to_printer.py и 3mf_to_printer_gui.py должен совпадать"

BACKUP_BASE = os.path.join(os.path.expanduser("~"), "cfs_backup")
DEFAULT_PW = "creality_2025"
HPATH_KEY = "materials_h_station_fixed"        # ключ пути к materials.h в settings.json (свой у каждого проекта)
APP = "3MF -> принтер SparkX i7 (CFS)"          # для совместимости (тесты); в окне - t("app")


# папка скетча станции рядом с программой (exe / AppImage - рядом с самим файлом программы, иначе - рядом с .py)
APP_SKETCH_DIRS = {"nano": "cfs_st7789_station", "optiboot": "cfs_st7789_station"}   # единый скетч для всех Nano/Uno


def app_dir():
    if getattr(sys, "frozen", False):
        return os.path.dirname(os.path.abspath(os.environ.get("APPIMAGE") or sys.executable))
    return os.path.dirname(os.path.abspath(__file__))


def app_sketch_h():
    """<папка программы>/<скетч проекта>/materials.h, если такой файл есть; иначе None."""
    for base in (app_dir(), os.path.dirname(app_dir())):      # рядом с программой или на уровень выше (как в архиве)
        p = os.path.join(base, APP_SKETCH_DIRS[FIXED_PROFILE], "materials.h")
        if os.path.isfile(p):
            return p
    return None

# ---------- перевод интерфейса: ключ -> (русский, английский). Язык меняется сразу ----------
LANG = {"v": "ru"}
TR = {
    "app": ("3MF -> принтер SparkX i7 (CFS)", "3MF -> SparkX i7 printer (CFS)"),
    "projects": ("Проекты Creality Print (.3mf)", "Creality Print projects (.3mf)"),
    "add": ("Добавить…", "Add…"), "remove": ("Убрать", "Remove"),
    "printer": ("Принтер", "Printer"), "user": ("Пользователь:", "User:"),
    "password": ("Пароль (если нет SSH-ключа):", "Password (if no SSH key):"),
    "mh": ("materials.h (необязательно):", "materials.h (optional):"), "browse": ("Обзор…", "Browse…"),
    "o_keep": ("Не трогать существующие (--keep)", "Keep existing as is (--keep)"),
    "o_clean": ("Чистить дубли", "Clean duplicates"),
    "o_lock": ("Защитить файл брендов от облака", "Lock brands file against cloud"),
    "o_rmprint": ("Удалить копии от печати (ID 0000x)", "Remove print copies (ID 0000x)"),
    "o_reboot": ("Перезагрузить после", "Reboot afterwards"),
    "o_hupd": ("Обновлять materials.h", "Update materials.h"),
    "check": ("Проверить", "Check"), "apply": ("Залить на принтер", "Upload to printer"),
    "open_bk": ("Открыть папку копий", "Open backup folder"),
    "reboot_btn": ("Перезагрузить принтер", "Reboot printer"),
    "st_ready": ("Добавь .3mf и нажми «Проверить». Пока ничего не меняется.",
                 "Add a .3mf and press «Check». Nothing is changed yet."),
    "bk_label": ("Папка копий: %s", "Backup folder: %s"),
    "tab_changes": ("Изменения", "Changes"), "tab_log": ("Журнал", "Log"),
    # вкладка «Филаменты»
    "tab_fil": ("Филаменты", "Filaments"),
    "f_search": ("Поиск:", "Search:"), "f_noz": ("Сопло:", "Nozzle:"), "f_all_noz": ("Все", "All"),
    "f_count": ("Показано %d из %d", "Showing %d of %d"),
    "f_count_std": ("Показано %d из %d  (свои %d, стандартные %d)", "Showing %d of %d  (own %d, standard %d)"),
    "f_std": ("Показывать стандартные", "Show standard"),
    "f_scope_own": ("Только свои материалы (ID 9xxxx).", "Own materials only (IDs 9xxxx)."),
    "f_scope_std": ("Свои материалы (ID 9xxxx) и стандартные Generic/Creality (серые).",
                    "Own materials (IDs 9xxxx) and standard Generic/Creality (grey)."),
    "f_src_cache": ("Из кэша: получено с принтера %s %s. Нажми «Обновить с принтера», чтобы прочитать заново.",
                    "From cache: read from printer %s on %s. Press «Refresh from printer» to read again."),
    "bk_del": ("Удалить все бэкапы", "Delete all backups"), "delete": ("Удалить", "Delete"),
    "bk_none": ("Удалять нечего: в папке\n%s\nнайдено копий программы: %d (последнюю удалять не нужно).",
                "Nothing to delete: the folder\n%s\ncontains %d backup(s) of this program (the newest is always kept)."),
    "q_bk_del": ("Будет удалено копий: %d (%s) из папки\n%s\n\nОстанется последняя: %s (%s).\n\n"
                 "Удаляются только папки копий этой программы (имя ГГГГММДД-ЧЧММСС): скачанные с принтера оригиналы, "
                 "залитые файлы (new), materials.h.orig, materials_h_lines.txt. Другие файлы в папке, копии *.bak-ДАТА "
                 "на принтере и рядом с materials.h не трогаются.\n\nУдалить?",
                 "Backups to delete: %d (%s) from the folder\n%s\n\nThe newest one is kept: %s (%s).\n\n"
                 "Only backup folders of this program are removed (named YYYYMMDD-HHMMSS): originals downloaded from the "
                 "printer, uploaded files (new), materials.h.orig, materials_h_lines.txt. Other files in the folder, "
                 "*.bak-DATE copies on the printer and next to materials.h are not touched.\n\nDelete?"),
    "r_bk_del": ("Удалено копий: %d (%s). Осталась последняя: %s.", "Deleted %d backup(s) (%s). Kept the newest: %s."),
    "l_backup": ("Оригиналы сохранены в %s", "Originals saved to %s"),
    "f_refresh": ("Обновить с принтера", "Refresh from printer"),
    "f_nodata": ("Нет данных: нажми «Проверить» или «Обновить с принтера». Показываются только свои материалы (ID 9xxxx).",
                 "No data: press «Check» or «Refresh from printer». Only your own materials (IDs 9xxxx) are shown."),
    "f_src_check": ("Источник: принтер %s, прочитано %s (при «Проверить»).",
                    "Source: printer %s, read at %s (on «Check»)."),
    "f_src_upload": ("Источник: принтер %s после заливки, %s.",
                     "Source: printer %s after upload, %s."),
    "f_src_refresh": ("Источник: принтер %s, прочитано %s (только чтение).",
                      "Source: printer %s, read at %s (read-only)."),
    "st_fil_reading": ("Читаю файлы с принтера (ничего не меняю)…", "Reading printer files (changing nothing)…"),
    "st_fil_done": ("Список филаментов обновлён: %d.", "Filament list updated: %d."),
    "c_id": ("ID", "ID"), "c_brand": ("Бренд", "Brand"), "c_name": ("Название", "Name"), "c_type": ("Тип", "Type"),
    "c_noz": ("Сопло", "Nozzle"), "c_temp": ("Сопло °C (мин–макс)", "Nozzle °C (min–max)"),
    "c_bed": ("Стол °C гл./текст.", "Bed °C smooth/text."), "c_flow": ("Поток", "Flow"), "c_pa": ("PA", "PA"),
    "c_mvs": ("мм³/с", "mm³/s"), "c_h": ("materials.h", "materials.h"), "c_menu": ("Меню", "Menu"),
    "h_mat": ("Материал", "Material"), "h_what": ("Что будет", "Action"),
    "h_detail": ("Подробности (было -> станет)", "Details (old -> new)"),
    "sel_full": ("Выбранная строка целиком", "Selected row, full text"),
    "h_hint": ("Строки для скетча: вставь в materials.h (конец MATS) и перепрошей.",
               "Sketch lines: paste into materials.h (end of MATS) and reflash."),
    "copy": ("Копировать", "Copy"), "copied": ("Строки для materials.h скопированы.", "materials.h lines copied."),
    "theme": ("Тема:", "Theme:"), "lang": ("Язык:", "Language:"),
    "th_light": ("светлая", "light"), "th_dark": ("тёмная", "dark"),
    "bk_dir": ("Папка копий:", "Backup folder:"), "pick_bk": ("Папка для копий", "Backup folder"),
    "pick_3mf": ("Проекты .3mf", ".3mf projects"), "f_3mf": ("Проект 3MF", "3MF project"), "f_all": ("Все", "All"),
    "pick_h": ("materials.h из скетча", "materials.h from the sketch"),
    # таблица
    "w_add": ("добавить", "add"), "w_upd": ("заменить параметры", "replace parameters"),
    "w_pc_del": ("копия от печати: удалить", "print copy: remove"),
    "w_pc_keep": ("копия от печати: оставить", "print copy: keep"),
    "w_dup_clean": ("дубль: почистить", "duplicate: clean"), "w_dup": ("дубль: найден", "duplicate: found"),
    "noz_w": ("сопло", "nozzle"), "w_note": ("заметка", "note"), "w_skip": ("без изменений", "no change"),
    "printer_files": ("(файлы принтера)", "(printer files)"),
    "d_add": ("сопло %s: тип %s, %s °C, стол %s °C (шаблон %s)", "nozzle %s: type %s, %s °C, bed %s °C (template %s)"),
    "d_addv": ("добавлена запись под сопло %s (копия записи %s, %s °C, стол %s °C), ID прежний",
               "added an entry for nozzle %s (copy of the %s entry, %s °C, bed %s °C), ID unchanged"),
    "d_upd": ("сопло %s: изменено полей %d, ID прежний", "nozzle %s: %d fields changed, ID unchanged"),
    "d_pc": ("добавлено принтером при печати (brand %s); наши ID 9xxxx не трогает",
             "added by the printer while printing (brand %s); our 9xxxx IDs are not touched"),
    "d_hdup": ("materials.h: повторяются ID %s", "materials.h: repeated IDs %s"),
    "w_hren": ("materials.h: переименовать", "materials.h: rename"),
    "d_hren": ('%s / "%s" -> %s / "%s" (строка остаётся на месте)', '%s / "%s" -> %s / "%s" (row stays in place)'),
    "st_checked": ("Проверено: добавить %d, обновить %d, дублей %d, копий от печати %d",
                   "Checked: add %d, update %d, duplicates %d, print copies %d"),
    "st_nochange": ("Проверено: изменений нет.", "Checked: no changes."),
    "st_checking": ("Скачиваю и проверяю…", "Downloading and checking…"),
    "st_err": ("Ошибка.", "Error."), "st_cancel": ("Отменено, на принтере ничего не менялось.",
                                                  "Cancelled, nothing was changed on the printer."),
    "st_upload": ("Заливаю…", "Uploading…"), "st_lock": ("Блокировка…", "Locking…"),
    "st_done": ("Готово.", "Done."), "st_rebooting": ("Принтер перезагружается…", "Printer is rebooting…"),
    "st_send_reboot": ("Отправляю перезагрузку…", "Sending reboot…"),
    # диалоги и журнал
    "yes": ("Да", "Yes"), "no": ("Нет", "No"), "ok": ("OK", "OK"), "cancel": ("Отмена", "Cancel"),
    "e_no3mf": ("добавь хотя бы один .3mf", "add at least one .3mf"),
    "e_nofile": ("нет файла %s", "file not found: %s"), "e_noip": ("укажи IP принтера", "enter the printer IP"),
    "e_unexp": ("Непредвиденная ошибка, см. «Журнал».\n\n%s", "Unexpected error, see «Log».\n\n%s"),
    "e_open": ("Не удалось открыть папку:\n%s\n%s", "Could not open folder:\n%s\n%s"),
    "e_bkdir": ("Не удалось создать папку копий:\n%s\n%s", "Could not create backup folder:\n%s\n%s"),
    "l_error": ("ОШИБКА: %s", "ERROR: %s"),
    "l_download": ("Скачиваю файлы с принтера (оригиналы не меняются; копия в папку копий сохраняется при заливке)", "Downloading printer files (originals are never changed; a backup copy is saved to the backup folder on upload)"),
    "l_uploaded": ("Залито. Копии на принтере: *.bak-%s", "Uploaded. Backups on the printer: *.bak-%s"),
    "l_lock": ("Блокировка: %s", "Lock: %s"), "lock_fail": ("НЕ ПОДТВЕРДИЛАСЬ", "NOT CONFIRMED"),
    "l_reboot_sent": ("Команда перезагрузки отправлена.", "Reboot command sent."),
    "q_nochange_lock": ("Изменений нет.\nПроверить/включить блокировку файла брендов?",
                        "No changes.\nCheck/enable the brands file lock?"),
    "q_upload": ("Залить на принтер %s?\n\nДобавить: %d\nОбновить: %d\nДублей почистить: %d\n"
                 "Удалить копий от печати: %d\n\nНа принтере будет копия *.bak-%s,\nоригиналы на компьютере: %s",
                 "Upload to printer %s?\n\nAdd: %d\nUpdate: %d\nDuplicates to clean: %d\n"
                 "Print copies to remove: %d\n\nThe printer keeps a copy *.bak-%s,\noriginals on this computer: %s"),
    "q_h_part": ("materials.h: добавить строк %d, производителей %d, переименовать %d.\nКопия: %s.bak-%s",
                 "materials.h: add %d rows, %d vendors, rename %d.\nBackup: %s.bak-%s"),
    "q_h_same": ("materials.h: без изменений.", "materials.h: no changes."),
    "q_nochange_h": ("На принтере изменений нет.\n\nОбновить только materials.h?\n%s",
                     "No changes on the printer.\n\nUpdate materials.h only?\n%s"),
    "e_h_changed": ("materials.h изменился после проверки (%s). Нажми «Проверить» ещё раз. Принтер не тронут.",
                    "materials.h changed after the check (%s). Press «Check» again. The printer was not touched."),
    "l_h_written": ("materials.h обновлён: %s (копия %s)", "materials.h updated: %s (backup %s)"),
    "r_h_written": ("materials.h обновлён (копия %s).", "materials.h updated (backup %s)."),
    "r_h_same": ("materials.h без изменений.", "materials.h unchanged."),
    "r_h_err": ("materials.h НЕ записан: %s", "materials.h NOT written: %s"),
    "r_uploaded": ("Файлы залиты на принтер.", "Files uploaded to the printer."),
    "r_lock_ok": ("Блокировка от облака работает (LOCK_OK).", "Cloud lock works (LOCK_OK)."),
    "r_lock_fail": ("ВНИМАНИЕ: блокировка не подтвердилась, бренды может затереть облако.",
                    "WARNING: lock not confirmed, the cloud may overwrite the brands."),
    "q_reboot_after": ("%s\n\nПерезагрузить принтер сейчас?\nНЕ во время печати!",
                       "%s\n\nReboot the printer now?\nNOT during a print!"),
    "r_brands_hint": ("\n\nБренды обычно видны сразу; если нет - перезагрузи принтер.",
                      "\n\nBrands usually appear at once; if not, reboot the printer."),
    "q_reboot": ("Перезагрузить принтер %s?\n\nНЕ перезагружай во время печати - печать прервётся.",
                 "Reboot printer %s?\n\nDo NOT reboot during a print - the print will be aborted."),
    "e_reboot": ("перезагрузка: ssh вернул код %d", "reboot: ssh returned code %d"),
    "q_close": ("Идёт работа с принтером. Всё равно закрыть?", "Printer operation in progress. Close anyway?"),
    # боковое меню и страницы (редизайн B)
    "app_short": ("3MF → принтер", "3MF → printer"),
    "nav_up": ("Заливка 3MF", "Upload 3MF"), "nav_fil": ("Филаменты", "Filaments"), "nav_mh": ("Arduino", "Arduino"),
    "nav_bk": ("Бэкапы", "Backups"), "nav_log": ("Журнал", "Log"), "nav_set": ("Настройки", "Settings"),
    "up_sub": ("Свои филаменты из проектов Creality Print → база и меню брендов принтера",
               "Your filaments from Creality Print projects → printer database and brand menu"),
    "c_proj": ("1. Проекты", "1. Projects"), "c_opts": ("2. Что сделать", "2. What to do"), "c_prev": ("3. Предпросмотр", "3. Preview"),
    "pj_file": ("Файл", "File"), "pj_dir": ("Папка", "Folder"), "pj_n": ("Филаментов", "Filaments"),
    "dz_text": ("Перетащи сюда проекты .3mf или нажми «Добавить…»", "Drop .3mf projects here or press «Add…»"),
    "dz_text_nodnd": ("Нажми «Добавить…», чтобы выбрать проекты .3mf", "Press «Add…» to choose .3mf projects"),
    "dz_sub": ("проект Creality Print с твоими филаментами", "a Creality Print project with your filaments"),
    "dz_hover": ("Отпусти, чтобы добавить проекты .3mf", "Release to add the .3mf projects"),
    "pj_more": ("⇩ можно перетащить ещё файлы .3mf прямо сюда или в любое место окна",
                "⇩ you can drop more .3mf files here or anywhere in the window"),
    "dnd_added": ("Добавлено проектов: %d.", "Projects added: %d."),
    "dnd_skipped": (" Пропущено: %d (не .3mf, нет файла или уже в списке).", " Skipped: %d (not .3mf, missing or already listed)."),
    "dnd_none": ("Нечего добавить: нужны файлы .3mf (уже добавленные пропускаются).",
                 "Nothing to add: .3mf files are needed (already listed ones are skipped)."),
    "l_dnd_off": ("Перетаскивание файлов недоступно (%s) - используй «Добавить…».", "Drag and drop is unavailable (%s) - use «Add…»."),
    "pv_empty": ("Сначала добавь проекты .3mf", "Add .3mf projects first"),
    "pv_ready": ("Нажми «Проверить» — здесь появится, что изменится на принтере.\nПри проверке файлы только скачиваются с принтера, ничего не меняется.",
                 "Press «Check» — the changes for the printer will appear here.\nChecking only downloads the printer files, nothing is changed."),
    "pv_sum": ("добавить %d · обновить %d · дублей %d · без изменений %d", "add %d · update %d · duplicates %d · unchanged %d"),
    "pv_stale_tag": ("устарел", "outdated"),
    "pv_stale": ("⚠  После проверки изменено: %s. Список ниже может быть неточным — нажми «Проверить» ещё раз.",
                 "⚠  Changed after the check: %s. The list below may be inaccurate — press «Check» again."),
    "ch_proj": ("проекты", "projects"), "ch_h": ("путь materials.h", "materials.h path"), "ch_printer": ("принтер", "printer"),
    "hint_add": ("ⓘ  Сначала добавь проекты .3mf", "ⓘ  Add .3mf projects first"),
    "hint_check": ("ⓘ  Сначала нажми «Проверить»", "ⓘ  Press «Check» first"),
    "hint_ok": ("перед заливкой сохранится копия", "a backup is saved before uploading"),
    "cs_ok": ("✓ Проверено в %s — можно заливать", "✓ Checked at %s — ready to upload"),
    "cs_stale": ("проверка %s устарела", "the check from %s is outdated"),
    "cs_nochange": ("✓ Проверено в %s — на принтере всё как в проектах", "✓ Checked at %s — the printer matches the projects"),
    "cs_reread": ("✓ Залито в %s, перечитано — без изменений", "✓ Uploaded at %s, re-read — no changes"),
    "hint_nochange": ("ⓘ  Заливать нечего", "ⓘ  Nothing to upload"),
    "st_reread": ("Залито. Перечитываю принтер…", "Uploaded. Re-reading the printer…"),
    "l_reread": ("После заливки перечитываю принтер (Филаменты, materials.h, предпросмотр)…", "Re-reading the printer after the upload (filaments, materials.h, preview)…"),
    "r_reread_same": ("Принтер перечитан: всё как в проектах, изменений нет.", "Printer re-read: matches the projects, no changes."),
    "r_reread_left": ("Принтер перечитан: ещё есть изменения (добавить %d, обновить %d) - см. предпросмотр.", "Printer re-read: changes remain (add %d, update %d) - see the preview."),
    "r_reread_fail": ("Перечитать принтер не удалось: %s", "Could not re-read the printer: %s"),
    "pc_reboot": ("◌ %s\nперезагружается…", "◌ %s\nrebooting…"),
    "ping_reboot": ("принтер перезагружается — связь проверится сама", "the printer is rebooting — the connection is checked automatically"),
    "l_back_online": ("Принтер %s снова на связи.", "Printer %s is back online."),
    "l_reboot_wait_end": ("Принтер %s не ответил за %d с после перезагрузки.", "Printer %s did not answer within %d s after the reboot."),
    "cs_done": ("✓ Залито в %s", "✓ Uploaded at %s"),
    "e_need_check": ("Сначала нажми «Проверить»: «Залить на принтер» работает только после свежей проверки.",
                     "Press «Check» first: «Upload to printer» works only after a fresh check."),
    "fil_title": ("Филаменты на принтере", "Filaments on the printer"),
    "mh_sub": ("Материалы, производители и цвета для станции меток (скетч Arduino)",
               "Materials, vendors and colours for the tag station (Arduino sketch)"),
    "mh_file": ("Файл", "File"),
    "mh_fw": ("Прошивка", "Firmware"),
    "fw_nano": ("Arduino Nano · 30 720 Б",
               "Arduino Nano · 30 720 B"),
    "mh_nopath": ("путь не указан — выбери materials.h скетча этой версии через «Выбрать…» (необязательно)",
                  "no path — choose this version's sketch materials.h with «Choose…» (optional)"),
    "mh_pick": ("Выбрать…", "Choose…"), "mh_reset": ("Сбросить", "Reset"),
    "mh_badge": ("✓ по умолчанию · встроенный скетч", "✓ default · bundled sketch"),
    "mh_badge_custom": ("свой путь", "custom path"),
    "mh_info": ("файл найден · %d производителей, %d материалов, %d цветов · изменён %s",
                "file found · %d vendors, %d materials, %d colours · modified %s"),
    "fl_line": ("Flash (%s): ~%s / %s Б (%s)", "Flash (%s): ~%s / %s B (%s)"),
    "fl_nano_over": ("⚠ Превышает лимит обычной Nano %s Б — сократите список.",
               "⚠ Exceeds the standard Nano limit of %s B — shorten the list."),
    "fl_nano_near": ("⚠ Близко к лимиту обычной Nano %s Б (запас ~%s Б) — лучше не добавлять лишнее.",
               "⚠ Close to the standard Nano limit of %s B (~%s B left) — better not to add more."),
    "fl_left": ("запас ~%s Б", "~%s B left"), "fl_over_by": ("перебор ~%s Б", "~%s B over"),
    "mh_info_none": ("файл не найден", "file not found"),
    "mh_info_bad": ("файл не читается как materials.h", "the file cannot be read as materials.h"),
    "mh_tab_upd": ("Обновления материалов", "Material updates"),
    "mh_tab_col": ("Цвета в прошивке (%d)", "Firmware colours (%d)"),
    "l_sync_synced": ("Соседний скетч обновлён так же: %s (копия %s)", "Sibling sketch updated the same way: %s (backup %s)"),
    "l_sync_same": ("Соседний скетч уже такой же: %s", "Sibling sketch is already identical: %s"),
    "l_sync_diverged": ("ВНИМАНИЕ: %s отличается от основного materials.h и НЕ перезаписан. Сверь файлы и перенеси правки вручную.",
                        "WARNING: %s differs from the main materials.h and was NOT overwritten. Compare the files and copy the changes by hand."),
    "l_sync_error": ("Соседний скетч %s не обновлён: %s", "Sibling sketch %s not updated: %s"),
    "w_sync_div": ("Основной materials.h сохранён. Но эти файлы в соседних скетчах отличались от него и НЕ изменены:\n\n%s\n\nСверь их и перенеси правки вручную.",
                   "The main materials.h was saved. But these files in sibling sketches differed from it and were NOT changed:\n\n%s\n\nCompare them and copy the changes by hand."),
    "ch_hfile": ("файл materials.h (цвета)", "materials.h file (colours)"),
    "col_add": ("+ Добавить цвет…", "+ Add colour…"), "col_del": ("Удалить выбранный", "Delete selected"),
    "col_undo": ("Отменить", "Revert"), "col_save": ("Сохранить в materials.h", "Save to materials.h"),
    "col_save_yes": ("Сохранить", "Save"),
    "col_cnt": ("%d → %d цветов · %s", "%d → %d colours · %s"),
    "col_dnd": ("⋮⋮ Перетаскивайте цвета мышью, чтобы задать порядок.", "⋮⋮ Drag colours with the mouse to set their order."),
    "col_moved": ("порядок изменён", "order changed"),
    "col_order_same": ("без изменений", "unchanged"), "col_order_new": ("новый (перетаскивание)", "new (drag-and-drop)"),
    "col_hint": ("Порядок как на экране станции: строка = страница полоски (по 7). Выбери цвет → ✕ или «Удалить выбранный»; "
                 "«↶ вернуть» — отменить удаление. Зелёный — новый. В файл попадёт только после «Сохранить в materials.h».",
                 "Same order as on the station screen: one row = one strip page (7 each). Select a colour → ✕ or «Delete selected»; "
                 "«↶ restore» undoes it. Green = new. Written only on «Save to materials.h»."),
    "col_nonames": ("В этом materials.h нет COLOR_NAMES — имена не сохраняются, на экране только цвет.",
                    "This materials.h has no COLOR_NAMES — names are not stored, only the colour is shown."),
    "col_nopath": ("Путь к materials.h не указан — выбери файл выше.", "No materials.h path — choose the file above."),
    "col_nofile": ("Файл не найден: %s", "File not found: %s"),
    "col_err": ("Цвета не прочитаны: %s", "Colours not read: %s"),
    "col_restore": ("↶ вернуть", "↶ restore"),
    "col_plus": ("+%d (%s)", "+%d (%s)"), "col_minus": ("−%d (%s)", "−%d (%s)"),
    "col_unsaved": ("Не сохранено: %s", "Not saved: %s"),
    "col_clean": ("Изменений нет", "No changes"),
    "st_col_added": ("Цвет %s добавлен в список — сохрани в materials.h, когда закончишь.",
                     "Colour %s added to the list — save to materials.h when done."),
    "st_col_moved": ("Цвет %s перемещён на место №%d — сохрани в materials.h, когда закончишь.",
                     "Colour %s moved to position %d — save to materials.h when done."),
    "st_col_reverted": ("Изменения цветов отменены, список перечитан из файла.", "Colour changes reverted, list re-read from the file."),
    "st_col_saved": ("Цвета сохранены: %d, копия %s", "Colours saved: %d, backup %s"),
    "l_col_saved": ("Цвета записаны в %s: +%d, −%d, всего %d. Копия: %s", "Colours written to %s: +%d, −%d, total %d. Backup: %s"),
    "l_col_dropped": ("Путь к materials.h изменён — несохранённые правки цветов для %s отброшены.",
                      "materials.h path changed — unsaved colour edits for %s dropped."),
    "e_col_changed": ("Файл %s изменился после чтения. Нажми «Отменить», чтобы перечитать его, и повтори правки.",
                      "%s changed after it was read. Press «Revert» to re-read it and redo the edits."),
    "q_col_save": ("Сохранить цвета в materials.h?\n\nЦветов: %d → %d\nДобавить: %s\nУдалить: %s\nПорядок: %s\n\nФайл: %s\n"
                   "Копия: %s.bak-%s (рядом с файлом)\n\nПерепишутся только COLORS[] и COLOR_NAMES[], остальное "
                   "(производители, материалы, переводы строк) не меняется. Потом залей скетч в станцию.",
                   "Save colours to materials.h?\n\nColours: %d → %d\nAdd: %s\nRemove: %s\nOrder: %s\n\nFile: %s\n"
                   "Backup: %s.bak-%s (next to the file)\n\nOnly COLORS[] and COLOR_NAMES[] are rewritten, everything else "
                   "(vendors, materials, line endings) stays. Then flash the sketch to the station."),
    "q_close_col": ("Есть несохранённые изменения цветов. Закрыть без сохранения?",
                    "There are unsaved colour changes. Close without saving?"),
    "cd_title": ("Добавить цвет", "Add colour"), "cd_presets": ("Готовые", "Presets"),
    "cd_system": ("Системная палитра…", "System palette…"), "cd_name": ("Имя", "Name"), "cd_add": ("Добавить", "Add"),
    "cd_namehint": ("английские буквы A–Z, цифры, пробел и - + . / ( ) _, до 12 символов (%d/12)\nможно оставить пустым — на экране будет «Custom» и #hex",
                    "English letters A–Z, digits, space and - + . / ( ) _, up to 12 characters (%d/12)\nmay be empty — the screen shows «Custom» and #hex"),
    "cd_nonames": ("имена не поддерживаются этим materials.h (нет COLOR_NAMES)", "names are not supported by this materials.h (no COLOR_NAMES)"),
    "cd_screen": ("На экране станции (ST7789, RGB565 → %s)", "On the station screen (ST7789, RGB565 → %s)"),
    "cd_colno": ("цвет %d/%d", "colour %d/%d"),
    "cd_first": ("✓ первый цвет в списке", "✓ first colour in the list"),
    "cd_dup": ("⚠ такой цвет уже есть: %s — добавлять не нужно", "⚠ this colour already exists: %s — no need to add it"),
    "cd_close": ("⚠ очень похож на %s — на экране их трудно отличить", "⚠ very close to %s — hard to tell apart on screen"),
    "cd_new": ("✓ такого цвета ещё нет (ближайший — %s)", "✓ not in the list yet (nearest — %s)"),
    "cd_pos": ("встанет в конец списка (№ %d); в файл попадёт при «Сохранить в materials.h»",
               "goes to the end of the list (No. %d); written on «Save to materials.h»"),
    "o_hupd2": ("Обновлять вместе с заливкой на принтер (копия .bak-ДАТА рядом с файлом)",
                "Update together with the printer upload (.bak-DATE copy next to the file)"),
    "mh_st_nocheck": ("Ещё не проверено", "Not checked yet"),
    "mh_st_nocheck2": ("Нажми «Проверить» на экране «Заливка 3MF» — здесь появятся строки для скетча.",
                       "Press «Check» on the «Upload 3MF» page — the sketch lines will appear here."),
    "mh_st_behind": ("⚠  Отстаёт от принтера: добавить строк %d, производителей %d, переименовать %d",
                     "⚠  Behind the printer: add %d rows, %d vendors, rename %d"),
    "mh_st_same": ("✓ Совпадает с принтером", "✓ Matches the printer"),
    "mh_st_nofile": ("Файл не выбран", "No file selected"),
    "mh_st_nofile2": ("Ниже строки, которых не хватает в materials.h по сравнению с принтером (сверено с копией скетча из программы).",
                      "Below are the lines materials.h lacks compared with the printer (checked against the program's copy of the sketch)."),
    "mh_st_file": ("Файл: %s", "File: %s"),
    "mh_st_stale": (" Проверка устарела — нажми «Проверить» ещё раз.", " The check is outdated — press «Check» again."),
    "mh_st_written": ("✓ materials.h обновлён (копия %s)", "✓ materials.h updated (backup %s)"),
    "mh_lines": ("Строки для скетча", "Sketch lines"),
    "mh_update": ("Обновить файл", "Update file"),
    "mh_hint_path": ("запишет изменения в materials.h, рядом сохранится копия materials.h.bak-ДАТА",
                     "writes the changes into materials.h, a materials.h.bak-DATE copy is kept next to it"),
    "mh_hint_nopath": ("ⓘ  Путь не указан — нажми «Копировать» и вставь строки в свой materials.h вручную",
                       "ⓘ  No path — press «Copy» and paste the lines into your materials.h manually"),
    "mh_hint_same": ("в файле менять нечего", "nothing to change in the file"),
    "mh_hint_check": ("ⓘ  Сначала нажми «Проверить» на экране «Заливка 3MF»", "ⓘ  Press «Check» on the «Upload 3MF» page first"),
    "q_h_only": ("Обновить materials.h? Принтер не меняется.\n\n%s", "Update materials.h? The printer is not changed.\n\n%s"),
    "bk_sub": ("Копия файлов принтера сохраняется перед каждой заливкой (проверка копий не создаёт)",
               "A copy of the printer files is saved before every upload (checking makes no copies)"),
    "bk_copies": ("Копии", "Backups"), "bk_info": ("%d шт. · %s · последняя %s", "%d · %s · newest %s"),
    "bk_info0": ("копий пока нет", "no backups yet"),
    "bk_when": ("Когда", "When"), "bk_name": ("Папка", "Folder"), "bk_what": ("Что внутри", "Contents"), "bk_size": ("Размер", "Size"),
    "log_sub": ("Всё, что программа делала с принтером и файлами", "Everything the program did with the printer and files"),
    "clear": ("Очистить", "Clear"), "log_copied": ("Журнал скопирован.", "Log copied."),
    "set_sub": ("Подключение к принтеру и вид программы", "Printer connection and appearance"),
    "s_ip": ("IP-адрес", "IP address"), "s_user": ("Пользователь", "User"), "s_pw": ("Пароль (если нет SSH-ключа)", "Password (if no SSH key)"),
    "s_pw_hint": ("пароль не сохраняется; пустое поле — вход только по SSH-ключу", "the password is not saved; empty field — SSH key only"),
    "ping": ("Проверить связь", "Test connection"), "reboot_btn2": ("Перезагрузить принтер…", "Reboot printer…"),
    "s_view": ("Вид", "Appearance"), "s_theme": ("Тема", "Theme"), "s_lang": ("Язык", "Language"),
    "s_note": ("Опции заливки — на экране «Заливка 3MF», путь materials.h — в «materials.h», папка копий — в «Бэкапы».",
               "Upload options are on the «Upload 3MF» page, the materials.h path on «materials.h», the backup folder on «Backups»."),
    "st_pinging": ("Проверяю связь с принтером…", "Testing the printer connection…"),
    "ping_ok": ("● связь есть (%s), база материалов найдена", "● connected (%s), material database found"),
    "ping_ok_nodb": ("● связь есть (%s), но база материалов не найдена", "● connected (%s), but the material database was not found"),
    "ping_fail": ("✖ нет связи: %s", "✖ no connection: %s"),
    "ping_none": ("связь ещё не проверялась", "connection not tested yet"),
    "ping_wait": ("Подключение… (%s)", "Connecting… (%s)"),
    "ping_needpw": ("нужен пароль: вход по SSH-ключу (и заводским паролем) не прошёл. Введи пароль — связь проверится сама.",
                    "password needed: login with the SSH key (and the factory password) failed. Enter the password and the connection is checked automatically."),
    "ping_badpw": ("неверный пароль или вход запрещён", "wrong password or login refused"),
    "pc_wait": ("◌ %s\nподключение…", "◌ %s\nconnecting…"), "pc_needpw": ("● %s\nнужен пароль", "● %s\npassword needed"),
    "pc_pwbtn": ("Ввести пароль…", "Enter password…"),
    "l_ping_auto": ("Автопроверка связи с %s (%s)…", "Auto connection check to %s (%s)…"),
    "l_ping_needpw": ("Связь с %s: нужен пароль (вход по ключу не прошёл).", "Connection to %s: password needed (key login failed)."),
    "l_mux_exit": ("Общее SSH-соединение с %s закрыто.", "Shared SSH connection to %s closed."),
    "auth_key": ("SSH-ключ", "SSH key"), "auth_pw": ("пароль", "password"),
    "pc_title": ("Принтер", "Printer"), "pc_ok": ("● %s\nна связи", "● %s\nonline"), "pc_fail": ("● %s\nнет связи", "● %s\noffline"),
    "pc_unk": ("○ %s", "○ %s"), "pc_key": ("%s · SSH-ключ", "%s · SSH key"), "pc_pw": ("%s · пароль", "%s · password"),
    "pc_lock_on": ("защита от облака: включена", "cloud lock: on"), "pc_lock_off": ("защита от облака: выключена", "cloud lock: off"),
    "reboot_short": ("Перезагрузить…", "Reboot…"),
    # проверка названий для materials.h (экран станции ST7789 знает только ASCII, «|» - разделитель имён)
    "e_ascii": ("Только английские буквы (A–Z), цифры, пробел и знаки - + . / ( ) _",
                "Only English letters (A–Z), digits, space and - + . / ( ) _"),
    "e_ascii_ch": ("Символ «%s» недопустим. Только английские буквы (A–Z), цифры, пробел и знаки - + . / ( ) _",
                   "Character «%s» is not allowed. Only English letters (A–Z), digits, space and - + . / ( ) _"),
    "e_name_long": ("Имя длиннее %d символов.", "The name is longer than %d characters."),
    "u_kb": ("КБ", "KB"), "u_mb": ("МБ", "MB"), "code_n": ("код %d", "code %d"),
}

# сообщения из 3mf_to_printer.py (строки по-русски) -> язык окна, по шаблонам: (шаблон, {язык: замена}).
# Те же 8 языков, что в TRX + en; ru не переводится. Порядок важен: сначала точные шаблоны, потом общие слова.
CORE_TR = [
    (r"^⚠ Превышает лимит обычной Nano (\d+(?: \d+)*) Б \(~(\d+(?: \d+)*) Б\) — сократите список\.$", dict(
        en=r"⚠ Exceeds the standard Nano limit of \1 B (~\2 B) — shorten the list.",
        be=r"⚠ Перавышае ліміт звычайнай Nano \1 Б (~\2 Б) — скараці спіс.",
        de=r"⚠ Überschreitet das Limit der normalen Nano von \1 B (~\2 B) — Liste kürzen.",
        es=r"⚠ Supera el límite de la Nano estándar de \1 B (~\2 B) — acorta la lista.",
        fr=r"⚠ Dépasse la limite de la Nano standard de \1 o (~\2 o) — raccourcis la liste.",
        pt=r"⚠ Excede o limite da Nano normal de \1 B (~\2 B) — encurta a lista.",
        zh=r"⚠ 超出普通 Nano 限制 \1 B（~\2 B）— 请缩短列表。",
        ar=r"⚠ يتجاوز حد Nano العادية \1 بايت (~\2 بايت) — قلّص القائمة.")),
    (r"^⚠ Расчёт ~(\d+(?: \d+)*) Б близко к лимиту обычной Nano (\d+(?: \d+)*) Б \(запас ~(\d+(?: \d+)*) Б\) — лучше не добавлять лишнее\.$", dict(
        en=r"⚠ Estimate ~\1 B is close to the standard Nano limit of \2 B (~\3 B left) — better not to add more.",
        be=r"⚠ Разлік ~\1 Б блізка да ліміту звычайнай Nano \2 Б (запас ~\3 Б) — лепш не дадаваць лішняе.",
        de=r"⚠ Schätzung ~\1 B liegt nahe am Limit der normalen Nano von \2 B (~\3 B frei) — besser nichts mehr hinzufügen.",
        es=r"⚠ El cálculo ~\1 B está cerca del límite de la Nano estándar de \2 B (quedan ~\3 B) — mejor no añadir más.",
        fr=r"⚠ L'estimation ~\1 o est proche de la limite de la Nano standard de \2 o (reste ~\3 o) — mieux vaut ne rien ajouter.",
        pt=r"⚠ A estimativa ~\1 B está perto do limite da Nano normal de \2 B (restam ~\3 B) — melhor não adicionar mais.",
        zh=r"⚠ 估算 ~\1 B 接近普通 Nano 限制 \2 B（剩余 ~\3 B）— 最好不要再添加。",
        ar=r"⚠ التقدير ~\1 بايت قريب من حد Nano العادية \2 بايت (المتبقي ~\3 بايت) — الأفضل عدم إضافة المزيد.")),
    (r"^проект (.*): сопло (\S+) \(источник: (.*)\)$", dict(
        en=r"project \1: nozzle \2 (source: \3)", be=r"праект \1: сопла \2 (крыніца: \3)",
        de=r"Projekt \1: Düse \2 (Quelle: \3)", es=r"proyecto \1: boquilla \2 (fuente: \3)",
        fr=r"projet \1 : buse \2 (source : \3)", pt=r"projeto \1: bico \2 (fonte: \3)",
        zh=r"项目 \1：喷嘴 \2（来源：\3）", ar=r"المشروع \1: الفوهة \2 (المصدر: \3)")),
    (r"^(.*): в имени сопло (\S+), а проект под (\S+) - беру (\S+)$", dict(
        en=r"\1: name says nozzle \2 but the project is for \3 - using \4",
        be=r"\1: у назве сопла \2, а праект пад \3 - бяру \4",
        de=r"\1: Name nennt Düse \2, das Projekt ist aber für \3 - verwende \4",
        es=r"\1: el nombre indica boquilla \2 pero el proyecto es para \3 - uso \4",
        fr=r"\1 : le nom indique la buse \2 mais le projet est pour \3 - j'utilise \4",
        pt=r"\1: o nome indica bico \2 mas o projeto é para \3 - uso \4",
        zh=r"\1：名称中为喷嘴 \2，但项目为 \3 - 使用 \4",
        ar=r"\1: الاسم يذكر الفوهة \2 لكن المشروع لـ \3 - سأستخدم \4")),
    (r"в nozzle_diameter несколько разных сопел (.*), беру первое \((.*)\)$", dict(
        en=r"nozzle_diameter has several different nozzles \1, using the first (\2)",
        be=r"у nozzle_diameter некалькі розных соплаў \1, бяру першае (\2)",
        de=r"nozzle_diameter enthält mehrere Düsen \1, verwende die erste (\2)",
        es=r"nozzle_diameter tiene varias boquillas distintas \1, uso la primera (\2)",
        fr=r"nozzle_diameter contient plusieurs buses \1, j'utilise la première (\2)",
        pt=r"nozzle_diameter tem vários bicos diferentes \1, uso o primeiro (\2)",
        zh=r"nozzle_diameter 中有多个不同喷嘴 \1，使用第一个（\2）",
        ar=r"في nozzle_diameter عدة فوهات مختلفة \1، سأستخدم الأولى (\2)")),
    (r"источники сопла расходятся: (.*); беру (\S+) \((.*)\)$", dict(
        en=r"nozzle sources disagree: \1; using \2 (\3)", be=r"крыніцы сопла разыходзяцца: \1; бяру \2 (\3)",
        de=r"Düsenquellen widersprechen sich: \1; verwende \2 (\3)", es=r"las fuentes de boquilla no coinciden: \1; uso \2 (\3)",
        fr=r"les sources de buse divergent : \1 ; j'utilise \2 (\3)", pt=r"as fontes do bico divergem: \1; uso \2 (\3)",
        zh=r"喷嘴来源不一致：\1；使用 \2（\3）", ar=r"مصادر الفوهة متعارضة: \1؛ سأستخدم \2 (\3)")),
    (r"сопло в 3mf не указано, принято (\S+)$", dict(
        en=r"nozzle not specified in the 3MF, assumed \1", be=r"сопла ў 3mf не пазначана, прынята \1",
        de=r"Düse im 3MF nicht angegeben, angenommen \1", es=r"boquilla no indicada en el 3MF, se asume \1",
        fr=r"buse non indiquée dans le 3MF, supposée \1", pt=r"bico não indicado no 3MF, assumido \1",
        zh=r"3MF 中未指定喷嘴，假定为 \1", ar=r"الفوهة غير محددة في 3MF، افتُرضت \1")),
    (r"^(.*): запись ID (\S+) общая для сопел (.*) - параметры заменены для всех$", dict(
        en=r"\1: entry ID \2 is shared by nozzles \3 - parameters replaced for all",
        be=r"\1: запіс ID \2 агульны для соплаў \3 - параметры заменены для ўсіх",
        de=r"\1: Eintrag ID \2 gilt für Düsen \3 - Parameter für alle ersetzt",
        es=r"\1: la entrada ID \2 es común a las boquillas \3 - parámetros reemplazados para todas",
        fr=r"\1 : l'entrée ID \2 est commune aux buses \3 - paramètres remplacés pour toutes",
        pt=r"\1: a entrada ID \2 é comum aos bicos \3 - parâmetros substituídos para todos",
        zh=r"\1：条目 ID \2 由喷嘴 \3 共用 - 已替换所有参数",
        ar=r"\1: السجل ID \2 مشترك بين الفوهات \3 - استُبدلت المعاملات للجميع")),
    (r"^повтор в 3mf \((.*)\), объединён с '(.*)'$", dict(
        en=r"duplicate in 3MF (\1), merged with '\2'", be=r"паўтор у 3mf (\1), аб'яднаны з '\2'",
        de=r"Duplikat im 3MF (\1), zusammengeführt mit '\2'", es=r"duplicado en el 3MF (\1), fusionado con '\2'",
        fr=r"doublon dans le 3MF (\1), fusionné avec '\2'", pt=r"duplicado no 3MF (\1), mesclado com '\2'",
        zh=r"3MF 中重复（\1），已与 '\2' 合并", ar=r"تكرار في 3MF (\1)، دُمج مع '\2'")),
    (r"^системный бренд, не трогаю \((.*)\)$", dict(
        en=r"system brand, left untouched (\1)", be=r"сістэмны брэнд, не чапаю (\1)",
        de=r"Systemmarke, unverändert (\1)", es=r"marca del sistema, sin tocar (\1)",
        fr=r"marque système, non modifiée (\1)", pt=r"marca do sistema, sem alterar (\1)",
        zh=r"系统品牌，不修改（\1）", ar=r"علامة نظام، لم تُمس (\1)")),
    (r"^уже есть, параметры совпадают$", dict(
        en="already exists, parameters identical", be="ужо ёсць, параметры супадаюць",
        de="bereits vorhanden, Parameter identisch", es="ya existe, parámetros idénticos",
        fr="existe déjà, paramètres identiques", pt="já existe, parâmetros idênticos",
        zh="已存在，参数相同", ar="موجود مسبقًا، المعاملات متطابقة")),
    (r"^уже есть \(не трогать существующие\)$", dict(
        en="already exists (keep existing)", be="ужо ёсць (не чапаць існуючыя)",
        de="bereits vorhanden (vorhandene behalten)", es="ya existe (conservar existentes)",
        fr="existe déjà (conserver l'existant)", pt="já existe (manter existentes)",
        zh="已存在（保留现有）", ar="موجود مسبقًا (الإبقاء على الموجود)")),
    (r"^в меню брендов добавлено: (.*)$", dict(
        en=r"added to the brand menu: \1", be=r"у меню брэндаў дададзена: \1",
        de=r"zum Markenmenü hinzugefügt: \1", es=r"añadido al menú de marcas: \1",
        fr=r"ajouté au menu des marques : \1", pt=r"adicionado ao menu de marcas: \1",
        zh=r"已添加到品牌菜单：\1", ar=r"أُضيف إلى قائمة العلامات: \1")),
    (r"^(.*): название для экрана обрезано до (\d+) символов$", dict(
        en=r"\1: screen name truncated to \2 characters", be=r"\1: назва для экрана абрэзана да \2 сімвалаў",
        de=r"\1: Anzeigename auf \2 Zeichen gekürzt", es=r"\1: nombre de pantalla recortado a \2 caracteres",
        fr=r"\1 : nom d'écran tronqué à \2 caractères", pt=r"\1: nome de ecrã cortado para \2 caracteres",
        zh=r"\1：屏幕名称已截断为 \2 个字符", ar=r"\1: اختُصر اسم الشاشة إلى \2 حرفًا")),
    (r"^(.*): нет Generic (.*) в базе, взят шаблон Generic PLA$", dict(
        en=r"\1: no Generic \2 in the database, Generic PLA used as template",
        be=r"\1: няма Generic \2 у базе, узяты шаблон Generic PLA",
        de=r"\1: kein Generic \2 in der Datenbank, Vorlage Generic PLA verwendet",
        es=r"\1: no hay Generic \2 en la base, se usa la plantilla Generic PLA",
        fr=r"\1 : pas de Generic \2 dans la base, modèle Generic PLA utilisé",
        pt=r"\1: não há Generic \2 na base, usado o modelo Generic PLA",
        zh=r"\1：数据库中没有 Generic \2，使用 Generic PLA 模板",
        ar=r"\1: لا يوجد Generic \2 في القاعدة، استُخدم قالب Generic PLA")),
    (r"^меню: бренд '(.*)' слит с '(.*)'$", dict(
        en=r"menu: brand '\1' merged into '\2'", be=r"меню: брэнд '\1' злучаны з '\2'",
        de=r"Menü: Marke '\1' mit '\2' zusammengeführt", es=r"menú: marca '\1' fusionada con '\2'",
        fr=r"menu : marque '\1' fusionnée avec '\2'", pt=r"menu: marca '\1' mesclada com '\2'",
        zh=r"菜单：品牌 '\1' 已并入 '\2'", ar=r"القائمة: دُمجت العلامة '\1' في '\2'")),
    (r"^меню: (.*) - тип '(.*)' слит с '(.*)'$", dict(
        en=r"menu: \1 - type '\2' merged into '\3'", be=r"меню: \1 - тып '\2' злучаны з '\3'",
        de=r"Menü: \1 - Typ '\2' mit '\3' zusammengeführt", es=r"menú: \1 - tipo '\2' fusionado con '\3'",
        fr=r"menu : \1 - type '\2' fusionné avec '\3'", pt=r"menu: \1 - tipo '\2' mesclado com '\3'",
        zh=r"菜单：\1 - 类型 '\2' 已并入 '\3'", ar=r"القائمة: \1 - دُمج النوع '\2' في '\3'")),
    (r"^меню: (.*) / (.*) - повтор имени '(.*)' убран$", dict(
        en=r"menu: \1 / \2 - repeated name '\3' removed", be=r"меню: \1 / \2 - паўтор імя '\3' прыбраны",
        de=r"Menü: \1 / \2 - doppelter Name '\3' entfernt", es=r"menú: \1 / \2 - nombre repetido '\3' eliminado",
        fr=r"menu : \1 / \2 - nom répété '\3' supprimé", pt=r"menu: \1 / \2 - nome repetido '\3' removido",
        zh=r"菜单：\1 / \2 - 已删除重复名称 '\3'", ar=r"القائمة: \1 / \2 - أُزيل الاسم المكرر '\3'")),
    (r"^база: одно имя у своих ID (.*) - оставлен (\S+) \(он в materials.h\), ID (\S+) убран \(метки с ID \S+ перестанут узнаваться!\)$", dict(
        en=r"database: same name on own IDs \1 - kept \2 (it is in materials.h), ID \3 removed (tags with ID \3 will no longer be recognised!)",
        be=r"база: адно імя ў сваіх ID \1 - пакінуты \2 (ён у materials.h), ID \3 прыбраны (меткі з ID \3 перастануць распазнавацца!)",
        de=r"Datenbank: gleicher Name bei eigenen IDs \1 - \2 behalten (steht in materials.h), ID \3 entfernt (Tags mit ID \3 werden nicht mehr erkannt!)",
        es=r"base: mismo nombre en IDs propios \1 - se mantiene \2 (está en materials.h), ID \3 eliminado (¡las etiquetas con ID \3 ya no se reconocerán!)",
        fr=r"base : même nom sur les ID perso \1 - \2 conservé (il est dans materials.h), ID \3 supprimé (les étiquettes avec l'ID \3 ne seront plus reconnues !)",
        pt=r"base: mesmo nome nos IDs próprios \1 - mantido \2 (está no materials.h), ID \3 removido (etiquetas com ID \3 deixarão de ser reconhecidas!)",
        zh=r"数据库：自有 ID \1 名称相同 - 保留 \2（在 materials.h 中），已删除 ID \3（ID 为 \3 的标签将无法识别！）",
        ar=r"القاعدة: الاسم نفسه على المعرفات الخاصة \1 - أُبقي \2 (موجود في materials.h)، أُزيل ID \3 (لن تُتعرَّف الوسوم ذات ID \3 بعد الآن!)")),
    (r"^база: одно имя у своих ID (.*) - оставлен (\S+), ID (\S+) убран \(метки с ID \S+ перестанут узнаваться!\)$", dict(
        en=r"database: same name on own IDs \1 - kept \2, ID \3 removed (tags with ID \3 will no longer be recognised!)",
        be=r"база: адно імя ў сваіх ID \1 - пакінуты \2, ID \3 прыбраны (меткі з ID \3 перастануць распазнавацца!)",
        de=r"Datenbank: gleicher Name bei eigenen IDs \1 - \2 behalten, ID \3 entfernt (Tags mit ID \3 werden nicht mehr erkannt!)",
        es=r"base: mismo nombre en IDs propios \1 - se mantiene \2, ID \3 eliminado (¡las etiquetas con ID \3 ya no se reconocerán!)",
        fr=r"base : même nom sur les ID perso \1 - \2 conservé, ID \3 supprimé (les étiquettes avec l'ID \3 ne seront plus reconnues !)",
        pt=r"base: mesmo nome nos IDs próprios \1 - mantido \2, ID \3 removido (etiquetas com ID \3 deixarão de ser reconhecidas!)",
        zh=r"数据库：自有 ID \1 名称相同 - 保留 \2，已删除 ID \3（ID 为 \3 的标签将无法识别！）",
        ar=r"القاعدة: الاسم نفسه على المعرفات الخاصة \1 - أُبقي \2، أُزيل ID \3 (لن تُتعرَّف الوسوم ذات ID \3 بعد الآن!)")),
    (r"^база: повтор записи ID (\S+) \((.*)\) убран, ID остаётся$", dict(
        en=r"database: repeated record ID \1 (\2) removed, ID kept", be=r"база: паўтор запісу ID \1 (\2) прыбраны, ID застаецца",
        de=r"Datenbank: doppelter Eintrag ID \1 (\2) entfernt, ID bleibt", es=r"base: registro repetido ID \1 (\2) eliminado, el ID se mantiene",
        fr=r"base : entrée répétée ID \1 (\2) supprimée, l'ID est conservé", pt=r"base: registo repetido ID \1 (\2) removido, o ID mantém-se",
        zh=r"数据库：已删除重复记录 ID \1（\2），ID 保留", ar=r"القاعدة: أُزيل السجل المكرر ID \1 (\2)، ويبقى ID")),
    (r"^materials.h: ID (\S+) занят строкой (.*) / (.*), а на принтере он свободен и выдан для '(.*)' - строку не меняю, проверь вручную$", dict(
        en=r"materials.h: ID \1 is used by row \2 / \3, but it is free on the printer and was given to '\4' - row not changed, check manually",
        be=r"materials.h: ID \1 заняты радком \2 / \3, а на прынтары ён вольны і выдадзены для '\4' - радок не мяняю, правер уручную",
        de=r"materials.h: ID \1 ist durch Zeile \2 / \3 belegt, auf dem Drucker aber frei und an '\4' vergeben - Zeile unverändert, bitte manuell prüfen",
        es=r"materials.h: el ID \1 lo ocupa la fila \2 / \3, pero en la impresora está libre y se asignó a '\4' - fila sin cambios, revisa a mano",
        fr=r"materials.h : l'ID \1 est pris par la ligne \2 / \3, mais il est libre sur l'imprimante et attribué à '\4' - ligne inchangée, vérifie à la main",
        pt=r"materials.h: o ID \1 está ocupado pela linha \2 / \3, mas na impressora está livre e foi dado a '\4' - linha inalterada, verifica manualmente",
        zh=r"materials.h：ID \1 已被行 \2 / \3 占用，但在打印机上空闲并分配给了 '\4' - 未修改该行，请手动检查",
        ar=r"materials.h: المعرف \1 مشغول بالسطر \2 / \3، لكنه حر على الطابعة وأُعطي لـ '\4' - لم يُغيَّر السطر، تحقق يدويًا")),
    (r"^нет файла (.*)$", dict(
        en=r"file not found: \1", be=r"няма файла \1", de=r"Datei nicht gefunden: \1", es=r"no se encuentra el archivo: \1",
        fr=r"fichier introuvable : \1", pt=r"ficheiro não encontrado: \1", zh=r"找不到文件：\1", ar=r"الملف غير موجود: \1")),
    (r"^не найдена программа (.*) \(нужен OpenSSH: ssh и scp\)$", dict(
        en=r"program \1 not found (OpenSSH ssh and scp are needed)", be=r"не знойдзена праграма \1 (патрэбны OpenSSH: ssh і scp)",
        de=r"Programm \1 nicht gefunden (OpenSSH ssh und scp werden benötigt)", es=r"no se encuentra el programa \1 (se necesita OpenSSH: ssh y scp)",
        fr=r"programme \1 introuvable (OpenSSH ssh et scp nécessaires)", pt=r"programa \1 não encontrado (é preciso OpenSSH: ssh e scp)",
        zh=r"找不到程序 \1（需要 OpenSSH：ssh 和 scp）", ar=r"البرنامج \1 غير موجود (يلزم OpenSSH: ssh و scp)")),
    (r"^установка не подтвердилась, проверь принтер вручную$", dict(
        en="install not confirmed, check the printer manually", be="усталёўка не пацвердзілася, правер прынтар уручную",
        de="Installation nicht bestätigt, Drucker bitte manuell prüfen", es="instalación no confirmada, revisa la impresora a mano",
        fr="installation non confirmée, vérifie l'imprimante à la main", pt="instalação não confirmada, verifica a impressora manualmente",
        zh="安装未确认，请手动检查打印机", ar="لم يتأكد التثبيت، تحقق من الطابعة يدويًا")),
    (r"^не читается JSON (.*)$", dict(
        en=r"cannot read JSON \1", be=r"не чытаецца JSON \1", de=r"JSON nicht lesbar: \1", es=r"no se puede leer el JSON \1",
        fr=r"JSON illisible : \1", pt=r"não é possível ler o JSON \1", zh=r"无法读取 JSON \1", ar=r"تعذرت قراءة JSON \1")),
    (r"^не удалось прочитать (.*) \(нужен проект Creality Print \.3mf\): (.*)$", dict(
        en=r"cannot read \1 (a Creality Print .3mf project is needed): \2", be=r"не ўдалося прачытаць \1 (патрэбны праект Creality Print .3mf): \2",
        de=r"\1 nicht lesbar (ein Creality-Print-Projekt .3mf wird benötigt): \2", es=r"no se pudo leer \1 (se necesita un proyecto Creality Print .3mf): \2",
        fr=r"impossible de lire \1 (un projet Creality Print .3mf est nécessaire) : \2", pt=r"não foi possível ler \1 (é preciso um projeto Creality Print .3mf): \2",
        zh=r"无法读取 \1（需要 Creality Print .3mf 项目）：\2", ar=r"تعذرت قراءة \1 (يلزم مشروع Creality Print بصيغة .3mf): \2")),
    (r"^в (.*) нет filament_settings_id$", dict(
        en=r"\1 has no filament_settings_id", be=r"у \1 няма filament_settings_id", de=r"\1 enthält kein filament_settings_id",
        es=r"\1 no tiene filament_settings_id", fr=r"\1 n'a pas de filament_settings_id", pt=r"\1 não tem filament_settings_id",
        zh=r"\1 中没有 filament_settings_id", ar=r"لا يوجد filament_settings_id في \1")),
    (r"^файл базы не похож на material_database.json \(нет result.list\)$", dict(
        en="the database file does not look like material_database.json (no result.list)",
        be="файл базы не падобны на material_database.json (няма result.list)",
        de="Die Datenbankdatei sieht nicht wie material_database.json aus (kein result.list)",
        es="el archivo de base no parece material_database.json (no hay result.list)",
        fr="le fichier de base ne ressemble pas à material_database.json (pas de result.list)",
        pt="o ficheiro da base não parece material_database.json (sem result.list)",
        zh="数据库文件不像 material_database.json（没有 result.list）",
        ar="ملف القاعدة لا يشبه material_database.json (لا يوجد result.list)")),
    (r"^material_option.brands.json: ожидался объект бренд -> тип -> имена$", dict(
        en="material_option.brands.json: expected an object brand -> type -> names",
        be="material_option.brands.json: чакаўся аб'ект брэнд -> тып -> імёны",
        de="material_option.brands.json: erwartet wurde ein Objekt Marke -> Typ -> Namen",
        es="material_option.brands.json: se esperaba un objeto marca -> tipo -> nombres",
        fr="material_option.brands.json : objet marque -> type -> noms attendu",
        pt="material_option.brands.json: esperava-se um objeto marca -> tipo -> nomes",
        zh="material_option.brands.json：应为 品牌 -> 类型 -> 名称 对象",
        ar="material_option.brands.json: كان متوقعًا كائن علامة -> نوع -> أسماء")),
    (r"^в базе нет Generic-шаблонов$", dict(
        en="no Generic templates in the database", be="у базе няма Generic-шаблонаў", de="keine Generic-Vorlagen in der Datenbank",
        es="no hay plantillas Generic en la base", fr="aucun modèle Generic dans la base", pt="não há modelos Generic na base",
        zh="数据库中没有 Generic 模板", ar="لا توجد قوالب Generic في القاعدة")),
    (r"^в materials.h не найден массив (MATS|COLORS\[\])$", dict(
        en=r"array \1 not found in materials.h", be=r"у materials.h не знойдзены масіў \1", de=r"Array \1 in materials.h nicht gefunden",
        es=r"no se encuentra el array \1 en materials.h", fr=r"tableau \1 introuvable dans materials.h", pt=r"array \1 não encontrado no materials.h",
        zh=r"materials.h 中未找到数组 \1", ar=r"لم يُعثر على المصفوفة \1 في materials.h")),
    (r"^COLORS\[\]: непонятное значение (.*)$", dict(
        en=r"COLORS[]: unclear value \1", be=r"COLORS[]: незразумелае значэнне \1", de=r"COLORS[]: unverständlicher Wert \1",
        es=r"COLORS[]: valor no válido \1", fr=r"COLORS[] : valeur incompréhensible \1", pt=r"COLORS[]: valor inválido \1",
        zh=r"COLORS[]：无法识别的值 \1", ar=r"COLORS[]: قيمة غير مفهومة \1")),
    (r"^нужен хотя бы один цвет$", dict(
        en="at least one colour is needed", be="патрэбны хоць адзін колер", de="mindestens eine Farbe wird benötigt",
        es="se necesita al menos un color", fr="au moins une couleur est nécessaire", pt="é preciso pelo menos uma cor",
        zh="至少需要一种颜色", ar="يلزم لون واحد على الأقل")),
    (r"^цветов больше (\d+) - скетч их не поддерживает$", dict(
        en=r"more than \1 colours - the sketch does not support that", be=r"колераў больш за \1 - скетч іх не падтрымлівае",
        de=r"mehr als \1 Farben - der Sketch unterstützt das nicht", es=r"más de \1 colores - el sketch no lo admite",
        fr=r"plus de \1 couleurs - le sketch ne le gère pas", pt=r"mais de \1 cores - o sketch não suporta",
        zh=r"颜色超过 \1 种 - 程序不支持", ar=r"أكثر من \1 لونًا - البرنامج لا يدعم ذلك")),
    (r"^(.*): для materials.h записано латиницей: (.*)$", dict(
        en=r"\1: written to materials.h in Latin letters: \2", be=r"\1: для materials.h запісана лацінкай: \2",
        de=r"\1: für materials.h in lateinischen Buchstaben geschrieben: \2", es=r"\1: escrito en materials.h con letras latinas: \2",
        fr=r"\1 : écrit dans materials.h en lettres latines : \2", pt=r"\1: escrito no materials.h em letras latinas: \2",
        zh=r"\1：已用拉丁字母写入 materials.h：\2", ar=r"\1: كُتب في materials.h بأحرف لاتينية: \2")),
    (r"имя цвета длиннее (\d+) символов", dict(
        en=r"colour name is longer than \1 characters", be=r"імя колеру даўжэй за \1 сімвалаў",
        de=r"Farbname ist länger als \1 Zeichen", es=r"el nombre del color supera \1 caracteres",
        fr=r"le nom de couleur dépasse \1 caractères", pt=r"o nome da cor tem mais de \1 caracteres",
        zh=r"颜色名称超过 \1 个字符", ar=r"اسم اللون أطول من \1 حرفًا")),
    (r"в имени цвета допустимы только латиница, цифры, пробел и знаки \(кроме .*\)$", dict(
        en="only Latin letters, digits, space and symbols are allowed in a colour name (no | \" \\)",
        be="у імені колеру дапушчальныя толькі лацінка, лічбы, прабел і знакі (акрамя | \" \\)",
        de="im Farbnamen sind nur lateinische Buchstaben, Ziffern, Leerzeichen und Zeichen erlaubt (außer | \" \\)",
        es="en el nombre del color solo se permiten letras latinas, dígitos, espacio y símbolos (excepto | \" \\)",
        fr="seuls lettres latines, chiffres, espace et symboles sont permis dans un nom de couleur (sauf | \" \\)",
        pt="no nome da cor só são permitidos letras latinas, dígitos, espaço e símbolos (exceto | \" \\)",
        zh="颜色名称只允许拉丁字母、数字、空格和符号（| \" \\ 除外）",
        ar="يُسمح في اسم اللون بالأحرف اللاتينية والأرقام والمسافة والرموز فقط (عدا | \" \\)")),
    (r"Нет доступа: нужен SSH-ключ или пароль\.", dict(
        en="Access denied: an SSH key or password is needed.", be="Няма доступу: патрэбны SSH-ключ або пароль.",
        de="Kein Zugriff: SSH-Schlüssel oder Passwort erforderlich.", es="Acceso denegado: se necesita una clave SSH o contraseña.",
        fr="Accès refusé : une clé SSH ou un mot de passe est nécessaire.", pt="Acesso negado: é preciso uma chave SSH ou palavra-passe.",
        zh="无访问权限：需要 SSH 密钥或密码。", ar="لا يوجد وصول: يلزم مفتاح SSH أو كلمة مرور.")),
    (r"Ключ принтера не подтверждён: один раз зайди в терминале: ssh root@IP", dict(
        en="Printer host key not confirmed: connect once in a terminal: ssh root@IP",
        be="Ключ прынтара не пацверджаны: адзін раз зайдзі ў тэрмінале: ssh root@IP",
        de="Hostschlüssel des Druckers nicht bestätigt: einmal im Terminal verbinden: ssh root@IP",
        es="Clave del host de la impresora no confirmada: conéctate una vez en un terminal: ssh root@IP",
        fr="Clé d'hôte de l'imprimante non confirmée : connecte-toi une fois dans un terminal : ssh root@IP",
        pt="Chave do anfitrião da impressora não confirmada: liga-te uma vez num terminal: ssh root@IP",
        zh="未确认打印机主机密钥：请在终端中连接一次：ssh root@IP",
        ar="مفتاح مضيف الطابعة غير مؤكد: اتصل مرة واحدة في الطرفية: ssh root@IP")),
    (r"Принтер не отвечает: проверь IP и что он включён\.", dict(
        en="Printer does not respond: check the IP and that it is on.", be="Прынтар не адказвае: правер IP і што ён уключаны.",
        de="Drucker antwortet nicht: IP prüfen und ob er eingeschaltet ist.", es="La impresora no responde: revisa la IP y que esté encendida.",
        fr="L'imprimante ne répond pas : vérifie l'IP et qu'elle est allumée.", pt="A impressora não responde: verifica o IP e se está ligada.",
        zh="打印机无响应：请检查 IP 以及是否已开机。", ar="الطابعة لا تستجيب: تحقق من IP ومن أنها قيد التشغيل.")),
    (r"scp не знает -O \(старый OpenSSH\) - повторяю без него", dict(
        en="scp does not know -O (old OpenSSH) - retrying without it", be="scp не ведае -O (стары OpenSSH) - паўтараю без яго",
        de="scp kennt -O nicht (altes OpenSSH) - neuer Versuch ohne", es="scp no conoce -O (OpenSSH antiguo) - reintento sin él",
        fr="scp ne connaît pas -O (ancien OpenSSH) - nouvel essai sans", pt="o scp não conhece -O (OpenSSH antigo) - a repetir sem ele",
        zh="scp 不支持 -O（旧版 OpenSSH）- 不带该参数重试", ar="scp لا يعرف -O (OpenSSH قديم) - إعادة المحاولة بدونه")),
    (r"<скрипт: (.*)>", dict(
        en=r"<script: \1>", be=r"<скрыпт: \1>", de=r"<Skript: \1>", es=r"<script: \1>",
        fr=r"<script : \1>", pt=r"<script: \1>", zh=r"<脚本：\1>", ar=r"<سكربت: \1>")),
    (r"скачивание меню брендов", dict(
        en="brand menu download", be="спампоўка меню брэндаў", de="Download des Markenmenüs", es="descarga del menú de marcas",
        fr="téléchargement du menu des marques", pt="transferência do menu de marcas", zh="下载品牌菜单", ar="تنزيل قائمة العلامات")),
    (r"скачивание базы", dict(
        en="database download", be="спампоўка базы", de="Download der Datenbank", es="descarga de la base",
        fr="téléchargement de la base", pt="transferência da base", zh="下载数据库", ar="تنزيل القاعدة")),
    (r"временная папка", dict(
        en="temp folder", be="часовая папка", de="temporärer Ordner", es="carpeta temporal",
        fr="dossier temporaire", pt="pasta temporária", zh="临时文件夹", ar="المجلد المؤقت")),
    (r"заливка", dict(en="upload", be="заліўка", de="Hochladen", es="subida", fr="envoi", pt="envio", zh="上传", ar="الرفع")),
    (r"установка", dict(en="install", be="усталёўка", de="Installation", es="instalación", fr="installation", pt="instalação", zh="安装", ar="التثبيت")),
    (r"блокировка", dict(en="lock", be="блакіроўка", de="Sperre", es="bloqueo", fr="verrouillage", pt="bloqueio", zh="锁定", ar="القفل")),
    (r"перезагрузка", dict(en="reboot", be="перазагрузка", de="Neustart", es="reinicio", fr="redémarrage", pt="reinício", zh="重启", ar="إعادة التشغيل")),
    (r": ошибка \(код (\d+)\)", dict(
        en=r": error (code \1)", be=r": памылка (код \1)", de=r": Fehler (Code \1)", es=r": error (código \1)",
        fr=r" : erreur (code \1)", pt=r": erro (código \1)", zh=r"：错误（代码 \1）", ar=r": خطأ (الرمز \1)")),
]
CORE_LANGS = ("en", "be", "de", "es", "fr", "pt", "zh", "ar")
assert all(set(r) == set(CORE_LANGS) for _, r in CORE_TR), "CORE_TR: у каждого шаблона должны быть все 8 языков"
CORE_EN = [(p, r["en"]) for p, r in CORE_TR]          # для совместимости (тесты)



# ---------- языки интерфейса ----------
# В списке выбора языка пункты ВСЕГДА на своём языке (самоназвания), независимо от текущего перевода.
LANGS = (("ru", "Русский"), ("be", "Беларуская"), ("en", "English"), ("de", "Deutsch"), ("es", "Español"),
         ("fr", "Français"), ("pt", "Português"), ("zh", "简体中文"), ("ar", "العربية"))
LANG_CODES = tuple(c for c, _ in LANGS)
LANG_NAMES = tuple(n for _, n in LANGS)


# ---------- язык и тема системы (только при первом запуске: пока в settings.json нет "lang" / "theme") ----------
_WIN_LANGID = {0x19: "ru", 0x23: "be", 0x09: "en", 0x07: "de", 0x0A: "es", 0x0C: "fr", 0x16: "pt", 0x04: "zh", 0x01: "ar"}


def _lang_code(name):
    """'ru_RU.UTF-8', 'be-BY', 'Russian_Russia', 'zh_CN' -> код из LANG_CODES или None."""
    if not name:
        return None
    n = str(name).strip().lower().replace("-", "_")
    if n in ("c", "posix") or n.startswith("c."):
        return None
    code = n.split(".")[0].split("@")[0].split("_")[0]
    if code in LANG_CODES:
        return code
    full = {"russian": "ru", "belarusian": "be", "english": "en", "german": "de", "spanish": "es", "french": "fr",
            "portuguese": "pt", "chinese": "zh", "arabic": "ar"}
    return full.get(code)


def detect_system_lang():
    """Язык системы -> один из 9 языков программы; не распознан или не поддерживается - en."""
    if sys.platform.startswith("win"):
        try:
            import ctypes
            lid = ctypes.windll.kernel32.GetUserDefaultUILanguage()
            c = _WIN_LANGID.get(lid & 0x3FF)
            if c:
                return c
        except Exception:
            pass
    cands = []
    if not sys.platform.startswith("win"):
        for v in ("LC_ALL", "LC_MESSAGES", "LANG"):
            if os.environ.get(v):
                cands.append(os.environ[v])
        if os.environ.get("LANGUAGE"):
            cands.extend(os.environ["LANGUAGE"].split(":"))
    try:
        import locale
        cands.append(locale.getlocale()[0])
    except Exception:
        pass
    for c in cands:
        if not c:
            continue
        if str(c).strip().upper() in ("C", "POSIX") or str(c).upper().startswith("C."):
            continue
        code = _lang_code(c)
        return code or "en"
    return "en"


def _hex_or_rgb_dark(val):
    """'#2a2e32' или '42,46,50' -> True, если цвет тёмный (яркость < 128)."""
    try:
        v = val.strip()
        if v.startswith("#") and len(v) >= 7:
            r, g, b = int(v[1:3], 16), int(v[3:5], 16), int(v[5:7], 16)
        else:
            r, g, b = [int(x) for x in v.split(",")[:3]]
        return (0.299 * r + 0.587 * g + 0.114 * b) < 128
    except Exception:
        return None


def detect_system_theme():
    """Тема системы: 'dark' | 'light'. Не удалось определить - 'dark'."""
    if sys.platform.startswith("win"):
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                                r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize") as k:
                return "light" if winreg.QueryValueEx(k, "AppsUseLightTheme")[0] else "dark"
        except Exception:
            return "dark"
    gt = os.environ.get("GTK_THEME", "")
    if gt:
        return "dark" if "dark" in gt.lower() else "light"
    cfg = os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config")
    kg = os.path.join(cfg, "kdeglobals")                     # KDE Plasma (Dolphin)
    if os.path.isfile(kg):
        try:
            sec, scheme, bg = None, None, None
            with open(kg, encoding="utf-8", errors="replace") as f:
                for line in f:
                    line = line.strip()
                    if line.startswith("["):
                        sec = line
                    elif "=" in line:
                        k, v = line.split("=", 1)
                        if sec == "[General]" and k.strip() == "ColorScheme":
                            scheme = v.strip()
                        elif sec == "[Colors:Window]" and k.strip() == "BackgroundNormal":
                            bg = v.strip()
            if bg:
                dk = _hex_or_rgb_dark(bg)
                if dk is not None:
                    return "dark" if dk else "light"
            if scheme:
                return "dark" if "dark" in scheme.lower() else "light"
        except Exception:
            pass
    try:                                                     # GNOME и родственные
        for key in ("color-scheme", "gtk-theme"):
            r = subprocess.run(["gsettings", "get", "org.gnome.desktop.interface", key],
                               capture_output=True, text=True, timeout=2)
            v = (r.stdout or "").strip().strip("'").lower()
            if r.returncode == 0 and v:
                if "dark" in v:
                    return "dark"
                if key == "color-scheme" and v in ("prefer-light",):
                    return "light"
                if key == "gtk-theme":
                    return "light"
    except Exception:
        pass
    return "dark"


# переводы на остальные языки: ключ -> строка (тот же набор ключей и те же %s/%d, что в TR)
TRX = {
    'be': {
        'app': '3MF -> прынтар SparkX i7 (CFS)',
        'projects': 'Праекты Creality Print (.3mf)',
        'add': 'Дадаць…',
        'remove': 'Прыбраць',
        'printer': 'Прынтар',
        'user': 'Карыстальнік:',
        'password': 'Пароль (калі няма SSH-ключа):',
        'mh': 'materials.h (неабавязкова):',
        'browse': 'Агляд…',
        'o_keep': 'Не чапаць існуючыя (--keep)',
        'o_clean': 'Чысціць дублі',
        'o_lock': 'Абараніць файл брэндаў ад воблака',
        'o_rmprint': 'Выдаліць копіі ад друку (ID 0000x)',
        'o_reboot': 'Перазагрузіць пасля',
        'o_hupd': 'Абнаўляць materials.h',
        'check': 'Праверыць',
        'apply': 'Заліць на прынтар',
        'open_bk': 'Адкрыць папку копій',
        'reboot_btn': 'Перазагрузіць прынтар',
        'st_ready': 'Дадай .3mf і націсні «Праверыць». Пакуль нічога не мяняецца.',
        'bk_label': 'Папка копій: %s',
        'tab_changes': 'Змены',
        'tab_log': 'Журнал',
        'tab_fil': 'Філаменты',
        'f_search': 'Пошук:',
        'f_noz': 'Сапло:',
        'f_all_noz': 'Усе',
        'f_count': 'Паказана %d з %d',
        'f_count_std': 'Паказана %d з %d  (свае %d, стандартныя %d)',
        'f_std': 'Паказваць стандартныя',
        'f_scope_own': 'Толькі свае матэрыялы (ID 9xxxx).',
        'f_scope_std': 'Свае матэрыялы (ID 9xxxx) і стандартныя Generic/Creality (шэрыя).',
        'f_src_cache': 'З кэша: атрымана з прынтара %s %s. Націсні «Абнавіць з прынтара», каб прачытаць нанова.',
        'bk_del': 'Выдаліць усе бэкапы',
        'delete': 'Выдаліць',
        'bk_none': 'Няма чаго выдаляць: у папцы\n%s\nзнойдзена копій праграмы: %d (апошнюю выдаляць не трэба).',
        'q_bk_del': 'Будзе выдалена копій: %d (%s) з папкі\n%s\n\nЗастанецца апошняя: %s (%s).\n\nВыдаляюцца толькі папкі копій гэтай праграмы (імя ГГГГММДД-ГГХХСС): спампаваныя з прынтара арыгіналы, залітыя файлы (new), materials.h.orig, materials_h_lines.txt. Іншыя файлы ў папцы, копіі *.bak-ДАТА на прынтары і побач з materials.h не крануцца.\n\nВыдаліць?',
        'r_bk_del': 'Выдалена копій: %d (%s). Засталася апошняя: %s.',
        'l_backup': 'Арыгіналы захаваны ў %s',
        'f_refresh': 'Абнавіць з прынтара',
        'f_nodata': 'Няма даных: націсні «Праверыць» або «Абнавіць з прынтара». Паказваюцца толькі свае матэрыялы (ID 9xxxx).',
        'f_src_check': 'Крыніца: прынтар %s, прачытана %s (пры «Праверыць»).',
        'f_src_upload': 'Крыніца: прынтар %s пасля заліўкі, %s.',
        'f_src_refresh': 'Крыніца: прынтар %s, прачытана %s (толькі чытанне).',
        'st_fil_reading': 'Чытаю файлы з прынтара (нічога не мяняю)…',
        'st_fil_done': 'Спіс філаментаў абноўлены: %d.',
        'c_id': 'ID',
        'c_brand': 'Брэнд',
        'c_name': 'Назва',
        'c_type': 'Тып',
        'c_noz': 'Сапло',
        'c_temp': 'Сапло °C (мін–макс)',
        'c_bed': 'Стол °C гл./тэкст.',
        'c_flow': 'Паток',
        'c_pa': 'PA',
        'c_mvs': 'мм³/с',
        'c_h': 'materials.h',
        'c_menu': 'Меню',
        'h_mat': 'Матэрыял',
        'h_what': 'Што будзе',
        'h_detail': 'Падрабязнасці (было -> стане)',
        'sel_full': 'Вылучаны радок цалкам',
        'h_hint': 'Радкі для скетча: уставіць у materials.h (у канец MATS) і перапрашыць.',
        'copy': 'Капіяваць',
        'copied': 'Радкі materials.h скапіяваны.',
        'theme': 'Тэма:',
        'lang': 'Мова:',
        'th_light': 'светлая',
        'th_dark': 'цёмная',
        'bk_dir': 'Папка копій:',
        'pick_bk': 'Папка для копій',
        'pick_3mf': 'Праекты .3mf',
        'f_3mf': 'Праект 3MF',
        'f_all': 'Усе',
        'pick_h': 'materials.h са скетча',
        'w_add': 'дадаць',
        'w_upd': 'замяніць параметры',
        'w_pc_del': 'копія ад друку: выдаліць',
        'w_pc_keep': 'копія ад друку: пакінуць',
        'w_dup_clean': 'дубль: пачысціць',
        'w_dup': 'дубль: знойдзены',
        'noz_w': 'сапло',
        'w_note': 'заўвага',
        'w_skip': 'без змен',
        'printer_files': '(файлы прынтара)',
        'd_add': 'сапло %s: тып %s, %s °C, стол %s °C (шаблон %s)',
        'd_addv': 'дададзены запіс для сапла %s (копія запісу %s, %s °C, стол %s °C), ID той жа',
        'd_upd': 'сапло %s: зменена палёў %d, ID той жа',
        'd_pc': 'дададзена прынтарам пры друку (брэнд %s); нашы ID 9xxxx не чапаем',
        'd_hdup': 'materials.h: паўторы ID %s',
        'w_hren': 'materials.h: перайменаваць',
        'd_hren': '%s / "%s" -> %s / "%s" (радок застаецца на месцы)',
        'st_checked': 'Праверана: дадаць %d, абнавіць %d, дубляў %d, копій ад друку %d',
        'st_nochange': 'Праверана: змен няма.',
        'st_checking': 'Спампоўваю і правяраю…',
        'st_err': 'Памылка.',
        'st_cancel': 'Адменена, на прынтары нічога не зменена.',
        'st_upload': 'Заліваю…',
        'st_lock': 'Абараняю…',
        'st_done': 'Гатова.',
        'st_rebooting': 'Прынтар перазагружаецца…',
        'st_send_reboot': 'Адпраўляю перазагрузку…',
        'yes': 'Так',
        'no': 'Не',
        'ok': 'OK',
        'cancel': 'Скасаваць',
        'e_no3mf': 'дадай хаця б адзін .3mf',
        'e_nofile': 'няма файла: %s',
        'e_noip': 'увядзі IP прынтара',
        'e_unexp': 'Нечаканая памылка, гл. «Журнал».\n\n%s',
        'e_open': 'Не ўдалося адкрыць папку:\n%s\n%s',
        'e_bkdir': 'Не ўдалося стварыць папку копій:\n%s\n%s',
        'l_error': 'ПАМЫЛКА: %s',
        'l_download': 'Спампоўваю файлы прынтара (арыгіналы не мяняюцца; рэзервовая копія захоўваецца ў папку копій пры заліўцы)',
        'l_uploaded': 'Залічана. Копіі на прынтары: *.bak-%s',
        'l_lock': 'Абарона: %s',
        'lock_fail': 'НЕ ПАЦВЕРДЖАНА',
        'l_reboot_sent': 'Каманда перазагрузкі адпраўлена.',
        'q_nochange_lock': 'Змен няма.\nПраверыць/уключыць абарону файла брэндаў?',
        'q_upload': "Заліць на прынтар %s?\n\nДадаць: %d\nАбнавіць: %d\nПачысціць дубляў: %d\nВыдаліць копій ад друку: %d\n\nНа прынтары застанецца копія *.bak-%s,\nарыгіналы на гэтым камп'ютары: %s",
        'q_h_part': 'materials.h: дадаць радкоў %d, вытворцаў %d, перайменаваць %d.\nКопія: %s.bak-%s',
        'q_h_same': 'materials.h: змен няма.',
        'q_nochange_h': 'На прынтары змен няма.\n\nАбнавіць толькі materials.h?\n%s',
        'e_h_changed': 'materials.h змяніўся пасля праверкі (%s). Націсні «Праверыць» яшчэ раз. Прынтар не крануты.',
        'l_h_written': 'materials.h абноўлены: %s (копія %s)',
        'r_h_written': 'materials.h абноўлены (копія %s).',
        'r_h_same': 'materials.h без змен.',
        'r_h_err': 'materials.h НЕ запісаны: %s',
        'r_uploaded': 'Файлы залітыя на прынтар.',
        'r_lock_ok': 'Абарона ад воблака працуе (LOCK_OK).',
        'r_lock_fail': 'УВАГА: абарона не пацверджана, воблака можа перазапісаць брэнды.',
        'q_reboot_after': '%s\n\nПеразагрузіць прынтар зараз?\nНЕ падчас друку!',
        'r_brands_hint': "\n\nБрэнды звычайна з'яўляюцца адразу; калі не — перазагрузі прынтар.",
        'q_reboot': 'Перазагрузіць прынтар %s?\n\nНЕ перазагружай падчас друку — друк спыніцца.',
        'e_reboot': 'перазагрузка: ssh вярнуў код %d',
        'q_close': 'Ідзе праца з прынтарам. Усё роўна закрыць?',
        'app_short': '3MF → прынтар',
        'nav_up': 'Заліўка 3MF',
        'nav_fil': 'Філаменты',
        'nav_mh': 'Arduino',
        'nav_bk': 'Бэкапы',
        'nav_log': 'Журнал',
        'nav_set': 'Налады',
        'up_sub': 'Твае філаменты з праектаў Creality Print → база і меню брэндаў прынтара',
        'c_proj': '1. Праекты',
        'c_opts': '2. Што зрабіць',
        'c_prev': '3. Папярэдні прагляд',
        'pj_file': 'Файл',
        'pj_dir': 'Папка',
        'pj_n': 'Філаменты',
        'dz_text': 'Перацягні сюды праекты .3mf або націсні «Дадаць…»',
        'dz_text_nodnd': 'Націсні «Дадаць…», каб выбраць праекты .3mf',
        'dz_sub': 'праект Creality Print з тваімі філаментамі',
        'dz_hover': 'Адпусці, каб дадаць праекты .3mf',
        'pj_more': '⇩ можна перацягнуць яшчэ .3mf сюды ці ў любое месца акна',
        'dnd_added': 'Дададзена праектаў: %d.',
        'dnd_skipped': ' Прапушчана: %d (не .3mf, няма файла ці ўжо ў спісе).',
        'dnd_none': 'Няма чаго дадаць: патрэбныя файлы .3mf (тыя, што ўжо ў спісе, прапускаюцца).',
        'l_dnd_off': 'Перацягванне недаступнае (%s) — карыстайся «Дадаць…».',
        'pv_empty': 'Спачатку дадай праекты .3mf',
        'pv_ready': "Націсні «Праверыць» — тут з'явяцца змены для прынтара.\nПраверка толькі спампоўвае файлы прынтара, нічога не мяняецца.",
        'pv_sum': 'дадаць %d · абнавіць %d · дубляў %d · без змен %d',
        'pv_stale_tag': 'састарэла',
        'pv_stale': '⚠  Зменена пасля праверкі: %s. Спіс ніжэй можа быць недакладны — націсні «Праверыць» яшчэ раз.',
        'ch_proj': 'праекты',
        'ch_h': 'шлях materials.h',
        'ch_printer': 'прынтар',
        'hint_add': 'ⓘ  Спачатку дадай праекты .3mf',
        'hint_check': 'ⓘ  Спачатку націсні «Праверыць»',
        'hint_ok': 'перад заліўкай захоўваецца копія',
        'cs_ok': '✓ Праверана ў %s — можна заліваць',
        'cs_stale': 'праверка з %s састарэла',
        'cs_nochange': '✓ Праверана ў %s — прынтар адпавядае праектам',
        'cs_reread': '✓ Залічана ў %s, перачытана — змен няма',
        'hint_nochange': 'ⓘ  Няма чаго заліваць',
        'st_reread': 'Залічана. Перачытваю прынтар…',
        'l_reread': 'Перачытваю прынтар пасля заліўкі (філаменты, materials.h, прагляд)…',
        'r_reread_same': 'Прынтар перачытаны: адпавядае праектам, змен няма.',
        'r_reread_left': 'Прынтар перачытаны: засталіся змены (дадаць %d, абнавіць %d) — гл. прагляд.',
        'r_reread_fail': 'Не ўдалося перачытаць прынтар: %s',
        'pc_reboot': '◌ %s\nперазагрузка…',
        'ping_reboot': 'прынтар перазагружаецца — сувязь праверыцца аўтаматычна',
        'l_back_online': 'Прынтар %s зноў на сувязі.',
        'l_reboot_wait_end': 'Прынтар %s не адказаў на працягу %d с пасля перазагрузкі.',
        'cs_done': '✓ Залічана ў %s',
        'e_need_check': 'Спачатку націсні «Праверыць»: «Заліць на прынтар» працуе толькі пасля свежай праверкі.',
        'fil_title': 'Філаменты на прынтары',
        'mh_sub': 'Матэрыялы, вытворцы і колеры для станцыі метак (скетч Arduino)',
        'mh_file': 'Файл',
        'mh_fw': 'Прашыўка',
        'fw_nano': 'Arduino Nano · 30 720 Б',
        'mh_nopath': 'шлях не зададзены — выберы materials.h скетча гэтай версіі праз «Выбраць…» (неабавязкова)',
        'mh_pick': 'Выбраць…',
        'mh_reset': 'Скінуць',
        'mh_badge': '✓ па змаўчанні · скетч з камплекта',
        'mh_badge_custom': 'свой шлях',
        'mh_info': 'файл знойдзены · вытворцаў %d, матэрыялаў %d, колераў %d · зменены %s',
        'fl_line': 'Flash (%s): ~%s / %s Б (%s)',
        'fl_nano_over': '⚠ Перавышае ліміт звычайнай Nano %s Б — скараці спіс.',
        'fl_nano_near': '⚠ Блізка да ліміту звычайнай Nano %s Б (запас ~%s Б) — лепш не дадаваць лішняе.',
        'fl_left': 'засталося ~%s Б',
        'fl_over_by': 'перавышэнне ~%s Б',
        'mh_info_none': 'файл не знойдзены',
        'mh_info_bad': 'файл не чытаецца як materials.h',
        'mh_tab_upd': 'Абнаўленні матэрыялаў',
        'mh_tab_col': 'Колеры прашыўкі (%d)',
        'l_sync_synced': 'Суседні скетч абноўлены гэтак жа: %s (копія %s)',
        'l_sync_same': 'Суседні скетч ужо такі ж: %s',
        'l_sync_diverged': 'УВАГА: %s адрозніваецца ад асноўнага materials.h і НЕ перазапісаны. Параўнай файлы і перанясі змены ўручную.',
        'l_sync_error': 'Суседні скетч %s не абноўлены: %s',
        'w_sync_div': 'Асноўны materials.h захаваны. Але гэтыя файлы ў суседніх скетчах адрозніваліся ад яго і НЕ зменены:\n\n%s\n\nПараўнай іх і перанясі змены ўручную.',
        'ch_hfile': 'файл materials.h (колеры)',
        'col_add': '+ Дадаць колер…',
        'col_del': 'Выдаліць вылучаны',
        'col_undo': 'Вярнуць',
        'col_save': 'Захаваць у materials.h',
        'col_save_yes': 'Захаваць',
        'col_cnt': '%d → %d колераў · %s',
        'col_dnd': '⋮⋮ Перацягвай колеры мышшу, каб задаць парадак.',
        'col_moved': 'парадак зменены',
        'col_order_same': 'без змен',
        'col_order_new': 'новы (перацягванне)',
        'col_hint': 'Той жа парадак, што на экране станцыі: адзін радок = адна старонка палоскі (па 7). Вылучы колер → ✕ або «Выдаліць вылучаны»; «↶ вярнуць» адмяняе. Зялёны = новы. Запісваецца толькі па «Захаваць у materials.h».',
        'col_nonames': 'У гэтым materials.h няма COLOR_NAMES — імёны не захоўваюцца, паказваецца толькі колер.',
        'col_nopath': 'Шлях да materials.h не зададзены — выберы файл вышэй.',
        'col_nofile': 'Няма файла: %s',
        'col_err': 'Колеры не прачытаны: %s',
        'col_restore': '↶ вярнуць',
        'col_plus': '+%d (%s)',
        'col_minus': '−%d (%s)',
        'col_unsaved': 'Не захавана: %s',
        'col_clean': 'Змен няма',
        'st_col_added': 'Колер %s дададзены ў спіс — пасля захавай у materials.h.',
        'st_col_moved': 'Колер %s перамешчаны на пазіцыю %d — пасля захавай у materials.h.',
        'st_col_reverted': 'Змены колераў адкінуты, спіс перачытаны з файла.',
        'st_col_saved': 'Колеры захаваны: %d, копія %s',
        'l_col_saved': 'Колеры запісаны ў %s: +%d, −%d, усяго %d. Копія: %s',
        'l_col_dropped': 'Шлях materials.h зменены — незахаваныя змены колераў для %s адкінуты.',
        'e_col_changed': '%s змяніўся пасля чытання. Націсні «Вярнуць», каб перачытаць, і паўтары змены.',
        'q_col_save': 'Захаваць колеры ў materials.h?\n\nКолераў: %d → %d\nДадаць: %s\nВыдаліць: %s\nПарадак: %s\n\nФайл: %s\nКопія: %s.bak-%s (побач з файлам)\n\nПеразапісваюцца толькі COLORS[] і COLOR_NAMES[], усё астатняе (вытворцы, матэрыялы, канцы радкоў) застаецца. Потым прашы скетч у станцыю.',
        'q_close_col': 'Ёсць незахаваныя змены колераў. Закрыць без захавання?',
        'cd_title': 'Дадаць колер',
        'cd_presets': 'Гатовыя',
        'cd_system': 'Сістэмная палітра…',
        'cd_name': 'Імя',
        'cd_add': 'Дадаць',
        'cd_namehint': 'англійскія літары A–Z, лічбы, пропуск і - + . / ( ) _, да 12 сімвалаў (%d/12)\nможна пакінуць пустым — на экране будзе «Custom» і #hex',
        'cd_nonames': 'імёны не падтрымліваюцца гэтым materials.h (няма COLOR_NAMES)',
        'cd_screen': 'На экране станцыі (ST7789, RGB565 → %s)',
        'cd_colno': 'колер %d/%d',
        'cd_first': '✓ першы колер у спісе',
        'cd_dup': '⚠ такі колер ужо ёсць: %s — дадаваць не трэба',
        'cd_close': '⚠ вельмі падобны на %s — на экране цяжка адрозніць',
        'cd_new': '✓ такога яшчэ няма (бліжэйшы — %s)',
        'cd_pos': 'стане ў канец спісу (№ %d); запішацца па «Захаваць у materials.h»',
        'o_hupd2': 'Абнаўляць разам з заліўкай на прынтар (копія .bak-ДАТА побач з файлам)',
        'mh_st_nocheck': 'Яшчэ не правяралася',
        'mh_st_nocheck2': "Націсні «Праверыць» на экране «Заліўка 3MF» — тут з'явяцца радкі для скетча.",
        'mh_st_behind': '⚠  Адстае ад прынтара: дадаць радкоў %d, вытворцаў %d, перайменаваць %d',
        'mh_st_same': '✓ Адпавядае прынтару',
        'mh_st_nofile': 'Файл не выбраны',
        'mh_st_nofile2': 'Ніжэй — радкі, якіх не хапае ў materials.h у параўнанні з прынтарам (правераны па копіі скетча ў праграме).',
        'mh_st_file': 'Файл: %s',
        'mh_st_stale': ' Праверка састарэла — націсні «Праверыць» яшчэ раз.',
        'mh_st_written': '✓ materials.h абноўлены (копія %s)',
        'mh_lines': 'Радкі для скетча',
        'mh_update': 'Абнавіць файл',
        'mh_hint_path': 'запіша змены ў materials.h, побач застанецца копія materials.h.bak-ДАТА',
        'mh_hint_nopath': 'ⓘ  Шлях не зададзены — націсні «Капіяваць» і ўстаў радкі ў свой materials.h уручную',
        'mh_hint_same': 'у файле нічога мяняць не трэба',
        'mh_hint_check': 'ⓘ  Спачатку націсні «Праверыць» на экране «Заліўка 3MF»',
        'q_h_only': 'Абнавіць materials.h? Прынтар не мяняецца.\n\n%s',
        'bk_sub': 'Перад кожнай заліўкай захоўваецца копія файлаў прынтара (праверка копій не робіць)',
        'bk_copies': 'Бэкапы',
        'bk_info': '%d · %s · апошні %s',
        'bk_info0': 'бэкапаў пакуль няма',
        'bk_when': 'Калі',
        'bk_name': 'Папка',
        'bk_what': 'Што ўнутры',
        'bk_size': 'Памер',
        'log_sub': 'Усё, што праграма рабіла з прынтарам і файламі',
        'clear': 'Ачысціць',
        'log_copied': 'Журнал скапіяваны.',
        'set_sub': 'Злучэнне з прынтарам і выгляд',
        's_ip': 'IP-адрас',
        's_user': 'Карыстальнік',
        's_pw': 'Пароль (калі няма SSH-ключа)',
        's_pw_hint': 'пароль не захоўваецца; пустое поле — толькі SSH-ключ',
        'ping': 'Праверыць сувязь',
        'reboot_btn2': 'Перазагрузіць прынтар…',
        's_view': 'Выгляд',
        's_theme': 'Тэма',
        's_lang': 'Мова',
        's_note': 'Опцыі заліўкі — на экране «Заліўка 3MF», шлях materials.h — у «Arduino», папка копій — у «Бэкапы».',
        'st_pinging': 'Правяраю сувязь з прынтарам…',
        'ping_ok': '● сувязь ёсць (%s), база матэрыялаў знойдзена',
        'ping_ok_nodb': '● сувязь ёсць (%s), але база матэрыялаў не знойдзена',
        'ping_fail': '✖ няма сувязі: %s',
        'ping_none': 'сувязь яшчэ не правяралася',
        'ping_wait': 'Падключэнне… (%s)',
        'ping_needpw': 'патрэбны пароль: уваход па SSH-ключы (і заводскім паролем) не прайшоў. Увядзі пароль — сувязь праверыцца сама.',
        'ping_badpw': 'няправільны пароль або ўваход забаронены',
        'pc_wait': '◌ %s\nпадключэнне…',
        'pc_needpw': '● %s\nпатрэбны пароль',
        'pc_pwbtn': 'Увесці пароль…',
        'l_ping_auto': 'Аўтаправерка сувязі з %s (%s)…',
        'l_ping_needpw': 'Сувязь з %s: патрэбны пароль (уваход па ключы не прайшоў).',
        'l_mux_exit': 'Агульнае SSH-злучэнне з %s закрыта.',
        'auth_key': 'SSH-ключ',
        'auth_pw': 'пароль',
        'pc_title': 'Прынтар',
        'pc_ok': '● %s\nна сувязі',
        'pc_fail': '● %s\nняма сувязі',
        'pc_unk': '○ %s',
        'pc_key': '%s · SSH-ключ',
        'pc_pw': '%s · пароль',
        'pc_lock_on': 'абарона ад воблака: уключана',
        'pc_lock_off': 'абарона ад воблака: выключана',
        'reboot_short': 'Перазагрузіць…',
        'e_ascii': 'Толькі англійскія літары (A–Z), лічбы, пропуск і знакі - + . / ( ) _',
        'e_ascii_ch': 'Сімвал «%s» недапушчальны. Толькі англійскія літары (A–Z), лічбы, пропуск і знакі - + . / ( ) _',
        'e_name_long': 'Імя даўжэйшае за %d сімвалаў.',
        'u_kb': 'КБ',
        'u_mb': 'МБ',
        'code_n': 'код %d',
    },
    'de': {
        'app': '3MF -> Drucker SparkX i7 (CFS)',
        'projects': 'Creality-Print-Projekte (.3mf)',
        'add': 'Hinzufügen…',
        'remove': 'Entfernen',
        'printer': 'Drucker',
        'user': 'Benutzer:',
        'password': 'Passwort (falls kein SSH-Schlüssel):',
        'mh': 'materials.h (optional):',
        'browse': 'Durchsuchen…',
        'o_keep': 'Vorhandene nicht ändern (--keep)',
        'o_clean': 'Duplikate bereinigen',
        'o_lock': 'Markendatei vor der Cloud schützen',
        'o_rmprint': 'Druckkopien entfernen (ID 0000x)',
        'o_reboot': 'Danach neu starten',
        'o_hupd': 'materials.h aktualisieren',
        'check': 'Prüfen',
        'apply': 'Auf den Drucker laden',
        'open_bk': 'Sicherungsordner öffnen',
        'reboot_btn': 'Drucker neu starten',
        'st_ready': 'Füge eine .3mf hinzu und klicke auf «Prüfen». Noch wird nichts geändert.',
        'bk_label': 'Sicherungsordner: %s',
        'tab_changes': 'Änderungen',
        'tab_log': 'Protokoll',
        'tab_fil': 'Filamente',
        'f_search': 'Suche:',
        'f_noz': 'Düse:',
        'f_all_noz': 'Alle',
        'f_count': '%d von %d angezeigt',
        'f_count_std': '%d von %d angezeigt  (eigene %d, Standard %d)',
        'f_std': 'Standard anzeigen',
        'f_scope_own': 'Nur eigene Materialien (IDs 9xxxx).',
        'f_scope_std': 'Eigene Materialien (IDs 9xxxx) und Standard-Generic/Creality (grau).',
        'f_src_cache': 'Aus dem Cache: vom Drucker %s am %s gelesen. «Vom Drucker aktualisieren» liest erneut.',
        'bk_del': 'Alle Sicherungen löschen',
        'delete': 'Löschen',
        'bk_none': 'Nichts zu löschen: Der Ordner\n%s\nenthält %d Sicherung(en) dieses Programms (die neueste bleibt immer erhalten).',
        'q_bk_del': 'Zu löschende Sicherungen: %d (%s) aus dem Ordner\n%s\n\nDie neueste bleibt erhalten: %s (%s).\n\nEntfernt werden nur Sicherungsordner dieses Programms (Name JJJJMMTT-HHMMSS): vom Drucker geladene Originale, hochgeladene Dateien (new), materials.h.orig, materials_h_lines.txt. Andere Dateien im Ordner sowie *.bak-DATUM-Kopien auf dem Drucker und neben materials.h bleiben unberührt.\n\nLöschen?',
        'r_bk_del': '%d Sicherung(en) gelöscht (%s). Die neueste bleibt: %s.',
        'l_backup': 'Originale gespeichert in %s',
        'f_refresh': 'Vom Drucker aktualisieren',
        'f_nodata': 'Keine Daten: klicke auf «Prüfen» oder «Vom Drucker aktualisieren». Es werden nur eigene Materialien (IDs 9xxxx) angezeigt.',
        'f_src_check': 'Quelle: Drucker %s, gelesen um %s (bei «Prüfen»).',
        'f_src_upload': 'Quelle: Drucker %s nach dem Hochladen, %s.',
        'f_src_refresh': 'Quelle: Drucker %s, gelesen um %s (nur lesen).',
        'st_fil_reading': 'Lese Druckerdateien (nichts wird geändert)…',
        'st_fil_done': 'Filamentliste aktualisiert: %d.',
        'c_id': 'ID',
        'c_brand': 'Marke',
        'c_name': 'Name',
        'c_type': 'Typ',
        'c_noz': 'Düse',
        'c_temp': 'Düse °C (min–max)',
        'c_bed': 'Bett °C glatt/text.',
        'c_flow': 'Fluss',
        'c_pa': 'PA',
        'c_mvs': 'mm³/s',
        'c_h': 'materials.h',
        'c_menu': 'Menü',
        'h_mat': 'Material',
        'h_what': 'Aktion',
        'h_detail': 'Details (alt -> neu)',
        'sel_full': 'Ausgewählte Zeile, voller Text',
        'h_hint': 'Sketch-Zeilen: in materials.h (Ende von MATS) einfügen und neu flashen.',
        'copy': 'Kopieren',
        'copied': 'materials.h-Zeilen kopiert.',
        'theme': 'Design:',
        'lang': 'Sprache:',
        'th_light': 'hell',
        'th_dark': 'dunkel',
        'bk_dir': 'Sicherungsordner:',
        'pick_bk': 'Sicherungsordner',
        'pick_3mf': '.3mf-Projekte',
        'f_3mf': '3MF-Projekt',
        'f_all': 'Alle',
        'pick_h': 'materials.h aus dem Sketch',
        'w_add': 'hinzufügen',
        'w_upd': 'Parameter ersetzen',
        'w_pc_del': 'Druckkopie: entfernen',
        'w_pc_keep': 'Druckkopie: behalten',
        'w_dup_clean': 'Duplikat: bereinigen',
        'w_dup': 'Duplikat: gefunden',
        'noz_w': 'Düse',
        'w_note': 'Hinweis',
        'w_skip': 'keine Änderung',
        'printer_files': '(Druckerdateien)',
        'd_add': 'Düse %s: Typ %s, %s °C, Bett %s °C (Vorlage %s)',
        'd_addv': 'Eintrag für Düse %s hinzugefügt (Kopie des Eintrags %s, %s °C, Bett %s °C), ID unverändert',
        'd_upd': 'Düse %s: %d Felder geändert, ID unverändert',
        'd_pc': 'vom Drucker beim Drucken angelegt (Marke %s); unsere 9xxxx-IDs bleiben unberührt',
        'd_hdup': 'materials.h: doppelte IDs %s',
        'w_hren': 'materials.h: umbenennen',
        'd_hren': '%s / "%s" -> %s / "%s" (Zeile bleibt an ihrer Stelle)',
        'st_checked': 'Geprüft: hinzufügen %d, aktualisieren %d, Duplikate %d, Druckkopien %d',
        'st_nochange': 'Geprüft: keine Änderungen.',
        'st_checking': 'Lade herunter und prüfe…',
        'st_err': 'Fehler.',
        'st_cancel': 'Abgebrochen, auf dem Drucker wurde nichts geändert.',
        'st_upload': 'Lade hoch…',
        'st_lock': 'Schütze…',
        'st_done': 'Fertig.',
        'st_rebooting': 'Drucker startet neu…',
        'st_send_reboot': 'Sende Neustart…',
        'yes': 'Ja',
        'no': 'Nein',
        'ok': 'OK',
        'cancel': 'Abbrechen',
        'e_no3mf': 'füge mindestens eine .3mf hinzu',
        'e_nofile': 'Datei nicht gefunden: %s',
        'e_noip': 'gib die IP des Druckers ein',
        'e_unexp': 'Unerwarteter Fehler, siehe «Protokoll».\n\n%s',
        'e_open': 'Ordner konnte nicht geöffnet werden:\n%s\n%s',
        'e_bkdir': 'Sicherungsordner konnte nicht angelegt werden:\n%s\n%s',
        'l_error': 'FEHLER: %s',
        'l_download': 'Lade Druckerdateien herunter (Originale werden nie geändert; beim Hochladen wird eine Sicherung im Sicherungsordner abgelegt)',
        'l_uploaded': 'Hochgeladen. Sicherungen auf dem Drucker: *.bak-%s',
        'l_lock': 'Schutz: %s',
        'lock_fail': 'NICHT BESTÄTIGT',
        'l_reboot_sent': 'Neustartbefehl gesendet.',
        'q_nochange_lock': 'Keine Änderungen.\nSchutz der Markendatei prüfen/aktivieren?',
        'q_upload': 'Auf den Drucker %s laden?\n\nHinzufügen: %d\nAktualisieren: %d\nDuplikate bereinigen: %d\nDruckkopien entfernen: %d\n\nDer Drucker behält eine Kopie *.bak-%s,\nOriginale auf diesem Computer: %s',
        'q_h_part': 'materials.h: %d Zeilen und %d Hersteller hinzufügen, %d umbenennen.\nSicherung: %s.bak-%s',
        'q_h_same': 'materials.h: keine Änderungen.',
        'q_nochange_h': 'Keine Änderungen auf dem Drucker.\n\nNur materials.h aktualisieren?\n%s',
        'e_h_changed': 'materials.h wurde nach der Prüfung geändert (%s). Klicke erneut auf «Prüfen». Der Drucker wurde nicht angetastet.',
        'l_h_written': 'materials.h aktualisiert: %s (Sicherung %s)',
        'r_h_written': 'materials.h aktualisiert (Sicherung %s).',
        'r_h_same': 'materials.h unverändert.',
        'r_h_err': 'materials.h NICHT geschrieben: %s',
        'r_uploaded': 'Dateien auf den Drucker geladen.',
        'r_lock_ok': 'Cloud-Schutz funktioniert (LOCK_OK).',
        'r_lock_fail': 'WARNUNG: Schutz nicht bestätigt, die Cloud kann die Marken überschreiben.',
        'q_reboot_after': '%s\n\nDrucker jetzt neu starten?\nNICHT während eines Drucks!',
        'r_brands_hint': '\n\nMarken erscheinen meist sofort; sonst den Drucker neu starten.',
        'q_reboot': 'Drucker %s neu starten?\n\nNICHT während eines Drucks neu starten – der Druck wird abgebrochen.',
        'e_reboot': 'Neustart: ssh lieferte Code %d',
        'q_close': 'Eine Druckeraktion läuft. Trotzdem schließen?',
        'app_short': '3MF → Drucker',
        'nav_up': '3MF hochladen',
        'nav_fil': 'Filamente',
        'nav_mh': 'Arduino',
        'nav_bk': 'Sicherungen',
        'nav_log': 'Protokoll',
        'nav_set': 'Einstellungen',
        'up_sub': 'Deine Filamente aus Creality-Print-Projekten → Datenbank und Markenmenü des Druckers',
        'c_proj': '1. Projekte',
        'c_opts': '2. Was tun',
        'c_prev': '3. Vorschau',
        'pj_file': 'Datei',
        'pj_dir': 'Ordner',
        'pj_n': 'Filamente',
        'dz_text': '.3mf-Projekte hierher ziehen oder «Hinzufügen…» klicken',
        'dz_text_nodnd': 'Klicke auf «Hinzufügen…», um .3mf-Projekte zu wählen',
        'dz_sub': 'ein Creality-Print-Projekt mit deinen Filamenten',
        'dz_hover': 'Loslassen, um die .3mf-Projekte hinzuzufügen',
        'pj_more': '⇩ weitere .3mf-Dateien hierher oder irgendwo ins Fenster ziehen',
        'dnd_added': 'Projekte hinzugefügt: %d.',
        'dnd_skipped': ' Übersprungen: %d (keine .3mf, fehlt oder bereits in der Liste).',
        'dnd_none': 'Nichts hinzuzufügen: .3mf-Dateien werden benötigt (bereits gelistete werden übersprungen).',
        'l_dnd_off': 'Drag & Drop nicht verfügbar (%s) – nutze «Hinzufügen…».',
        'pv_empty': 'Füge zuerst .3mf-Projekte hinzu',
        'pv_ready': 'Klicke auf «Prüfen» – hier erscheinen die Änderungen für den Drucker.\nBeim Prüfen werden nur Druckerdateien geladen, nichts wird geändert.',
        'pv_sum': 'hinzufügen %d · aktualisieren %d · Duplikate %d · unverändert %d',
        'pv_stale_tag': 'veraltet',
        'pv_stale': '⚠  Nach der Prüfung geändert: %s. Die Liste unten ist evtl. ungenau – klicke erneut auf «Prüfen».',
        'ch_proj': 'Projekte',
        'ch_h': 'materials.h-Pfad',
        'ch_printer': 'Drucker',
        'hint_add': 'ⓘ  Füge zuerst .3mf-Projekte hinzu',
        'hint_check': 'ⓘ  Klicke zuerst auf «Prüfen»',
        'hint_ok': 'vor dem Hochladen wird eine Sicherung angelegt',
        'cs_ok': '✓ Geprüft um %s – bereit zum Hochladen',
        'cs_stale': 'die Prüfung von %s ist veraltet',
        'cs_nochange': '✓ Geprüft um %s – der Drucker entspricht den Projekten',
        'cs_reread': '✓ Hochgeladen um %s, neu gelesen – keine Änderungen',
        'hint_nochange': 'ⓘ  Nichts hochzuladen',
        'st_reread': 'Hochgeladen. Lese den Drucker neu…',
        'l_reread': 'Lese den Drucker nach dem Hochladen neu (Filamente, materials.h, Vorschau)…',
        'r_reread_same': 'Drucker neu gelesen: entspricht den Projekten, keine Änderungen.',
        'r_reread_left': 'Drucker neu gelesen: Änderungen bleiben (hinzufügen %d, aktualisieren %d) – siehe Vorschau.',
        'r_reread_fail': 'Drucker konnte nicht neu gelesen werden: %s',
        'pc_reboot': '◌ %s\nstartet neu…',
        'ping_reboot': 'der Drucker startet neu – die Verbindung wird automatisch geprüft',
        'l_back_online': 'Drucker %s ist wieder online.',
        'l_reboot_wait_end': 'Drucker %s hat innerhalb von %d s nach dem Neustart nicht geantwortet.',
        'cs_done': '✓ Hochgeladen um %s',
        'e_need_check': 'Klicke zuerst auf «Prüfen»: «Auf den Drucker laden» funktioniert nur nach einer frischen Prüfung.',
        'fil_title': 'Filamente auf dem Drucker',
        'mh_sub': 'Materialien, Hersteller und Farben für die Tag-Station (Arduino-Sketch)',
        'mh_file': 'Datei',
        'mh_fw': 'Firmware',
        'fw_nano': 'Arduino Nano · 30 720 B',
        'mh_nopath': 'kein Pfad – wähle die materials.h des Sketches dieser Version mit «Auswählen…» (optional)',
        'mh_pick': 'Auswählen…',
        'mh_reset': 'Zurücksetzen',
        'mh_badge': '✓ Standard · mitgelieferter Sketch',
        'mh_badge_custom': 'eigener Pfad',
        'mh_info': 'Datei gefunden · %d Hersteller, %d Materialien, %d Farben · geändert %s',
        'fl_line': 'Flash (%s): ~%s / %s B (%s)',
        'fl_nano_over': '⚠ Überschreitet das Limit der Standard-Nano von %s B – kürze die Liste.',
        'fl_nano_near': '⚠ Nahe am Limit der Standard-Nano von %s B (noch ~%s B frei) – besser nichts mehr hinzufügen.',
        'fl_left': '~%s B frei',
        'fl_over_by': '~%s B zu viel',
        'mh_info_none': 'Datei nicht gefunden',
        'mh_info_bad': 'die Datei lässt sich nicht als materials.h lesen',
        'mh_tab_upd': 'Material-Updates',
        'mh_tab_col': 'Firmware-Farben (%d)',
        'l_sync_synced': 'Geschwister-Sketch ebenso aktualisiert: %s (Sicherung %s)',
        'l_sync_same': 'Geschwister-Sketch ist bereits identisch: %s',
        'l_sync_diverged': 'WARNUNG: %s weicht von der Haupt-materials.h ab und wurde NICHT überschrieben. Vergleiche die Dateien und übertrage die Änderungen von Hand.',
        'l_sync_error': 'Geschwister-Sketch %s nicht aktualisiert: %s',
        'w_sync_div': 'Die Haupt-materials.h wurde gespeichert. Diese Dateien in Geschwister-Sketches wichen jedoch davon ab und wurden NICHT geändert:\n\n%s\n\nVergleiche sie und übertrage die Änderungen von Hand.',
        'ch_hfile': 'Datei materials.h (Farben)',
        'col_add': '+ Farbe hinzufügen…',
        'col_del': 'Auswahl löschen',
        'col_undo': 'Zurücknehmen',
        'col_save': 'In materials.h speichern',
        'col_save_yes': 'Speichern',
        'col_cnt': '%d → %d Farben · %s',
        'col_dnd': '⋮⋮ Farben mit der Maus ziehen, um die Reihenfolge festzulegen.',
        'col_moved': 'Reihenfolge geändert',
        'col_order_same': 'unverändert',
        'col_order_new': 'neu (Drag & Drop)',
        'col_hint': 'Gleiche Reihenfolge wie auf dem Stationsbildschirm: eine Zeile = eine Leistenseite (je 7). Farbe wählen → ✕ oder «Auswahl löschen»; «↶ wiederherstellen» macht es rückgängig. Grün = neu. Geschrieben wird nur bei «In materials.h speichern».',
        'col_nonames': 'Diese materials.h hat kein COLOR_NAMES – Namen werden nicht gespeichert, nur die Farbe wird angezeigt.',
        'col_nopath': 'Kein materials.h-Pfad – wähle die Datei oben.',
        'col_nofile': 'Datei nicht gefunden: %s',
        'col_err': 'Farben nicht gelesen: %s',
        'col_restore': '↶ wiederherstellen',
        'col_plus': '+%d (%s)',
        'col_minus': '−%d (%s)',
        'col_unsaved': 'Nicht gespeichert: %s',
        'col_clean': 'Keine Änderungen',
        'st_col_added': 'Farbe %s zur Liste hinzugefügt – zum Schluss in materials.h speichern.',
        'st_col_moved': 'Farbe %s auf Position %d verschoben – zum Schluss in materials.h speichern.',
        'st_col_reverted': 'Farbänderungen verworfen, Liste neu aus der Datei gelesen.',
        'st_col_saved': 'Farben gespeichert: %d, Sicherung %s',
        'l_col_saved': 'Farben in %s geschrieben: +%d, −%d, insgesamt %d. Sicherung: %s',
        'l_col_dropped': 'materials.h-Pfad geändert – ungespeicherte Farbänderungen für %s verworfen.',
        'e_col_changed': '%s wurde nach dem Lesen geändert. Klicke auf «Zurücknehmen», um neu zu lesen, und wiederhole die Änderungen.',
        'q_col_save': 'Farben in materials.h speichern?\n\nFarben: %d → %d\nHinzufügen: %s\nEntfernen: %s\nReihenfolge: %s\n\nDatei: %s\nSicherung: %s.bak-%s (neben der Datei)\n\nNur COLORS[] und COLOR_NAMES[] werden neu geschrieben, alles andere (Hersteller, Materialien, Zeilenenden) bleibt. Danach den Sketch auf die Station flashen.',
        'q_close_col': 'Es gibt ungespeicherte Farbänderungen. Ohne Speichern schließen?',
        'cd_title': 'Farbe hinzufügen',
        'cd_presets': 'Vorgaben',
        'cd_system': 'Systempalette…',
        'cd_name': 'Name',
        'cd_add': 'Hinzufügen',
        'cd_namehint': 'englische Buchstaben A–Z, Ziffern, Leerzeichen und - + . / ( ) _, bis 12 Zeichen (%d/12)\ndarf leer sein – der Bildschirm zeigt «Custom» und #hex',
        'cd_nonames': 'Namen werden von dieser materials.h nicht unterstützt (kein COLOR_NAMES)',
        'cd_screen': 'Auf dem Stationsbildschirm (ST7789, RGB565 → %s)',
        'cd_colno': 'Farbe %d/%d',
        'cd_first': '✓ erste Farbe in der Liste',
        'cd_dup': '⚠ diese Farbe gibt es schon: %s – nicht nötig hinzuzufügen',
        'cd_close': '⚠ sehr ähnlich zu %s – auf dem Bildschirm schwer zu unterscheiden',
        'cd_new': '✓ noch nicht in der Liste (am nächsten – %s)',
        'cd_pos': 'kommt ans Ende der Liste (Nr. %d); geschrieben bei «In materials.h speichern»',
        'o_hupd2': 'Zusammen mit dem Hochladen aktualisieren (.bak-DATUM-Kopie neben der Datei)',
        'mh_st_nocheck': 'Noch nicht geprüft',
        'mh_st_nocheck2': 'Klicke auf der Seite «3MF hochladen» auf «Prüfen» – hier erscheinen die Sketch-Zeilen.',
        'mh_st_behind': '⚠  Hinter dem Drucker: %d Zeilen und %d Hersteller hinzufügen, %d umbenennen',
        'mh_st_same': '✓ Entspricht dem Drucker',
        'mh_st_nofile': 'Keine Datei gewählt',
        'mh_st_nofile2': 'Unten stehen die Zeilen, die materials.h im Vergleich zum Drucker fehlen (geprüft gegen die Sketch-Kopie des Programms).',
        'mh_st_file': 'Datei: %s',
        'mh_st_stale': ' Die Prüfung ist veraltet – klicke erneut auf «Prüfen».',
        'mh_st_written': '✓ materials.h aktualisiert (Sicherung %s)',
        'mh_lines': 'Sketch-Zeilen',
        'mh_update': 'Datei aktualisieren',
        'mh_hint_path': 'schreibt die Änderungen in materials.h, daneben bleibt eine Kopie materials.h.bak-DATUM',
        'mh_hint_nopath': 'ⓘ  Kein Pfad – klicke auf «Kopieren» und füge die Zeilen von Hand in deine materials.h ein',
        'mh_hint_same': 'in der Datei ist nichts zu ändern',
        'mh_hint_check': 'ⓘ  Klicke zuerst auf der Seite «3MF hochladen» auf «Prüfen»',
        'q_h_only': 'materials.h aktualisieren? Der Drucker wird nicht geändert.\n\n%s',
        'bk_sub': 'Vor jedem Hochladen wird eine Kopie der Druckerdateien gespeichert (Prüfen erstellt keine Kopien)',
        'bk_copies': 'Sicherungen',
        'bk_info': '%d · %s · neueste %s',
        'bk_info0': 'noch keine Sicherungen',
        'bk_when': 'Wann',
        'bk_name': 'Ordner',
        'bk_what': 'Inhalt',
        'bk_size': 'Größe',
        'log_sub': 'Alles, was das Programm mit dem Drucker und den Dateien gemacht hat',
        'clear': 'Leeren',
        'log_copied': 'Protokoll kopiert.',
        'set_sub': 'Druckerverbindung und Darstellung',
        's_ip': 'IP-Adresse',
        's_user': 'Benutzer',
        's_pw': 'Passwort (falls kein SSH-Schlüssel)',
        's_pw_hint': 'das Passwort wird nicht gespeichert; leeres Feld – nur SSH-Schlüssel',
        'ping': 'Verbindung testen',
        'reboot_btn2': 'Drucker neu starten…',
        's_view': 'Darstellung',
        's_theme': 'Design',
        's_lang': 'Sprache',
        's_note': 'Upload-Optionen findest du auf der Seite «3MF hochladen», den materials.h-Pfad unter «Arduino», den Sicherungsordner unter «Sicherungen».',
        'st_pinging': 'Teste die Verbindung zum Drucker…',
        'ping_ok': '● verbunden (%s), Materialdatenbank gefunden',
        'ping_ok_nodb': '● verbunden (%s), aber die Materialdatenbank wurde nicht gefunden',
        'ping_fail': '✖ keine Verbindung: %s',
        'ping_none': 'Verbindung noch nicht getestet',
        'ping_wait': 'Verbinde… (%s)',
        'ping_needpw': 'Passwort nötig: Anmeldung mit SSH-Schlüssel (und Werkspasswort) fehlgeschlagen. Gib das Passwort ein, die Verbindung wird automatisch geprüft.',
        'ping_badpw': 'falsches Passwort oder Anmeldung verweigert',
        'pc_wait': '◌ %s\nverbinde…',
        'pc_needpw': '● %s\nPasswort nötig',
        'pc_pwbtn': 'Passwort eingeben…',
        'l_ping_auto': 'Automatische Verbindungsprüfung zu %s (%s)…',
        'l_ping_needpw': 'Verbindung zu %s: Passwort nötig (Schlüssel-Anmeldung fehlgeschlagen).',
        'l_mux_exit': 'Gemeinsame SSH-Verbindung zu %s geschlossen.',
        'auth_key': 'SSH-Schlüssel',
        'auth_pw': 'Passwort',
        'pc_title': 'Drucker',
        'pc_ok': '● %s\nonline',
        'pc_fail': '● %s\noffline',
        'pc_unk': '○ %s',
        'pc_key': '%s · SSH-Schlüssel',
        'pc_pw': '%s · Passwort',
        'pc_lock_on': 'Cloud-Schutz: an',
        'pc_lock_off': 'Cloud-Schutz: aus',
        'reboot_short': 'Neu starten…',
        'e_ascii': 'Nur englische Buchstaben (A–Z), Ziffern, Leerzeichen und - + . / ( ) _',
        'e_ascii_ch': 'Zeichen «%s» ist nicht erlaubt. Nur englische Buchstaben (A–Z), Ziffern, Leerzeichen und - + . / ( ) _',
        'e_name_long': 'Der Name ist länger als %d Zeichen.',
        'u_kb': 'KB',
        'u_mb': 'MB',
        'code_n': 'Code %d',
    },
    'es': {
        'app': '3MF -> impresora SparkX i7 (CFS)',
        'projects': 'Proyectos de Creality Print (.3mf)',
        'add': 'Añadir…',
        'remove': 'Quitar',
        'printer': 'Impresora',
        'user': 'Usuario:',
        'password': 'Contraseña (si no hay clave SSH):',
        'mh': 'materials.h (opcional):',
        'browse': 'Examinar…',
        'o_keep': 'No tocar los existentes (--keep)',
        'o_clean': 'Limpiar duplicados',
        'o_lock': 'Proteger el archivo de marcas contra la nube',
        'o_rmprint': 'Eliminar copias de impresión (ID 0000x)',
        'o_reboot': 'Reiniciar después',
        'o_hupd': 'Actualizar materials.h',
        'check': 'Comprobar',
        'apply': 'Subir a la impresora',
        'open_bk': 'Abrir carpeta de copias',
        'reboot_btn': 'Reiniciar impresora',
        'st_ready': 'Añade un .3mf y pulsa «Comprobar». Todavía no se cambia nada.',
        'bk_label': 'Carpeta de copias: %s',
        'tab_changes': 'Cambios',
        'tab_log': 'Registro',
        'tab_fil': 'Filamentos',
        'f_search': 'Buscar:',
        'f_noz': 'Boquilla:',
        'f_all_noz': 'Todas',
        'f_count': 'Mostrando %d de %d',
        'f_count_std': 'Mostrando %d de %d  (propios %d, estándar %d)',
        'f_std': 'Mostrar estándar',
        'f_scope_own': 'Solo materiales propios (ID 9xxxx).',
        'f_scope_std': 'Materiales propios (ID 9xxxx) y estándar Generic/Creality (gris).',
        'f_src_cache': 'Desde caché: leído de la impresora %s el %s. Pulsa «Actualizar desde la impresora» para volver a leer.',
        'bk_del': 'Eliminar todas las copias',
        'delete': 'Eliminar',
        'bk_none': 'Nada que eliminar: la carpeta\n%s\ncontiene %d copia(s) de este programa (la más reciente siempre se conserva).',
        'q_bk_del': 'Copias a eliminar: %d (%s) de la carpeta\n%s\n\nSe conserva la más reciente: %s (%s).\n\nSolo se eliminan carpetas de copias de este programa (nombre AAAAMMDD-HHMMSS): originales descargados de la impresora, archivos subidos (new), materials.h.orig, materials_h_lines.txt. Otros archivos de la carpeta y las copias *.bak-FECHA en la impresora y junto a materials.h no se tocan.\n\n¿Eliminar?',
        'r_bk_del': 'Eliminadas %d copia(s) (%s). Se conserva la más reciente: %s.',
        'l_backup': 'Originales guardados en %s',
        'f_refresh': 'Actualizar desde la impresora',
        'f_nodata': 'Sin datos: pulsa «Comprobar» o «Actualizar desde la impresora». Solo se muestran los materiales propios (ID 9xxxx).',
        'f_src_check': 'Origen: impresora %s, leído a las %s (al «Comprobar»).',
        'f_src_upload': 'Origen: impresora %s tras la subida, %s.',
        'f_src_refresh': 'Origen: impresora %s, leído a las %s (solo lectura).',
        'st_fil_reading': 'Leyendo archivos de la impresora (sin cambiar nada)…',
        'st_fil_done': 'Lista de filamentos actualizada: %d.',
        'c_id': 'ID',
        'c_brand': 'Marca',
        'c_name': 'Nombre',
        'c_type': 'Tipo',
        'c_noz': 'Boquilla',
        'c_temp': 'Boquilla °C (mín–máx)',
        'c_bed': 'Cama °C lisa/text.',
        'c_flow': 'Flujo',
        'c_pa': 'PA',
        'c_mvs': 'mm³/s',
        'c_h': 'materials.h',
        'c_menu': 'Menú',
        'h_mat': 'Material',
        'h_what': 'Acción',
        'h_detail': 'Detalles (antes -> después)',
        'sel_full': 'Fila seleccionada, texto completo',
        'h_hint': 'Líneas del sketch: pegar en materials.h (al final de MATS) y volver a flashear.',
        'copy': 'Copiar',
        'copied': 'Líneas de materials.h copiadas.',
        'theme': 'Tema:',
        'lang': 'Idioma:',
        'th_light': 'claro',
        'th_dark': 'oscuro',
        'bk_dir': 'Carpeta de copias:',
        'pick_bk': 'Carpeta de copias',
        'pick_3mf': 'Proyectos .3mf',
        'f_3mf': 'Proyecto 3MF',
        'f_all': 'Todos',
        'pick_h': 'materials.h del sketch',
        'w_add': 'añadir',
        'w_upd': 'reemplazar parámetros',
        'w_pc_del': 'copia de impresión: eliminar',
        'w_pc_keep': 'copia de impresión: conservar',
        'w_dup_clean': 'duplicado: limpiar',
        'w_dup': 'duplicado: encontrado',
        'noz_w': 'boquilla',
        'w_note': 'nota',
        'w_skip': 'sin cambios',
        'printer_files': '(archivos de la impresora)',
        'd_add': 'boquilla %s: tipo %s, %s °C, cama %s °C (plantilla %s)',
        'd_addv': 'añadida una entrada para la boquilla %s (copia de la entrada %s, %s °C, cama %s °C), ID sin cambios',
        'd_upd': 'boquilla %s: %d campos cambiados, ID sin cambios',
        'd_pc': 'añadido por la impresora al imprimir (marca %s); nuestros ID 9xxxx no se tocan',
        'd_hdup': 'materials.h: ID repetidos %s',
        'w_hren': 'materials.h: renombrar',
        'd_hren': '%s / "%s" -> %s / "%s" (la fila se queda en su sitio)',
        'st_checked': 'Comprobado: añadir %d, actualizar %d, duplicados %d, copias de impresión %d',
        'st_nochange': 'Comprobado: sin cambios.',
        'st_checking': 'Descargando y comprobando…',
        'st_err': 'Error.',
        'st_cancel': 'Cancelado, no se cambió nada en la impresora.',
        'st_upload': 'Subiendo…',
        'st_lock': 'Protegiendo…',
        'st_done': 'Hecho.',
        'st_rebooting': 'La impresora se está reiniciando…',
        'st_send_reboot': 'Enviando reinicio…',
        'yes': 'Sí',
        'no': 'No',
        'ok': 'Aceptar',
        'cancel': 'Cancelar',
        'e_no3mf': 'añade al menos un .3mf',
        'e_nofile': 'archivo no encontrado: %s',
        'e_noip': 'introduce la IP de la impresora',
        'e_unexp': 'Error inesperado, consulta el «Registro».\n\n%s',
        'e_open': 'No se pudo abrir la carpeta:\n%s\n%s',
        'e_bkdir': 'No se pudo crear la carpeta de copias:\n%s\n%s',
        'l_error': 'ERROR: %s',
        'l_download': 'Descargando archivos de la impresora (los originales nunca se cambian; al subir se guarda una copia en la carpeta de copias)',
        'l_uploaded': 'Subido. Copias en la impresora: *.bak-%s',
        'l_lock': 'Protección: %s',
        'lock_fail': 'NO CONFIRMADA',
        'l_reboot_sent': 'Orden de reinicio enviada.',
        'q_nochange_lock': 'Sin cambios.\n¿Comprobar/activar la protección del archivo de marcas?',
        'q_upload': '¿Subir a la impresora %s?\n\nAñadir: %d\nActualizar: %d\nDuplicados a limpiar: %d\nCopias de impresión a eliminar: %d\n\nLa impresora guarda una copia *.bak-%s,\noriginales en este ordenador: %s',
        'q_h_part': 'materials.h: añadir %d filas, %d fabricantes, renombrar %d.\nCopia: %s.bak-%s',
        'q_h_same': 'materials.h: sin cambios.',
        'q_nochange_h': 'Sin cambios en la impresora.\n\n¿Actualizar solo materials.h?\n%s',
        'e_h_changed': 'materials.h cambió después de la comprobación (%s). Pulsa «Comprobar» de nuevo. La impresora no se ha tocado.',
        'l_h_written': 'materials.h actualizado: %s (copia %s)',
        'r_h_written': 'materials.h actualizado (copia %s).',
        'r_h_same': 'materials.h sin cambios.',
        'r_h_err': 'materials.h NO escrito: %s',
        'r_uploaded': 'Archivos subidos a la impresora.',
        'r_lock_ok': 'La protección contra la nube funciona (LOCK_OK).',
        'r_lock_fail': 'ATENCIÓN: protección no confirmada, la nube puede sobrescribir las marcas.',
        'q_reboot_after': '%s\n\n¿Reiniciar la impresora ahora?\n¡NO durante una impresión!',
        'r_brands_hint': '\n\nLas marcas suelen aparecer al momento; si no, reinicia la impresora.',
        'q_reboot': '¿Reiniciar la impresora %s?\n\nNO reinicies durante una impresión: se cancelará.',
        'e_reboot': 'reinicio: ssh devolvió el código %d',
        'q_close': 'Hay una operación en curso con la impresora. ¿Cerrar de todos modos?',
        'app_short': '3MF → impresora',
        'nav_up': 'Subir 3MF',
        'nav_fil': 'Filamentos',
        'nav_mh': 'Arduino',
        'nav_bk': 'Copias',
        'nav_log': 'Registro',
        'nav_set': 'Ajustes',
        'up_sub': 'Tus filamentos de proyectos de Creality Print → base de datos y menú de marcas de la impresora',
        'c_proj': '1. Proyectos',
        'c_opts': '2. Qué hacer',
        'c_prev': '3. Vista previa',
        'pj_file': 'Archivo',
        'pj_dir': 'Carpeta',
        'pj_n': 'Filamentos',
        'dz_text': 'Suelta aquí los proyectos .3mf o pulsa «Añadir…»',
        'dz_text_nodnd': 'Pulsa «Añadir…» para elegir proyectos .3mf',
        'dz_sub': 'un proyecto de Creality Print con tus filamentos',
        'dz_hover': 'Suelta para añadir los proyectos .3mf',
        'pj_more': '⇩ puedes soltar más archivos .3mf aquí o en cualquier parte de la ventana',
        'dnd_added': 'Proyectos añadidos: %d.',
        'dnd_skipped': ' Omitidos: %d (no .3mf, inexistentes o ya en la lista).',
        'dnd_none': 'Nada que añadir: se necesitan archivos .3mf (los ya listados se omiten).',
        'l_dnd_off': 'Arrastrar y soltar no está disponible (%s): usa «Añadir…».',
        'pv_empty': 'Primero añade proyectos .3mf',
        'pv_ready': 'Pulsa «Comprobar»: aquí aparecerán los cambios para la impresora.\nLa comprobación solo descarga los archivos de la impresora, no cambia nada.',
        'pv_sum': 'añadir %d · actualizar %d · duplicados %d · sin cambios %d',
        'pv_stale_tag': 'desactualizado',
        'pv_stale': '⚠  Cambiado después de la comprobación: %s. La lista de abajo puede ser inexacta: pulsa «Comprobar» de nuevo.',
        'ch_proj': 'proyectos',
        'ch_h': 'ruta de materials.h',
        'ch_printer': 'impresora',
        'hint_add': 'ⓘ  Primero añade proyectos .3mf',
        'hint_check': 'ⓘ  Primero pulsa «Comprobar»',
        'hint_ok': 'antes de subir se guarda una copia',
        'cs_ok': '✓ Comprobado a las %s: listo para subir',
        'cs_stale': 'la comprobación de las %s está desactualizada',
        'cs_nochange': '✓ Comprobado a las %s: la impresora coincide con los proyectos',
        'cs_reread': '✓ Subido a las %s, releído: sin cambios',
        'hint_nochange': 'ⓘ  Nada que subir',
        'st_reread': 'Subido. Releyendo la impresora…',
        'l_reread': 'Releyendo la impresora tras la subida (filamentos, materials.h, vista previa)…',
        'r_reread_same': 'Impresora releída: coincide con los proyectos, sin cambios.',
        'r_reread_left': 'Impresora releída: quedan cambios (añadir %d, actualizar %d); ver la vista previa.',
        'r_reread_fail': 'No se pudo releer la impresora: %s',
        'pc_reboot': '◌ %s\nreiniciando…',
        'ping_reboot': 'la impresora se está reiniciando: la conexión se comprobará automáticamente',
        'l_back_online': 'La impresora %s vuelve a estar en línea.',
        'l_reboot_wait_end': 'La impresora %s no respondió en %d s tras el reinicio.',
        'cs_done': '✓ Subido a las %s',
        'e_need_check': 'Primero pulsa «Comprobar»: «Subir a la impresora» solo funciona tras una comprobación reciente.',
        'fil_title': 'Filamentos en la impresora',
        'mh_sub': 'Materiales, fabricantes y colores para la estación de etiquetas (sketch de Arduino)',
        'mh_file': 'Archivo',
        'mh_fw': 'Firmware',
        'fw_nano': 'Arduino Nano · 30 720 B',
        'mh_nopath': 'sin ruta: elige el materials.h del sketch de esta versión con «Elegir…» (opcional)',
        'mh_pick': 'Elegir…',
        'mh_reset': 'Restablecer',
        'mh_badge': '✓ predeterminado · sketch incluido',
        'mh_badge_custom': 'ruta personalizada',
        'mh_info': 'archivo encontrado · %d fabricantes, %d materiales, %d colores · modificado %s',
        'fl_line': 'Flash (%s): ~%s / %s B (%s)',
        'fl_nano_over': '⚠ Supera el límite de la Nano estándar de %s B: acorta la lista.',
        'fl_nano_near': '⚠ Cerca del límite de la Nano estándar de %s B (quedan ~%s B): mejor no añadir más.',
        'fl_left': 'quedan ~%s B',
        'fl_over_by': '~%s B de más',
        'mh_info_none': 'archivo no encontrado',
        'mh_info_bad': 'el archivo no se puede leer como materials.h',
        'mh_tab_upd': 'Actualizaciones de materiales',
        'mh_tab_col': 'Colores del firmware (%d)',
        'l_sync_synced': 'Sketch hermano actualizado igual: %s (copia %s)',
        'l_sync_same': 'El sketch hermano ya es idéntico: %s',
        'l_sync_diverged': 'ATENCIÓN: %s difiere del materials.h principal y NO se sobrescribió. Compara los archivos y copia los cambios a mano.',
        'l_sync_error': 'Sketch hermano %s no actualizado: %s',
        'w_sync_div': 'El materials.h principal se guardó. Pero estos archivos de sketches hermanos eran distintos y NO se cambiaron:\n\n%s\n\nCompáralos y copia los cambios a mano.',
        'ch_hfile': 'archivo materials.h (colores)',
        'col_add': '+ Añadir color…',
        'col_del': 'Eliminar seleccionado',
        'col_undo': 'Revertir',
        'col_save': 'Guardar en materials.h',
        'col_save_yes': 'Guardar',
        'col_cnt': '%d → %d colores · %s',
        'col_dnd': '⋮⋮ Arrastra los colores con el ratón para fijar su orden.',
        'col_moved': 'orden cambiado',
        'col_order_same': 'sin cambios',
        'col_order_new': 'nuevo (arrastrar y soltar)',
        'col_hint': 'Mismo orden que en la pantalla de la estación: una fila = una página de la tira (de 7 en 7). Selecciona un color → ✕ o «Eliminar seleccionado»; «↶ restaurar» lo deshace. Verde = nuevo. Solo se escribe con «Guardar en materials.h».',
        'col_nonames': 'Este materials.h no tiene COLOR_NAMES: los nombres no se guardan, solo se muestra el color.',
        'col_nopath': 'No hay ruta de materials.h: elige el archivo arriba.',
        'col_nofile': 'Archivo no encontrado: %s',
        'col_err': 'Colores no leídos: %s',
        'col_restore': '↶ restaurar',
        'col_plus': '+%d (%s)',
        'col_minus': '−%d (%s)',
        'col_unsaved': 'Sin guardar: %s',
        'col_clean': 'Sin cambios',
        'st_col_added': 'Color %s añadido a la lista: guarda en materials.h al terminar.',
        'st_col_moved': 'Color %s movido a la posición %d: guarda en materials.h al terminar.',
        'st_col_reverted': 'Cambios de color revertidos, lista releída del archivo.',
        'st_col_saved': 'Colores guardados: %d, copia %s',
        'l_col_saved': 'Colores escritos en %s: +%d, −%d, total %d. Copia: %s',
        'l_col_dropped': 'Ruta de materials.h cambiada: se descartaron los cambios de color sin guardar de %s.',
        'e_col_changed': '%s cambió después de leerlo. Pulsa «Revertir» para releerlo y repite los cambios.',
        'q_col_save': '¿Guardar los colores en materials.h?\n\nColores: %d → %d\nAñadir: %s\nEliminar: %s\nOrden: %s\n\nArchivo: %s\nCopia: %s.bak-%s (junto al archivo)\n\nSolo se reescriben COLORS[] y COLOR_NAMES[]; todo lo demás (fabricantes, materiales, finales de línea) se mantiene. Después flashea el sketch en la estación.',
        'q_close_col': 'Hay cambios de color sin guardar. ¿Cerrar sin guardar?',
        'cd_title': 'Añadir color',
        'cd_presets': 'Predefinidos',
        'cd_system': 'Paleta del sistema…',
        'cd_name': 'Nombre',
        'cd_add': 'Añadir',
        'cd_namehint': 'letras inglesas A–Z, cifras, espacio y - + . / ( ) _, hasta 12 caracteres (%d/12)\npuede quedar vacío: la pantalla mostrará «Custom» y #hex',
        'cd_nonames': 'este materials.h no admite nombres (no hay COLOR_NAMES)',
        'cd_screen': 'En la pantalla de la estación (ST7789, RGB565 → %s)',
        'cd_colno': 'color %d/%d',
        'cd_first': '✓ primer color de la lista',
        'cd_dup': '⚠ este color ya existe: %s; no hace falta añadirlo',
        'cd_close': '⚠ muy parecido a %s; difícil de distinguir en pantalla',
        'cd_new': '✓ aún no está en la lista (el más cercano: %s)',
        'cd_pos': 'va al final de la lista (n.º %d); se escribe con «Guardar en materials.h»',
        'o_hupd2': 'Actualizar junto con la subida a la impresora (copia .bak-FECHA junto al archivo)',
        'mh_st_nocheck': 'Aún sin comprobar',
        'mh_st_nocheck2': 'Pulsa «Comprobar» en la página «Subir 3MF»: aquí aparecerán las líneas del sketch.',
        'mh_st_behind': '⚠  Por detrás de la impresora: añadir %d filas, %d fabricantes, renombrar %d',
        'mh_st_same': '✓ Coincide con la impresora',
        'mh_st_nofile': 'Ningún archivo seleccionado',
        'mh_st_nofile2': 'Abajo están las líneas que le faltan a materials.h respecto a la impresora (comprobado con la copia del sketch del programa).',
        'mh_st_file': 'Archivo: %s',
        'mh_st_stale': ' La comprobación está desactualizada: pulsa «Comprobar» de nuevo.',
        'mh_st_written': '✓ materials.h actualizado (copia %s)',
        'mh_lines': 'Líneas del sketch',
        'mh_update': 'Actualizar archivo',
        'mh_hint_path': 'escribe los cambios en materials.h; al lado se guarda una copia materials.h.bak-FECHA',
        'mh_hint_nopath': 'ⓘ  Sin ruta: pulsa «Copiar» y pega las líneas en tu materials.h a mano',
        'mh_hint_same': 'no hay nada que cambiar en el archivo',
        'mh_hint_check': 'ⓘ  Primero pulsa «Comprobar» en la página «Subir 3MF»',
        'q_h_only': '¿Actualizar materials.h? La impresora no cambia.\n\n%s',
        'bk_sub': 'Antes de cada subida se guarda una copia de los archivos de la impresora (comprobar no hace copias)',
        'bk_copies': 'Copias',
        'bk_info': '%d · %s · la más reciente %s',
        'bk_info0': 'aún no hay copias',
        'bk_when': 'Cuándo',
        'bk_name': 'Carpeta',
        'bk_what': 'Contenido',
        'bk_size': 'Tamaño',
        'log_sub': 'Todo lo que el programa hizo con la impresora y los archivos',
        'clear': 'Borrar',
        'log_copied': 'Registro copiado.',
        'set_sub': 'Conexión con la impresora y apariencia',
        's_ip': 'Dirección IP',
        's_user': 'Usuario',
        's_pw': 'Contraseña (si no hay clave SSH)',
        's_pw_hint': 'la contraseña no se guarda; campo vacío: solo clave SSH',
        'ping': 'Probar conexión',
        'reboot_btn2': 'Reiniciar impresora…',
        's_view': 'Apariencia',
        's_theme': 'Tema',
        's_lang': 'Idioma',
        's_note': 'Las opciones de subida están en la página «Subir 3MF», la ruta de materials.h en «Arduino» y la carpeta de copias en «Copias».',
        'st_pinging': 'Probando la conexión con la impresora…',
        'ping_ok': '● conectada (%s), base de materiales encontrada',
        'ping_ok_nodb': '● conectada (%s), pero no se encontró la base de materiales',
        'ping_fail': '✖ sin conexión: %s',
        'ping_none': 'conexión aún no probada',
        'ping_wait': 'Conectando… (%s)',
        'ping_needpw': 'se necesita contraseña: falló el acceso con la clave SSH (y la contraseña de fábrica). Introduce la contraseña y la conexión se comprobará sola.',
        'ping_badpw': 'contraseña incorrecta o acceso denegado',
        'pc_wait': '◌ %s\nconectando…',
        'pc_needpw': '● %s\nse necesita contraseña',
        'pc_pwbtn': 'Introducir contraseña…',
        'l_ping_auto': 'Comprobación automática de la conexión con %s (%s)…',
        'l_ping_needpw': 'Conexión con %s: se necesita contraseña (falló el acceso con clave).',
        'l_mux_exit': 'Conexión SSH compartida con %s cerrada.',
        'auth_key': 'clave SSH',
        'auth_pw': 'contraseña',
        'pc_title': 'Impresora',
        'pc_ok': '● %s\nen línea',
        'pc_fail': '● %s\nsin conexión',
        'pc_unk': '○ %s',
        'pc_key': '%s · clave SSH',
        'pc_pw': '%s · contraseña',
        'pc_lock_on': 'protección de nube: activada',
        'pc_lock_off': 'protección de nube: desactivada',
        'reboot_short': 'Reiniciar…',
        'e_ascii': 'Solo letras inglesas (A–Z), cifras, espacio y - + . / ( ) _',
        'e_ascii_ch': 'El carácter «%s» no está permitido. Solo letras inglesas (A–Z), cifras, espacio y - + . / ( ) _',
        'e_name_long': 'El nombre tiene más de %d caracteres.',
        'u_kb': 'KB',
        'u_mb': 'MB',
        'code_n': 'código %d',
    },
    'fr': {
        'app': '3MF -> imprimante SparkX i7 (CFS)',
        'projects': 'Projets Creality Print (.3mf)',
        'add': 'Ajouter…',
        'remove': 'Retirer',
        'printer': 'Imprimante',
        'user': 'Utilisateur :',
        'password': 'Mot de passe (sans clé SSH) :',
        'mh': 'materials.h (facultatif) :',
        'browse': 'Parcourir…',
        'o_keep': "Ne pas toucher l'existant (--keep)",
        'o_clean': 'Nettoyer les doublons',
        'o_lock': 'Protéger le fichier des marques contre le cloud',
        'o_rmprint': "Supprimer les copies d'impression (ID 0000x)",
        'o_reboot': 'Redémarrer ensuite',
        'o_hupd': 'Mettre à jour materials.h',
        'check': 'Vérifier',
        'apply': "Envoyer à l'imprimante",
        'open_bk': 'Ouvrir le dossier des copies',
        'reboot_btn': "Redémarrer l'imprimante",
        'st_ready': "Ajoute un .3mf et clique sur « Vérifier ». Rien n'est encore modifié.",
        'bk_label': 'Dossier des copies : %s',
        'tab_changes': 'Modifications',
        'tab_log': 'Journal',
        'tab_fil': 'Filaments',
        'f_search': 'Recherche :',
        'f_noz': 'Buse :',
        'f_all_noz': 'Toutes',
        'f_count': '%d affichés sur %d',
        'f_count_std': '%d affichés sur %d  (perso %d, standard %d)',
        'f_std': 'Afficher les standards',
        'f_scope_own': 'Matériaux perso uniquement (ID 9xxxx).',
        'f_scope_std': 'Matériaux perso (ID 9xxxx) et standards Generic/Creality (gris).',
        'f_src_cache': "Depuis le cache : lu sur l'imprimante %s le %s. Clique sur « Actualiser depuis l'imprimante » pour relire.",
        'bk_del': 'Supprimer toutes les copies',
        'delete': 'Supprimer',
        'bk_none': 'Rien à supprimer : le dossier\n%s\ncontient %d copie(s) de ce programme (la plus récente est toujours conservée).',
        'q_bk_del': "Copies à supprimer : %d (%s) du dossier\n%s\n\nLa plus récente est conservée : %s (%s).\n\nSeuls les dossiers de copies de ce programme sont supprimés (nom AAAAMMJJ-HHMMSS) : originaux téléchargés de l'imprimante, fichiers envoyés (new), materials.h.orig, materials_h_lines.txt. Les autres fichiers du dossier et les copies *.bak-DATE sur l'imprimante et à côté de materials.h ne sont pas touchés.\n\nSupprimer ?",
        'r_bk_del': '%d copie(s) supprimée(s) (%s). Conservée : la plus récente, %s.',
        'l_backup': 'Originaux enregistrés dans %s',
        'f_refresh': "Actualiser depuis l'imprimante",
        'f_nodata': "Aucune donnée : clique sur « Vérifier » ou « Actualiser depuis l'imprimante ». Seuls tes matériaux perso (ID 9xxxx) sont affichés.",
        'f_src_check': 'Source : imprimante %s, lue à %s (lors de « Vérifier »).',
        'f_src_upload': "Source : imprimante %s après l'envoi, %s.",
        'f_src_refresh': 'Source : imprimante %s, lue à %s (lecture seule).',
        'st_fil_reading': "Lecture des fichiers de l'imprimante (sans rien modifier)…",
        'st_fil_done': 'Liste des filaments mise à jour : %d.',
        'c_id': 'ID',
        'c_brand': 'Marque',
        'c_name': 'Nom',
        'c_type': 'Type',
        'c_noz': 'Buse',
        'c_temp': 'Buse °C (min–max)',
        'c_bed': 'Plateau °C lisse/text.',
        'c_flow': 'Débit',
        'c_pa': 'PA',
        'c_mvs': 'mm³/s',
        'c_h': 'materials.h',
        'c_menu': 'Menu',
        'h_mat': 'Matériau',
        'h_what': 'Action',
        'h_detail': 'Détails (ancien -> nouveau)',
        'sel_full': 'Ligne sélectionnée, texte complet',
        'h_hint': 'Lignes du sketch : à coller dans materials.h (fin de MATS), puis reflasher.',
        'copy': 'Copier',
        'copied': 'Lignes de materials.h copiées.',
        'theme': 'Thème :',
        'lang': 'Langue :',
        'th_light': 'clair',
        'th_dark': 'sombre',
        'bk_dir': 'Dossier des copies :',
        'pick_bk': 'Dossier des copies',
        'pick_3mf': 'Projets .3mf',
        'f_3mf': 'Projet 3MF',
        'f_all': 'Tous',
        'pick_h': 'materials.h du sketch',
        'w_add': 'ajouter',
        'w_upd': 'remplacer les paramètres',
        'w_pc_del': "copie d'impression : supprimer",
        'w_pc_keep': "copie d'impression : garder",
        'w_dup_clean': 'doublon : nettoyer',
        'w_dup': 'doublon : trouvé',
        'noz_w': 'buse',
        'w_note': 'remarque',
        'w_skip': 'inchangé',
        'printer_files': "(fichiers de l'imprimante)",
        'd_add': 'buse %s : type %s, %s °C, plateau %s °C (modèle %s)',
        'd_addv': "entrée ajoutée pour la buse %s (copie de l'entrée %s, %s °C, plateau %s °C), ID inchangé",
        'd_upd': 'buse %s : %d champs modifiés, ID inchangé',
        'd_pc': "ajouté par l'imprimante pendant l'impression (marque %s) ; nos ID 9xxxx ne sont pas touchés",
        'd_hdup': 'materials.h : ID en double %s',
        'w_hren': 'materials.h : renommer',
        'd_hren': '%s / "%s" -> %s / "%s" (la ligne reste à sa place)',
        'st_checked': "Vérifié : ajouter %d, mettre à jour %d, doublons %d, copies d'impression %d",
        'st_nochange': 'Vérifié : aucune modification.',
        'st_checking': 'Téléchargement et vérification…',
        'st_err': 'Erreur.',
        'st_cancel': "Annulé, rien n'a été modifié sur l'imprimante.",
        'st_upload': 'Envoi…',
        'st_lock': 'Protection…',
        'st_done': 'Terminé.',
        'st_rebooting': "L'imprimante redémarre…",
        'st_send_reboot': 'Envoi du redémarrage…',
        'yes': 'Oui',
        'no': 'Non',
        'ok': 'OK',
        'cancel': 'Annuler',
        'e_no3mf': 'ajoute au moins un .3mf',
        'e_nofile': 'fichier introuvable : %s',
        'e_noip': "saisis l'IP de l'imprimante",
        'e_unexp': 'Erreur inattendue, voir le « Journal ».\n\n%s',
        'e_open': "Impossible d'ouvrir le dossier :\n%s\n%s",
        'e_bkdir': 'Impossible de créer le dossier des copies :\n%s\n%s',
        'l_error': 'ERREUR : %s',
        'l_download': "Téléchargement des fichiers de l'imprimante (les originaux ne sont jamais modifiés ; une copie est enregistrée dans le dossier des copies lors de l'envoi)",
        'l_uploaded': "Envoyé. Copies sur l'imprimante : *.bak-%s",
        'l_lock': 'Protection : %s',
        'lock_fail': 'NON CONFIRMÉE',
        'l_reboot_sent': 'Commande de redémarrage envoyée.',
        'q_nochange_lock': 'Aucune modification.\nVérifier/activer la protection du fichier des marques ?',
        'q_upload': "Envoyer à l'imprimante %s ?\n\nAjouter : %d\nMettre à jour : %d\nDoublons à nettoyer : %d\nCopies d'impression à supprimer : %d\n\nL'imprimante garde une copie *.bak-%s,\noriginaux sur cet ordinateur : %s",
        'q_h_part': 'materials.h : ajouter %d lignes, %d fabricants, renommer %d.\nCopie : %s.bak-%s',
        'q_h_same': 'materials.h : aucune modification.',
        'q_nochange_h': "Aucune modification sur l'imprimante.\n\nMettre à jour uniquement materials.h ?\n%s",
        'e_h_changed': "materials.h a changé après la vérification (%s). Clique de nouveau sur « Vérifier ». L'imprimante n'a pas été touchée.",
        'l_h_written': 'materials.h mis à jour : %s (copie %s)',
        'r_h_written': 'materials.h mis à jour (copie %s).',
        'r_h_same': 'materials.h inchangé.',
        'r_h_err': 'materials.h NON écrit : %s',
        'r_uploaded': "Fichiers envoyés à l'imprimante.",
        'r_lock_ok': 'La protection contre le cloud fonctionne (LOCK_OK).',
        'r_lock_fail': 'ATTENTION : protection non confirmée, le cloud peut écraser les marques.',
        'q_reboot_after': "%s\n\nRedémarrer l'imprimante maintenant ?\nPAS pendant une impression !",
        'r_brands_hint': "\n\nLes marques apparaissent en général tout de suite ; sinon, redémarre l'imprimante.",
        'q_reboot': "Redémarrer l'imprimante %s ?\n\nNe redémarre PAS pendant une impression : elle serait interrompue.",
        'e_reboot': 'redémarrage : ssh a renvoyé le code %d',
        'q_close': "Une opération sur l'imprimante est en cours. Fermer quand même ?",
        'app_short': '3MF → imprimante',
        'nav_up': 'Envoyer 3MF',
        'nav_fil': 'Filaments',
        'nav_mh': 'Arduino',
        'nav_bk': 'Copies',
        'nav_log': 'Journal',
        'nav_set': 'Paramètres',
        'up_sub': "Tes filaments des projets Creality Print → base de données et menu des marques de l'imprimante",
        'c_proj': '1. Projets',
        'c_opts': '2. Que faire',
        'c_prev': '3. Aperçu',
        'pj_file': 'Fichier',
        'pj_dir': 'Dossier',
        'pj_n': 'Filaments',
        'dz_text': 'Dépose les projets .3mf ici ou clique sur « Ajouter… »',
        'dz_text_nodnd': 'Clique sur « Ajouter… » pour choisir des projets .3mf',
        'dz_sub': 'un projet Creality Print avec tes filaments',
        'dz_hover': 'Relâche pour ajouter les projets .3mf',
        'pj_more': "⇩ tu peux déposer d'autres .3mf ici ou n'importe où dans la fenêtre",
        'dnd_added': 'Projets ajoutés : %d.',
        'dnd_skipped': ' Ignorés : %d (pas .3mf, introuvables ou déjà listés).',
        'dnd_none': 'Rien à ajouter : il faut des fichiers .3mf (ceux déjà listés sont ignorés).',
        'l_dnd_off': "Le glisser-déposer n'est pas disponible (%s) : utilise « Ajouter… ».",
        'pv_empty': "Ajoute d'abord des projets .3mf",
        'pv_ready': "Clique sur « Vérifier » : les modifications pour l'imprimante apparaîtront ici.\nLa vérification ne fait que télécharger les fichiers de l'imprimante, rien n'est modifié.",
        'pv_sum': 'ajouter %d · mettre à jour %d · doublons %d · inchangés %d',
        'pv_stale_tag': 'obsolète',
        'pv_stale': '⚠  Modifié après la vérification : %s. La liste ci-dessous peut être inexacte : clique de nouveau sur « Vérifier ».',
        'ch_proj': 'projets',
        'ch_h': 'chemin de materials.h',
        'ch_printer': 'imprimante',
        'hint_add': "ⓘ  Ajoute d'abord des projets .3mf",
        'hint_check': "ⓘ  Clique d'abord sur « Vérifier »",
        'hint_ok': "une copie est enregistrée avant l'envoi",
        'cs_ok': '✓ Vérifié à %s : prêt à envoyer',
        'cs_stale': 'la vérification de %s est obsolète',
        'cs_nochange': "✓ Vérifié à %s : l'imprimante correspond aux projets",
        'cs_reread': '✓ Envoyé à %s, relu : aucune modification',
        'hint_nochange': 'ⓘ  Rien à envoyer',
        'st_reread': "Envoyé. Relecture de l'imprimante…",
        'l_reread': "Relecture de l'imprimante après l'envoi (filaments, materials.h, aperçu)…",
        'r_reread_same': 'Imprimante relue : correspond aux projets, aucune modification.',
        'r_reread_left': "Imprimante relue : il reste des modifications (ajouter %d, mettre à jour %d), voir l'aperçu.",
        'r_reread_fail': "Impossible de relire l'imprimante : %s",
        'pc_reboot': '◌ %s\nredémarrage…',
        'ping_reboot': "l'imprimante redémarre : la connexion sera vérifiée automatiquement",
        'l_back_online': "L'imprimante %s est de nouveau en ligne.",
        'l_reboot_wait_end': "L'imprimante %s n'a pas répondu dans les %d s après le redémarrage.",
        'cs_done': '✓ Envoyé à %s',
        'e_need_check': "Clique d'abord sur « Vérifier » : « Envoyer à l'imprimante » ne fonctionne qu'après une vérification récente.",
        'fil_title': "Filaments sur l'imprimante",
        'mh_sub': "Matériaux, fabricants et couleurs pour la station d'étiquettes (sketch Arduino)",
        'mh_file': 'Fichier',
        'mh_fw': 'Firmware',
        'fw_nano': 'Arduino Nano · 30 720 o',
        'mh_nopath': 'pas de chemin : choisis le materials.h du sketch de cette version avec « Choisir… » (facultatif)',
        'mh_pick': 'Choisir…',
        'mh_reset': 'Réinitialiser',
        'mh_badge': '✓ par défaut · sketch fourni',
        'mh_badge_custom': 'chemin personnalisé',
        'mh_info': 'fichier trouvé · %d fabricants, %d matériaux, %d couleurs · modifié %s',
        'fl_line': 'Flash (%s) : ~%s / %s o (%s)',
        'fl_nano_over': '⚠ Dépasse la limite de la Nano standard de %s o : raccourcis la liste.',
        'fl_nano_near': '⚠ Proche de la limite de la Nano standard de %s o (reste ~%s o) : mieux vaut ne rien ajouter.',
        'fl_left': '~%s o restants',
        'fl_over_by': '~%s o en trop',
        'mh_info_none': 'fichier introuvable',
        'mh_info_bad': 'le fichier ne peut pas être lu comme materials.h',
        'mh_tab_upd': 'Mises à jour des matériaux',
        'mh_tab_col': 'Couleurs du firmware (%d)',
        'l_sync_synced': 'Sketch jumeau mis à jour de la même façon : %s (copie %s)',
        'l_sync_same': 'Le sketch jumeau est déjà identique : %s',
        'l_sync_diverged': "ATTENTION : %s diffère du materials.h principal et n'a PAS été écrasé. Compare les fichiers et reporte les modifications à la main.",
        'l_sync_error': 'Sketch jumeau %s non mis à jour : %s',
        'w_sync_div': "Le materials.h principal a été enregistré. Mais ces fichiers des sketches jumeaux en différaient et n'ont PAS été modifiés :\n\n%s\n\nCompare-les et reporte les modifications à la main.",
        'ch_hfile': 'fichier materials.h (couleurs)',
        'col_add': '+ Ajouter une couleur…',
        'col_del': 'Supprimer la sélection',
        'col_undo': 'Rétablir',
        'col_save': 'Enregistrer dans materials.h',
        'col_save_yes': 'Enregistrer',
        'col_cnt': '%d → %d couleurs · %s',
        'col_dnd': '⋮⋮ Fais glisser les couleurs à la souris pour définir leur ordre.',
        'col_moved': 'ordre modifié',
        'col_order_same': 'inchangé',
        'col_order_new': 'nouveau (glisser-déposer)',
        'col_hint': "Même ordre que sur l'écran de la station : une ligne = une page du bandeau (7 par page). Sélectionne une couleur → ✕ ou « Supprimer la sélection » ; « ↶ restaurer » annule. Vert = nouveau. Écrit seulement avec « Enregistrer dans materials.h ».",
        'col_nonames': "Ce materials.h n'a pas de COLOR_NAMES : les noms ne sont pas stockés, seule la couleur est affichée.",
        'col_nopath': 'Pas de chemin materials.h : choisis le fichier ci-dessus.',
        'col_nofile': 'Fichier introuvable : %s',
        'col_err': 'Couleurs non lues : %s',
        'col_restore': '↶ restaurer',
        'col_plus': '+%d (%s)',
        'col_minus': '−%d (%s)',
        'col_unsaved': 'Non enregistré : %s',
        'col_clean': 'Aucune modification',
        'st_col_added': 'Couleur %s ajoutée à la liste : enregistre dans materials.h à la fin.',
        'st_col_moved': 'Couleur %s déplacée en position %d : enregistre dans materials.h à la fin.',
        'st_col_reverted': 'Modifications de couleurs annulées, liste relue depuis le fichier.',
        'st_col_saved': 'Couleurs enregistrées : %d, copie %s',
        'l_col_saved': 'Couleurs écrites dans %s : +%d, −%d, total %d. Copie : %s',
        'l_col_dropped': 'Chemin de materials.h modifié : modifications de couleurs non enregistrées pour %s abandonnées.',
        'e_col_changed': '%s a changé après sa lecture. Clique sur « Rétablir » pour le relire et refais les modifications.',
        'q_col_save': 'Enregistrer les couleurs dans materials.h ?\n\nCouleurs : %d → %d\nAjouter : %s\nSupprimer : %s\nOrdre : %s\n\nFichier : %s\nCopie : %s.bak-%s (à côté du fichier)\n\nSeuls COLORS[] et COLOR_NAMES[] sont réécrits, tout le reste (fabricants, matériaux, fins de ligne) est conservé. Flashe ensuite le sketch sur la station.',
        'q_close_col': 'Il y a des modifications de couleurs non enregistrées. Fermer sans enregistrer ?',
        'cd_title': 'Ajouter une couleur',
        'cd_presets': 'Prédéfinies',
        'cd_system': 'Palette système…',
        'cd_name': 'Nom',
        'cd_add': 'Ajouter',
        'cd_namehint': "lettres anglaises A–Z, chiffres, espace et - + . / ( ) _, 12 caractères max. (%d/12)\npeut rester vide : l'écran affichera « Custom » et #hex",
        'cd_nonames': 'ce materials.h ne gère pas les noms (pas de COLOR_NAMES)',
        'cd_screen': "Sur l'écran de la station (ST7789, RGB565 → %s)",
        'cd_colno': 'couleur %d/%d',
        'cd_first': '✓ première couleur de la liste',
        'cd_dup': "⚠ cette couleur existe déjà : %s, inutile de l'ajouter",
        'cd_close': "⚠ très proche de %s, difficile à distinguer à l'écran",
        'cd_new': '✓ pas encore dans la liste (la plus proche : %s)',
        'cd_pos': 'va à la fin de la liste (n° %d) ; écrite avec « Enregistrer dans materials.h »',
        'o_hupd2': "Mettre à jour en même temps que l'envoi (copie .bak-DATE à côté du fichier)",
        'mh_st_nocheck': 'Pas encore vérifié',
        'mh_st_nocheck2': 'Clique sur « Vérifier » dans la page « Envoyer 3MF » : les lignes du sketch apparaîtront ici.',
        'mh_st_behind': "⚠  En retard sur l'imprimante : ajouter %d lignes, %d fabricants, renommer %d",
        'mh_st_same': "✓ Correspond à l'imprimante",
        'mh_st_nofile': 'Aucun fichier choisi',
        'mh_st_nofile2': "Ci-dessous, les lignes qui manquent à materials.h par rapport à l'imprimante (vérifié avec la copie du sketch du programme).",
        'mh_st_file': 'Fichier : %s',
        'mh_st_stale': ' La vérification est obsolète : clique de nouveau sur « Vérifier ».',
        'mh_st_written': '✓ materials.h mis à jour (copie %s)',
        'mh_lines': 'Lignes du sketch',
        'mh_update': 'Mettre à jour le fichier',
        'mh_hint_path': 'écrit les modifications dans materials.h ; une copie materials.h.bak-DATE est gardée à côté',
        'mh_hint_nopath': 'ⓘ  Pas de chemin : clique sur « Copier » et colle les lignes dans ton materials.h à la main',
        'mh_hint_same': 'rien à modifier dans le fichier',
        'mh_hint_check': "ⓘ  Clique d'abord sur « Vérifier » dans la page « Envoyer 3MF »",
        'q_h_only': "Mettre à jour materials.h ? L'imprimante n'est pas modifiée.\n\n%s",
        'bk_sub': "Une copie des fichiers de l'imprimante est enregistrée avant chaque envoi (la vérification n'en fait pas)",
        'bk_copies': 'Copies',
        'bk_info': '%d · %s · la plus récente %s',
        'bk_info0': "aucune copie pour l'instant",
        'bk_when': 'Quand',
        'bk_name': 'Dossier',
        'bk_what': 'Contenu',
        'bk_size': 'Taille',
        'log_sub': "Tout ce que le programme a fait avec l'imprimante et les fichiers",
        'clear': 'Effacer',
        'log_copied': 'Journal copié.',
        'set_sub': "Connexion à l'imprimante et apparence",
        's_ip': 'Adresse IP',
        's_user': 'Utilisateur',
        's_pw': 'Mot de passe (sans clé SSH)',
        's_pw_hint': "le mot de passe n'est pas enregistré ; champ vide : clé SSH uniquement",
        'ping': 'Tester la connexion',
        'reboot_btn2': "Redémarrer l'imprimante…",
        's_view': 'Apparence',
        's_theme': 'Thème',
        's_lang': 'Langue',
        's_note': "Les options d'envoi sont sur la page « Envoyer 3MF », le chemin de materials.h dans « Arduino », le dossier des copies dans « Copies ».",
        'st_pinging': "Test de la connexion à l'imprimante…",
        'ping_ok': '● connectée (%s), base de matériaux trouvée',
        'ping_ok_nodb': '● connectée (%s), mais la base de matériaux est introuvable',
        'ping_fail': '✖ pas de connexion : %s',
        'ping_none': 'connexion pas encore testée',
        'ping_wait': 'Connexion… (%s)',
        'ping_needpw': "mot de passe requis : la connexion par clé SSH (et mot de passe d'usine) a échoué. Saisis le mot de passe, la connexion sera vérifiée automatiquement.",
        'ping_badpw': 'mot de passe incorrect ou connexion refusée',
        'pc_wait': '◌ %s\nconnexion…',
        'pc_needpw': '● %s\nmot de passe requis',
        'pc_pwbtn': 'Saisir le mot de passe…',
        'l_ping_auto': 'Vérification automatique de la connexion à %s (%s)…',
        'l_ping_needpw': 'Connexion à %s : mot de passe requis (connexion par clé échouée).',
        'l_mux_exit': 'Connexion SSH partagée avec %s fermée.',
        'auth_key': 'clé SSH',
        'auth_pw': 'mot de passe',
        'pc_title': 'Imprimante',
        'pc_ok': '● %s\nen ligne',
        'pc_fail': '● %s\nhors ligne',
        'pc_unk': '○ %s',
        'pc_key': '%s · clé SSH',
        'pc_pw': '%s · mot de passe',
        'pc_lock_on': 'protection cloud : activée',
        'pc_lock_off': 'protection cloud : désactivée',
        'reboot_short': 'Redémarrer…',
        'e_ascii': 'Uniquement lettres anglaises (A–Z), chiffres, espace et - + . / ( ) _',
        'e_ascii_ch': "Le caractère « %s » n'est pas autorisé. Uniquement lettres anglaises (A–Z), chiffres, espace et - + . / ( ) _",
        'e_name_long': 'Le nom dépasse %d caractères.',
        'u_kb': 'Ko',
        'u_mb': 'Mo',
        'code_n': 'code %d',
    },
    'pt': {
        'app': '3MF -> impressora SparkX i7 (CFS)',
        'projects': 'Projetos do Creality Print (.3mf)',
        'add': 'Adicionar…',
        'remove': 'Remover',
        'printer': 'Impressora',
        'user': 'Usuário:',
        'password': 'Senha (se não houver chave SSH):',
        'mh': 'materials.h (opcional):',
        'browse': 'Procurar…',
        'o_keep': 'Não mexer nos existentes (--keep)',
        'o_clean': 'Limpar duplicados',
        'o_lock': 'Proteger o arquivo de marcas contra a nuvem',
        'o_rmprint': 'Remover cópias de impressão (ID 0000x)',
        'o_reboot': 'Reiniciar depois',
        'o_hupd': 'Atualizar materials.h',
        'check': 'Verificar',
        'apply': 'Enviar para a impressora',
        'open_bk': 'Abrir pasta de cópias',
        'reboot_btn': 'Reiniciar impressora',
        'st_ready': 'Adicione um .3mf e clique em «Verificar». Nada é alterado ainda.',
        'bk_label': 'Pasta de cópias: %s',
        'tab_changes': 'Alterações',
        'tab_log': 'Registro',
        'tab_fil': 'Filamentos',
        'f_search': 'Buscar:',
        'f_noz': 'Bico:',
        'f_all_noz': 'Todos',
        'f_count': 'Mostrando %d de %d',
        'f_count_std': 'Mostrando %d de %d  (próprios %d, padrão %d)',
        'f_std': 'Mostrar padrão',
        'f_scope_own': 'Somente materiais próprios (ID 9xxxx).',
        'f_scope_std': 'Materiais próprios (ID 9xxxx) e padrão Generic/Creality (cinza).',
        'f_src_cache': 'Do cache: lido da impressora %s em %s. Clique em «Atualizar da impressora» para ler de novo.',
        'bk_del': 'Excluir todas as cópias',
        'delete': 'Excluir',
        'bk_none': 'Nada para excluir: a pasta\n%s\ncontém %d cópia(s) deste programa (a mais recente é sempre mantida).',
        'q_bk_del': 'Cópias a excluir: %d (%s) da pasta\n%s\n\nA mais recente é mantida: %s (%s).\n\nSó são removidas pastas de cópias deste programa (nome AAAAMMDD-HHMMSS): originais baixados da impressora, arquivos enviados (new), materials.h.orig, materials_h_lines.txt. Outros arquivos da pasta e as cópias *.bak-DATA na impressora e ao lado de materials.h não são tocados.\n\nExcluir?',
        'r_bk_del': '%d cópia(s) excluída(s) (%s). Mantida a mais recente: %s.',
        'l_backup': 'Originais salvos em %s',
        'f_refresh': 'Atualizar da impressora',
        'f_nodata': 'Sem dados: clique em «Verificar» ou «Atualizar da impressora». Só os materiais próprios (ID 9xxxx) são mostrados.',
        'f_src_check': 'Fonte: impressora %s, lida às %s (ao «Verificar»).',
        'f_src_upload': 'Fonte: impressora %s após o envio, %s.',
        'f_src_refresh': 'Fonte: impressora %s, lida às %s (somente leitura).',
        'st_fil_reading': 'Lendo arquivos da impressora (sem alterar nada)…',
        'st_fil_done': 'Lista de filamentos atualizada: %d.',
        'c_id': 'ID',
        'c_brand': 'Marca',
        'c_name': 'Nome',
        'c_type': 'Tipo',
        'c_noz': 'Bico',
        'c_temp': 'Bico °C (mín–máx)',
        'c_bed': 'Mesa °C lisa/text.',
        'c_flow': 'Fluxo',
        'c_pa': 'PA',
        'c_mvs': 'mm³/s',
        'c_h': 'materials.h',
        'c_menu': 'Menu',
        'h_mat': 'Material',
        'h_what': 'Ação',
        'h_detail': 'Detalhes (antes -> depois)',
        'sel_full': 'Linha selecionada, texto completo',
        'h_hint': 'Linhas do sketch: cole no materials.h (fim de MATS) e grave de novo.',
        'copy': 'Copiar',
        'copied': 'Linhas do materials.h copiadas.',
        'theme': 'Tema:',
        'lang': 'Idioma:',
        'th_light': 'claro',
        'th_dark': 'escuro',
        'bk_dir': 'Pasta de cópias:',
        'pick_bk': 'Pasta de cópias',
        'pick_3mf': 'Projetos .3mf',
        'f_3mf': 'Projeto 3MF',
        'f_all': 'Todos',
        'pick_h': 'materials.h do sketch',
        'w_add': 'adicionar',
        'w_upd': 'substituir parâmetros',
        'w_pc_del': 'cópia de impressão: remover',
        'w_pc_keep': 'cópia de impressão: manter',
        'w_dup_clean': 'duplicado: limpar',
        'w_dup': 'duplicado: encontrado',
        'noz_w': 'bico',
        'w_note': 'nota',
        'w_skip': 'sem alteração',
        'printer_files': '(arquivos da impressora)',
        'd_add': 'bico %s: tipo %s, %s °C, mesa %s °C (modelo %s)',
        'd_addv': 'adicionada entrada para o bico %s (cópia da entrada %s, %s °C, mesa %s °C), ID inalterado',
        'd_upd': 'bico %s: %d campos alterados, ID inalterado',
        'd_pc': 'adicionado pela impressora durante a impressão (marca %s); nossos ID 9xxxx não são tocados',
        'd_hdup': 'materials.h: ID repetidos %s',
        'w_hren': 'materials.h: renomear',
        'd_hren': '%s / "%s" -> %s / "%s" (a linha fica no lugar)',
        'st_checked': 'Verificado: adicionar %d, atualizar %d, duplicados %d, cópias de impressão %d',
        'st_nochange': 'Verificado: sem alterações.',
        'st_checking': 'Baixando e verificando…',
        'st_err': 'Erro.',
        'st_cancel': 'Cancelado, nada foi alterado na impressora.',
        'st_upload': 'Enviando…',
        'st_lock': 'Protegendo…',
        'st_done': 'Concluído.',
        'st_rebooting': 'A impressora está reiniciando…',
        'st_send_reboot': 'Enviando reinício…',
        'yes': 'Sim',
        'no': 'Não',
        'ok': 'OK',
        'cancel': 'Cancelar',
        'e_no3mf': 'adicione pelo menos um .3mf',
        'e_nofile': 'arquivo não encontrado: %s',
        'e_noip': 'informe o IP da impressora',
        'e_unexp': 'Erro inesperado, veja o «Registro».\n\n%s',
        'e_open': 'Não foi possível abrir a pasta:\n%s\n%s',
        'e_bkdir': 'Não foi possível criar a pasta de cópias:\n%s\n%s',
        'l_error': 'ERRO: %s',
        'l_download': 'Baixando arquivos da impressora (os originais nunca são alterados; ao enviar, uma cópia é salva na pasta de cópias)',
        'l_uploaded': 'Enviado. Cópias na impressora: *.bak-%s',
        'l_lock': 'Proteção: %s',
        'lock_fail': 'NÃO CONFIRMADA',
        'l_reboot_sent': 'Comando de reinício enviado.',
        'q_nochange_lock': 'Sem alterações.\nVerificar/ativar a proteção do arquivo de marcas?',
        'q_upload': 'Enviar para a impressora %s?\n\nAdicionar: %d\nAtualizar: %d\nDuplicados a limpar: %d\nCópias de impressão a remover: %d\n\nA impressora mantém uma cópia *.bak-%s,\noriginais neste computador: %s',
        'q_h_part': 'materials.h: adicionar %d linhas, %d fabricantes, renomear %d.\nCópia: %s.bak-%s',
        'q_h_same': 'materials.h: sem alterações.',
        'q_nochange_h': 'Sem alterações na impressora.\n\nAtualizar só o materials.h?\n%s',
        'e_h_changed': 'O materials.h mudou depois da verificação (%s). Clique em «Verificar» de novo. A impressora não foi tocada.',
        'l_h_written': 'materials.h atualizado: %s (cópia %s)',
        'r_h_written': 'materials.h atualizado (cópia %s).',
        'r_h_same': 'materials.h sem alterações.',
        'r_h_err': 'materials.h NÃO gravado: %s',
        'r_uploaded': 'Arquivos enviados para a impressora.',
        'r_lock_ok': 'A proteção contra a nuvem funciona (LOCK_OK).',
        'r_lock_fail': 'ATENÇÃO: proteção não confirmada, a nuvem pode sobrescrever as marcas.',
        'q_reboot_after': '%s\n\nReiniciar a impressora agora?\nNÃO durante uma impressão!',
        'r_brands_hint': '\n\nAs marcas costumam aparecer na hora; se não, reinicie a impressora.',
        'q_reboot': 'Reiniciar a impressora %s?\n\nNÃO reinicie durante uma impressão — ela será interrompida.',
        'e_reboot': 'reinício: o ssh retornou o código %d',
        'q_close': 'Há uma operação em andamento com a impressora. Fechar mesmo assim?',
        'app_short': '3MF → impressora',
        'nav_up': 'Enviar 3MF',
        'nav_fil': 'Filamentos',
        'nav_mh': 'Arduino',
        'nav_bk': 'Cópias',
        'nav_log': 'Registro',
        'nav_set': 'Configurações',
        'up_sub': 'Seus filamentos dos projetos do Creality Print → banco de dados e menu de marcas da impressora',
        'c_proj': '1. Projetos',
        'c_opts': '2. O que fazer',
        'c_prev': '3. Prévia',
        'pj_file': 'Arquivo',
        'pj_dir': 'Pasta',
        'pj_n': 'Filamentos',
        'dz_text': 'Solte projetos .3mf aqui ou clique em «Adicionar…»',
        'dz_text_nodnd': 'Clique em «Adicionar…» para escolher projetos .3mf',
        'dz_sub': 'um projeto do Creality Print com seus filamentos',
        'dz_hover': 'Solte para adicionar os projetos .3mf',
        'pj_more': '⇩ você pode soltar mais arquivos .3mf aqui ou em qualquer lugar da janela',
        'dnd_added': 'Projetos adicionados: %d.',
        'dnd_skipped': ' Ignorados: %d (não .3mf, inexistentes ou já na lista).',
        'dnd_none': 'Nada para adicionar: são necessários arquivos .3mf (os já listados são ignorados).',
        'l_dnd_off': 'Arrastar e soltar indisponível (%s) — use «Adicionar…».',
        'pv_empty': 'Adicione projetos .3mf primeiro',
        'pv_ready': 'Clique em «Verificar» — as alterações para a impressora aparecerão aqui.\nA verificação só baixa os arquivos da impressora, nada é alterado.',
        'pv_sum': 'adicionar %d · atualizar %d · duplicados %d · sem alteração %d',
        'pv_stale_tag': 'desatualizado',
        'pv_stale': '⚠  Alterado depois da verificação: %s. A lista abaixo pode estar imprecisa — clique em «Verificar» de novo.',
        'ch_proj': 'projetos',
        'ch_h': 'caminho do materials.h',
        'ch_printer': 'impressora',
        'hint_add': 'ⓘ  Adicione projetos .3mf primeiro',
        'hint_check': 'ⓘ  Clique em «Verificar» primeiro',
        'hint_ok': 'uma cópia é salva antes do envio',
        'cs_ok': '✓ Verificado às %s — pronto para enviar',
        'cs_stale': 'a verificação das %s está desatualizada',
        'cs_nochange': '✓ Verificado às %s — a impressora corresponde aos projetos',
        'cs_reread': '✓ Enviado às %s, relido — sem alterações',
        'hint_nochange': 'ⓘ  Nada para enviar',
        'st_reread': 'Enviado. Relendo a impressora…',
        'l_reread': 'Relendo a impressora após o envio (filamentos, materials.h, prévia)…',
        'r_reread_same': 'Impressora relida: corresponde aos projetos, sem alterações.',
        'r_reread_left': 'Impressora relida: restam alterações (adicionar %d, atualizar %d) — veja a prévia.',
        'r_reread_fail': 'Não foi possível reler a impressora: %s',
        'pc_reboot': '◌ %s\nreiniciando…',
        'ping_reboot': 'a impressora está reiniciando — a conexão será verificada automaticamente',
        'l_back_online': 'A impressora %s está online de novo.',
        'l_reboot_wait_end': 'A impressora %s não respondeu em %d s após o reinício.',
        'cs_done': '✓ Enviado às %s',
        'e_need_check': 'Clique em «Verificar» primeiro: «Enviar para a impressora» só funciona após uma verificação recente.',
        'fil_title': 'Filamentos na impressora',
        'mh_sub': 'Materiais, fabricantes e cores para a estação de etiquetas (sketch do Arduino)',
        'mh_file': 'Arquivo',
        'mh_fw': 'Firmware',
        'fw_nano': 'Arduino Nano · 30 720 B',
        'mh_nopath': 'sem caminho — escolha o materials.h do sketch desta versão com «Escolher…» (opcional)',
        'mh_pick': 'Escolher…',
        'mh_reset': 'Redefinir',
        'mh_badge': '✓ padrão · sketch incluído',
        'mh_badge_custom': 'caminho personalizado',
        'mh_info': 'arquivo encontrado · %d fabricantes, %d materiais, %d cores · modificado %s',
        'fl_line': 'Flash (%s): ~%s / %s B (%s)',
        'fl_nano_over': '⚠ Excede o limite da Nano padrão de %s B — encurte a lista.',
        'fl_nano_near': '⚠ Perto do limite da Nano padrão de %s B (restam ~%s B) — melhor não adicionar mais.',
        'fl_left': 'restam ~%s B',
        'fl_over_by': '~%s B a mais',
        'mh_info_none': 'arquivo não encontrado',
        'mh_info_bad': 'o arquivo não pode ser lido como materials.h',
        'mh_tab_upd': 'Atualizações de materiais',
        'mh_tab_col': 'Cores do firmware (%d)',
        'l_sync_synced': 'Sketch irmão atualizado da mesma forma: %s (cópia %s)',
        'l_sync_same': 'O sketch irmão já é idêntico: %s',
        'l_sync_diverged': 'ATENÇÃO: %s difere do materials.h principal e NÃO foi sobrescrito. Compare os arquivos e copie as alterações à mão.',
        'l_sync_error': 'Sketch irmão %s não atualizado: %s',
        'w_sync_div': 'O materials.h principal foi salvo. Mas estes arquivos de sketches irmãos eram diferentes e NÃO foram alterados:\n\n%s\n\nCompare-os e copie as alterações à mão.',
        'ch_hfile': 'arquivo materials.h (cores)',
        'col_add': '+ Adicionar cor…',
        'col_del': 'Excluir selecionada',
        'col_undo': 'Reverter',
        'col_save': 'Salvar no materials.h',
        'col_save_yes': 'Salvar',
        'col_cnt': '%d → %d cores · %s',
        'col_dnd': '⋮⋮ Arraste as cores com o mouse para definir a ordem.',
        'col_moved': 'ordem alterada',
        'col_order_same': 'sem alteração',
        'col_order_new': 'nova (arrastar e soltar)',
        'col_hint': 'Mesma ordem da tela da estação: uma linha = uma página da faixa (7 por página). Selecione uma cor → ✕ ou «Excluir selecionada»; «↶ restaurar» desfaz. Verde = nova. Só é gravado ao clicar em «Salvar no materials.h».',
        'col_nonames': 'Este materials.h não tem COLOR_NAMES — os nomes não são guardados, só a cor é mostrada.',
        'col_nopath': 'Sem caminho do materials.h — escolha o arquivo acima.',
        'col_nofile': 'Arquivo não encontrado: %s',
        'col_err': 'Cores não lidas: %s',
        'col_restore': '↶ restaurar',
        'col_plus': '+%d (%s)',
        'col_minus': '−%d (%s)',
        'col_unsaved': 'Não salvo: %s',
        'col_clean': 'Sem alterações',
        'st_col_added': 'Cor %s adicionada à lista — salve no materials.h ao terminar.',
        'st_col_moved': 'Cor %s movida para a posição %d — salve no materials.h ao terminar.',
        'st_col_reverted': 'Alterações de cores revertidas, lista relida do arquivo.',
        'st_col_saved': 'Cores salvas: %d, cópia %s',
        'l_col_saved': 'Cores gravadas em %s: +%d, −%d, total %d. Cópia: %s',
        'l_col_dropped': 'Caminho do materials.h alterado — alterações de cores não salvas de %s descartadas.',
        'e_col_changed': '%s mudou depois de ser lido. Clique em «Reverter» para reler e refaça as alterações.',
        'q_col_save': 'Salvar as cores no materials.h?\n\nCores: %d → %d\nAdicionar: %s\nRemover: %s\nOrdem: %s\n\nArquivo: %s\nCópia: %s.bak-%s (ao lado do arquivo)\n\nSó COLORS[] e COLOR_NAMES[] são reescritos; todo o resto (fabricantes, materiais, finais de linha) permanece. Depois grave o sketch na estação.',
        'q_close_col': 'Há alterações de cores não salvas. Fechar sem salvar?',
        'cd_title': 'Adicionar cor',
        'cd_presets': 'Predefinidas',
        'cd_system': 'Paleta do sistema…',
        'cd_name': 'Nome',
        'cd_add': 'Adicionar',
        'cd_namehint': 'letras inglesas A–Z, dígitos, espaço e - + . / ( ) _, até 12 caracteres (%d/12)\npode ficar vazio — a tela mostrará «Custom» e #hex',
        'cd_nonames': 'este materials.h não suporta nomes (sem COLOR_NAMES)',
        'cd_screen': 'Na tela da estação (ST7789, RGB565 → %s)',
        'cd_colno': 'cor %d/%d',
        'cd_first': '✓ primeira cor da lista',
        'cd_dup': '⚠ esta cor já existe: %s — não é preciso adicioná-la',
        'cd_close': '⚠ muito parecida com %s — difícil de distinguir na tela',
        'cd_new': '✓ ainda não está na lista (a mais próxima — %s)',
        'cd_pos': 'vai para o fim da lista (nº %d); gravada ao clicar em «Salvar no materials.h»',
        'o_hupd2': 'Atualizar junto com o envio para a impressora (cópia .bak-DATA ao lado do arquivo)',
        'mh_st_nocheck': 'Ainda não verificado',
        'mh_st_nocheck2': 'Clique em «Verificar» na página «Enviar 3MF» — as linhas do sketch aparecerão aqui.',
        'mh_st_behind': '⚠  Atrás da impressora: adicionar %d linhas, %d fabricantes, renomear %d',
        'mh_st_same': '✓ Corresponde à impressora',
        'mh_st_nofile': 'Nenhum arquivo selecionado',
        'mh_st_nofile2': 'Abaixo estão as linhas que faltam no materials.h em relação à impressora (verificado com a cópia do sketch do programa).',
        'mh_st_file': 'Arquivo: %s',
        'mh_st_stale': ' A verificação está desatualizada — clique em «Verificar» de novo.',
        'mh_st_written': '✓ materials.h atualizado (cópia %s)',
        'mh_lines': 'Linhas do sketch',
        'mh_update': 'Atualizar arquivo',
        'mh_hint_path': 'grava as alterações no materials.h; uma cópia materials.h.bak-DATA fica ao lado',
        'mh_hint_nopath': 'ⓘ  Sem caminho — clique em «Copiar» e cole as linhas no seu materials.h à mão',
        'mh_hint_same': 'nada a alterar no arquivo',
        'mh_hint_check': 'ⓘ  Clique primeiro em «Verificar» na página «Enviar 3MF»',
        'q_h_only': 'Atualizar o materials.h? A impressora não é alterada.\n\n%s',
        'bk_sub': 'Uma cópia dos arquivos da impressora é salva antes de cada envio (a verificação não faz cópias)',
        'bk_copies': 'Cópias',
        'bk_info': '%d · %s · mais recente %s',
        'bk_info0': 'ainda não há cópias',
        'bk_when': 'Quando',
        'bk_name': 'Pasta',
        'bk_what': 'Conteúdo',
        'bk_size': 'Tamanho',
        'log_sub': 'Tudo o que o programa fez com a impressora e os arquivos',
        'clear': 'Limpar',
        'log_copied': 'Registro copiado.',
        'set_sub': 'Conexão com a impressora e aparência',
        's_ip': 'Endereço IP',
        's_user': 'Usuário',
        's_pw': 'Senha (se não houver chave SSH)',
        's_pw_hint': 'a senha não é salva; campo vazio — só chave SSH',
        'ping': 'Testar conexão',
        'reboot_btn2': 'Reiniciar impressora…',
        's_view': 'Aparência',
        's_theme': 'Tema',
        's_lang': 'Idioma',
        's_note': 'As opções de envio ficam na página «Enviar 3MF», o caminho do materials.h em «Arduino» e a pasta de cópias em «Cópias».',
        'st_pinging': 'Testando a conexão com a impressora…',
        'ping_ok': '● conectada (%s), banco de materiais encontrado',
        'ping_ok_nodb': '● conectada (%s), mas o banco de materiais não foi encontrado',
        'ping_fail': '✖ sem conexão: %s',
        'ping_none': 'conexão ainda não testada',
        'ping_wait': 'Conectando… (%s)',
        'ping_needpw': 'senha necessária: o acesso com a chave SSH (e a senha de fábrica) falhou. Digite a senha e a conexão será verificada automaticamente.',
        'ping_badpw': 'senha errada ou acesso negado',
        'pc_wait': '◌ %s\nconectando…',
        'pc_needpw': '● %s\nsenha necessária',
        'pc_pwbtn': 'Digitar senha…',
        'l_ping_auto': 'Verificação automática da conexão com %s (%s)…',
        'l_ping_needpw': 'Conexão com %s: senha necessária (acesso por chave falhou).',
        'l_mux_exit': 'Conexão SSH compartilhada com %s encerrada.',
        'auth_key': 'chave SSH',
        'auth_pw': 'senha',
        'pc_title': 'Impressora',
        'pc_ok': '● %s\nonline',
        'pc_fail': '● %s\noffline',
        'pc_unk': '○ %s',
        'pc_key': '%s · chave SSH',
        'pc_pw': '%s · senha',
        'pc_lock_on': 'proteção da nuvem: ativada',
        'pc_lock_off': 'proteção da nuvem: desativada',
        'reboot_short': 'Reiniciar…',
        'e_ascii': 'Somente letras inglesas (A–Z), dígitos, espaço e - + . / ( ) _',
        'e_ascii_ch': 'O caractere «%s» não é permitido. Somente letras inglesas (A–Z), dígitos, espaço e - + . / ( ) _',
        'e_name_long': 'O nome tem mais de %d caracteres.',
        'u_kb': 'KB',
        'u_mb': 'MB',
        'code_n': 'código %d',
    },
    'zh': {
        'app': '3MF -> SparkX i7 打印机 (CFS)',
        'projects': 'Creality Print 项目 (.3mf)',
        'add': '添加…',
        'remove': '移除',
        'printer': '打印机',
        'user': '用户：',
        'password': '密码（无 SSH 密钥时）：',
        'mh': 'materials.h（可选）：',
        'browse': '浏览…',
        'o_keep': '保留现有条目不变 (--keep)',
        'o_clean': '清理重复项',
        'o_lock': '保护品牌文件不被云端覆盖',
        'o_rmprint': '删除打印副本 (ID 0000x)',
        'o_reboot': '完成后重启',
        'o_hupd': '更新 materials.h',
        'check': '检查',
        'apply': '上传到打印机',
        'open_bk': '打开备份文件夹',
        'reboot_btn': '重启打印机',
        'st_ready': '添加 .3mf 并点击“检查”。目前不会做任何更改。',
        'bk_label': '备份文件夹：%s',
        'tab_changes': '更改',
        'tab_log': '日志',
        'tab_fil': '耗材',
        'f_search': '搜索：',
        'f_noz': '喷嘴：',
        'f_all_noz': '全部',
        'f_count': '显示 %d / %d',
        'f_count_std': '显示 %d / %d （自定义 %d，标准 %d）',
        'f_std': '显示标准耗材',
        'f_scope_own': '仅自定义耗材 (ID 9xxxx)。',
        'f_scope_std': '自定义耗材 (ID 9xxxx) 和标准 Generic/Creality（灰色）。',
        'f_src_cache': '来自缓存：于打印机 %s 读取，时间 %s。点击“从打印机刷新”重新读取。',
        'bk_del': '删除所有备份',
        'delete': '删除',
        'bk_none': '没有可删除的内容：文件夹\n%s\n中有本程序的备份 %d 个（最新的一个始终保留）。',
        'q_bk_del': '将删除 %d 个备份（%s），位于文件夹\n%s\n\n保留最新的一个：%s（%s）。\n\n只删除本程序的备份文件夹（名称为 YYYYMMDD-HHMMSS）：从打印机下载的原始文件、已上传的文件 (new)、materials.h.orig、materials_h_lines.txt。文件夹中的其他文件、打印机上以及 materials.h 旁边的 *.bak-日期 副本不受影响。\n\n确定删除？',
        'r_bk_del': '已删除 %d 个备份（%s）。保留最新的：%s。',
        'l_backup': '原始文件已保存到 %s',
        'f_refresh': '从打印机刷新',
        'f_nodata': '无数据：请点击“检查”或“从打印机刷新”。仅显示自定义耗材 (ID 9xxxx)。',
        'f_src_check': '来源：打印机 %s，读取于 %s（“检查”时）。',
        'f_src_upload': '来源：上传后的打印机 %s，%s。',
        'f_src_refresh': '来源：打印机 %s，读取于 %s（只读）。',
        'st_fil_reading': '正在读取打印机文件（不做任何更改）…',
        'st_fil_done': '耗材列表已更新：%d。',
        'c_id': 'ID',
        'c_brand': '品牌',
        'c_name': '名称',
        'c_type': '类型',
        'c_noz': '喷嘴',
        'c_temp': '喷嘴 °C（最低–最高）',
        'c_bed': '热床 °C 光面/纹理',
        'c_flow': '流量',
        'c_pa': 'PA',
        'c_mvs': 'mm³/s',
        'c_h': 'materials.h',
        'c_menu': '菜单',
        'h_mat': '耗材',
        'h_what': '操作',
        'h_detail': '详情（旧 -> 新）',
        'sel_full': '所选行的完整文本',
        'h_hint': '草图代码行：粘贴到 materials.h（MATS 末尾）并重新烧录。',
        'copy': '复制',
        'copied': '已复制 materials.h 代码行。',
        'theme': '主题：',
        'lang': '语言：',
        'th_light': '浅色',
        'th_dark': '深色',
        'bk_dir': '备份文件夹：',
        'pick_bk': '备份文件夹',
        'pick_3mf': '.3mf 项目',
        'f_3mf': '3MF 项目',
        'f_all': '全部',
        'pick_h': '草图中的 materials.h',
        'w_add': '添加',
        'w_upd': '替换参数',
        'w_pc_del': '打印副本：删除',
        'w_pc_keep': '打印副本：保留',
        'w_dup_clean': '重复项：清理',
        'w_dup': '重复项：已发现',
        'noz_w': '喷嘴',
        'w_note': '备注',
        'w_skip': '无变化',
        'printer_files': '（打印机文件）',
        'd_add': '喷嘴 %s：类型 %s，%s °C，热床 %s °C（模板 %s）',
        'd_addv': '已为喷嘴 %s 添加条目（复制自 %s 条目，%s °C，热床 %s °C），ID 不变',
        'd_upd': '喷嘴 %s：已更改 %d 个字段，ID 不变',
        'd_pc': '由打印机在打印时添加（品牌 %s）；不会改动我们的 9xxxx ID',
        'd_hdup': 'materials.h：重复的 ID %s',
        'w_hren': 'materials.h：重命名',
        'd_hren': '%s / "%s" -> %s / "%s"（该行位置不变）',
        'st_checked': '已检查：添加 %d，更新 %d，重复 %d，打印副本 %d',
        'st_nochange': '已检查：无更改。',
        'st_checking': '正在下载并检查…',
        'st_err': '错误。',
        'st_cancel': '已取消，打印机上未做任何更改。',
        'st_upload': '正在上传…',
        'st_lock': '正在保护…',
        'st_done': '完成。',
        'st_rebooting': '打印机正在重启…',
        'st_send_reboot': '正在发送重启命令…',
        'yes': '是',
        'no': '否',
        'ok': '确定',
        'cancel': '取消',
        'e_no3mf': '请至少添加一个 .3mf',
        'e_nofile': '找不到文件：%s',
        'e_noip': '请输入打印机 IP',
        'e_unexp': '意外错误，请查看“日志”。\n\n%s',
        'e_open': '无法打开文件夹：\n%s\n%s',
        'e_bkdir': '无法创建备份文件夹：\n%s\n%s',
        'l_error': '错误：%s',
        'l_download': '正在下载打印机文件（原始文件从不修改；上传时会在备份文件夹中保存一份备份）',
        'l_uploaded': '已上传。打印机上的备份：*.bak-%s',
        'l_lock': '保护：%s',
        'lock_fail': '未确认',
        'l_reboot_sent': '已发送重启命令。',
        'q_nochange_lock': '没有更改。\n检查/启用品牌文件保护？',
        'q_upload': '上传到打印机 %s？\n\n添加：%d\n更新：%d\n清理重复：%d\n删除打印副本：%d\n\n打印机会保留副本 *.bak-%s，\n本机上的原始文件：%s',
        'q_h_part': 'materials.h：添加 %d 行、%d 个厂商，重命名 %d 个。\n备份：%s.bak-%s',
        'q_h_same': 'materials.h：无更改。',
        'q_nochange_h': '打印机上没有更改。\n\n仅更新 materials.h？\n%s',
        'e_h_changed': '检查后 materials.h 已被修改（%s）。请再次点击“检查”。打印机未被改动。',
        'l_h_written': 'materials.h 已更新：%s（备份 %s）',
        'r_h_written': 'materials.h 已更新（备份 %s）。',
        'r_h_same': 'materials.h 未更改。',
        'r_h_err': 'materials.h 未写入：%s',
        'r_uploaded': '文件已上传到打印机。',
        'r_lock_ok': '云端保护有效 (LOCK_OK)。',
        'r_lock_fail': '警告：保护未确认，云端可能覆盖品牌。',
        'q_reboot_after': '%s\n\n现在重启打印机吗？\n打印过程中请勿重启！',
        'r_brands_hint': '\n\n品牌通常会立即出现；如果没有，请重启打印机。',
        'q_reboot': '重启打印机 %s？\n\n打印过程中请勿重启——打印会被中止。',
        'e_reboot': '重启：ssh 返回代码 %d',
        'q_close': '正在对打印机进行操作。仍要关闭吗？',
        'app_short': '3MF → 打印机',
        'nav_up': '上传 3MF',
        'nav_fil': '耗材',
        'nav_mh': 'Arduino',
        'nav_bk': '备份',
        'nav_log': '日志',
        'nav_set': '设置',
        'up_sub': '将 Creality Print 项目中的耗材 → 打印机数据库和品牌菜单',
        'c_proj': '1. 项目',
        'c_opts': '2. 要做什么',
        'c_prev': '3. 预览',
        'pj_file': '文件',
        'pj_dir': '文件夹',
        'pj_n': '耗材',
        'dz_text': '将 .3mf 项目拖到这里，或点击“添加…”',
        'dz_text_nodnd': '点击“添加…”选择 .3mf 项目',
        'dz_sub': '包含您的耗材的 Creality Print 项目',
        'dz_hover': '松开以添加 .3mf 项目',
        'pj_more': '⇩ 可以继续把 .3mf 文件拖到这里或窗口任意位置',
        'dnd_added': '已添加项目：%d。',
        'dnd_skipped': ' 已跳过：%d（不是 .3mf、文件不存在或已在列表中）。',
        'dnd_none': '没有可添加的内容：需要 .3mf 文件（已在列表中的会被跳过）。',
        'l_dnd_off': '拖放不可用（%s）——请使用“添加…”。',
        'pv_empty': '请先添加 .3mf 项目',
        'pv_ready': '点击“检查”——打印机的更改将显示在这里。\n检查只会下载打印机文件，不做任何更改。',
        'pv_sum': '添加 %d · 更新 %d · 重复 %d · 不变 %d',
        'pv_stale_tag': '已过期',
        'pv_stale': '⚠  检查后有更改：%s。下面的列表可能不准确——请再次点击“检查”。',
        'ch_proj': '项目',
        'ch_h': 'materials.h 路径',
        'ch_printer': '打印机',
        'hint_add': 'ⓘ  请先添加 .3mf 项目',
        'hint_check': 'ⓘ  请先点击“检查”',
        'hint_ok': '上传前会保存备份',
        'cs_ok': '✓ 已于 %s 检查——可以上传',
        'cs_stale': '%s 的检查已过期',
        'cs_nochange': '✓ 已于 %s 检查——打印机与项目一致',
        'cs_reread': '✓ 已于 %s 上传并重新读取——无更改',
        'hint_nochange': 'ⓘ  没有需要上传的内容',
        'st_reread': '已上传。正在重新读取打印机…',
        'l_reread': '上传后重新读取打印机（耗材、materials.h、预览）…',
        'r_reread_same': '已重新读取打印机：与项目一致，无更改。',
        'r_reread_left': '已重新读取打印机：仍有更改（添加 %d，更新 %d）——请查看预览。',
        'r_reread_fail': '无法重新读取打印机：%s',
        'pc_reboot': '◌ %s\n正在重启…',
        'ping_reboot': '打印机正在重启——将自动检查连接',
        'l_back_online': '打印机 %s 已重新上线。',
        'l_reboot_wait_end': '打印机 %s 重启后 %d 秒内没有响应。',
        'cs_done': '✓ 已于 %s 上传',
        'e_need_check': '请先点击“检查”：“上传到打印机”只能在最新检查之后使用。',
        'fil_title': '打印机上的耗材',
        'mh_sub': '标签站（Arduino 草图）的耗材、厂商和颜色',
        'mh_file': '文件',
        'mh_fw': '固件',
        'fw_nano': 'Arduino Nano · 30 720 字节',
        'mh_nopath': '未设置路径——请通过“选择…”选择此版本草图的 materials.h（可选）',
        'mh_pick': '选择…',
        'mh_reset': '重置',
        'mh_badge': '✓ 默认 · 附带的草图',
        'mh_badge_custom': '自定义路径',
        'mh_info': '已找到文件 · %d 个厂商，%d 种耗材，%d 种颜色 · 修改于 %s',
        'fl_line': 'Flash (%s)：约 %s / %s 字节 (%s)',
        'fl_nano_over': '⚠ 超出普通 Nano 的 %s 字节上限——请精简列表。',
        'fl_nano_near': '⚠ 接近普通 Nano 的 %s 字节上限（剩余约 %s 字节）——最好不要再添加。',
        'fl_left': '剩余约 %s 字节',
        'fl_over_by': '超出约 %s 字节',
        'mh_info_none': '找不到文件',
        'mh_info_bad': '无法将该文件读取为 materials.h',
        'mh_tab_upd': '耗材更新',
        'mh_tab_col': '固件颜色 (%d)',
        'l_sync_synced': '同级草图已同样更新：%s（备份 %s）',
        'l_sync_same': '同级草图已完全相同：%s',
        'l_sync_diverged': '警告：%s 与主 materials.h 不同，未被覆盖。请比较文件并手动复制更改。',
        'l_sync_error': '同级草图 %s 未更新：%s',
        'w_sync_div': '主 materials.h 已保存。但同级草图中的以下文件与其不同，未作更改：\n\n%s\n\n请比较它们并手动复制更改。',
        'ch_hfile': 'materials.h 文件（颜色）',
        'col_add': '+ 添加颜色…',
        'col_del': '删除所选',
        'col_undo': '还原',
        'col_save': '保存到 materials.h',
        'col_save_yes': '保存',
        'col_cnt': '%d → %d 种颜色 · %s',
        'col_dnd': '⋮⋮ 用鼠标拖动颜色来设置顺序。',
        'col_moved': '顺序已更改',
        'col_order_same': '不变',
        'col_order_new': '新顺序（拖放）',
        'col_hint': '顺序与标签站屏幕相同：一行 = 色条的一页（每页 7 个）。选择颜色 → ✕ 或“删除所选”；“↶ 恢复”可撤销。绿色 = 新增。只有点击“保存到 materials.h”时才会写入。',
        'col_nonames': '此 materials.h 没有 COLOR_NAMES——不保存名称，只显示颜色。',
        'col_nopath': '未设置 materials.h 路径——请在上方选择文件。',
        'col_nofile': '找不到文件：%s',
        'col_err': '未能读取颜色：%s',
        'col_restore': '↶ 恢复',
        'col_plus': '+%d (%s)',
        'col_minus': '−%d (%s)',
        'col_unsaved': '未保存：%s',
        'col_clean': '无更改',
        'st_col_added': '颜色 %s 已加入列表——完成后请保存到 materials.h。',
        'st_col_moved': '颜色 %s 已移到第 %d 位——完成后请保存到 materials.h。',
        'st_col_reverted': '颜色更改已还原，已从文件重新读取列表。',
        'st_col_saved': '颜色已保存：%d，备份 %s',
        'l_col_saved': '颜色已写入 %s：+%d，−%d，共 %d。备份：%s',
        'l_col_dropped': 'materials.h 路径已更改——已放弃 %s 未保存的颜色修改。',
        'e_col_changed': '%s 在读取后已被修改。请点击“还原”重新读取，然后重新编辑。',
        'q_col_save': '将颜色保存到 materials.h？\n\n颜色：%d → %d\n添加：%s\n删除：%s\n顺序：%s\n\n文件：%s\n备份：%s.bak-%s（在文件旁边）\n\n只重写 COLORS[] 和 COLOR_NAMES[]，其余内容（厂商、耗材、换行符）保持不变。之后请将草图烧录到标签站。',
        'q_close_col': '有未保存的颜色更改。不保存直接关闭？',
        'cd_title': '添加颜色',
        'cd_presets': '预设',
        'cd_system': '系统调色板…',
        'cd_name': '名称',
        'cd_add': '添加',
        'cd_namehint': '英文字母 A–Z、数字、空格和 - + . / ( ) _，最多 12 个字符 (%d/12)\n可以留空——屏幕上将显示“Custom”和 #hex',
        'cd_nonames': '此 materials.h 不支持名称（没有 COLOR_NAMES）',
        'cd_screen': '标签站屏幕上的效果 (ST7789, RGB565 → %s)',
        'cd_colno': '颜色 %d/%d',
        'cd_first': '✓ 列表中的第一种颜色',
        'cd_dup': '⚠ 此颜色已存在：%s——无需添加',
        'cd_close': '⚠ 与 %s 非常接近——屏幕上难以区分',
        'cd_new': '✓ 列表中尚无此颜色（最接近：%s）',
        'cd_pos': '将放在列表末尾（第 %d 个）；点击“保存到 materials.h”时写入',
        'o_hupd2': '与上传到打印机同时更新（文件旁边保留 .bak-日期 副本）',
        'mh_st_nocheck': '尚未检查',
        'mh_st_nocheck2': '在“上传 3MF”页面点击“检查”——草图代码行将显示在这里。',
        'mh_st_behind': '⚠  落后于打印机：添加 %d 行、%d 个厂商，重命名 %d 个',
        'mh_st_same': '✓ 与打印机一致',
        'mh_st_nofile': '未选择文件',
        'mh_st_nofile2': '下面是 materials.h 相比打印机缺少的代码行（与程序内的草图副本对比）。',
        'mh_st_file': '文件：%s',
        'mh_st_stale': ' 检查已过期——请再次点击“检查”。',
        'mh_st_written': '✓ materials.h 已更新（备份 %s）',
        'mh_lines': '草图代码行',
        'mh_update': '更新文件',
        'mh_hint_path': '将更改写入 materials.h，旁边保留 materials.h.bak-日期 副本',
        'mh_hint_nopath': 'ⓘ  未设置路径——点击“复制”，然后手动把代码行粘贴到您的 materials.h',
        'mh_hint_same': '文件无需更改',
        'mh_hint_check': 'ⓘ  请先在“上传 3MF”页面点击“检查”',
        'q_h_only': '更新 materials.h？打印机不会被更改。\n\n%s',
        'bk_sub': '每次上传前都会保存打印机文件的副本（检查不会创建副本）',
        'bk_copies': '备份',
        'bk_info': '%d · %s · 最新 %s',
        'bk_info0': '暂无备份',
        'bk_when': '时间',
        'bk_name': '文件夹',
        'bk_what': '内容',
        'bk_size': '大小',
        'log_sub': '程序对打印机和文件执行的所有操作',
        'clear': '清空',
        'log_copied': '日志已复制。',
        'set_sub': '打印机连接与外观',
        's_ip': 'IP 地址',
        's_user': '用户',
        's_pw': '密码（无 SSH 密钥时）',
        's_pw_hint': '密码不会被保存；留空——仅使用 SSH 密钥',
        'ping': '测试连接',
        'reboot_btn2': '重启打印机…',
        's_view': '外观',
        's_theme': '主题',
        's_lang': '语言',
        's_note': '上传选项在“上传 3MF”页面，materials.h 路径在“Arduino”页面，备份文件夹在“备份”页面。',
        'st_pinging': '正在测试与打印机的连接…',
        'ping_ok': '● 已连接 (%s)，已找到耗材数据库',
        'ping_ok_nodb': '● 已连接 (%s)，但未找到耗材数据库',
        'ping_fail': '✖ 无连接：%s',
        'ping_none': '尚未测试连接',
        'ping_wait': '正在连接… (%s)',
        'ping_needpw': '需要密码：使用 SSH 密钥（及出厂密码）登录失败。输入密码后将自动检查连接。',
        'ping_badpw': '密码错误或登录被拒绝',
        'pc_wait': '◌ %s\n正在连接…',
        'pc_needpw': '● %s\n需要密码',
        'pc_pwbtn': '输入密码…',
        'l_ping_auto': '自动检查与 %s 的连接 (%s)…',
        'l_ping_needpw': '连接 %s：需要密码（密钥登录失败）。',
        'l_mux_exit': '与 %s 的共享 SSH 连接已关闭。',
        'auth_key': 'SSH 密钥',
        'auth_pw': '密码',
        'pc_title': '打印机',
        'pc_ok': '● %s\n在线',
        'pc_fail': '● %s\n离线',
        'pc_unk': '○ %s',
        'pc_key': '%s · SSH 密钥',
        'pc_pw': '%s · 密码',
        'pc_lock_on': '云端保护：已开启',
        'pc_lock_off': '云端保护：已关闭',
        'reboot_short': '重启…',
        'e_ascii': '仅允许英文字母 (A–Z)、数字、空格和 - + . / ( ) _',
        'e_ascii_ch': '不允许使用字符“%s”。仅允许英文字母 (A–Z)、数字、空格和 - + . / ( ) _',
        'e_name_long': '名称超过 %d 个字符。',
        'u_kb': 'KB',
        'u_mb': 'MB',
        'code_n': '代码 %d',
    },
    'ar': {
        'app': '3MF -> طابعة SparkX i7 (CFS)',
        'projects': 'مشاريع Creality Print (.3mf)',
        'add': 'إضافة…',
        'remove': 'إزالة',
        'printer': 'الطابعة',
        'user': 'المستخدم:',
        'password': 'كلمة المرور (إن لم يوجد مفتاح SSH):',
        'mh': 'materials.h (اختياري):',
        'browse': 'استعراض…',
        'o_keep': 'عدم تغيير الموجود (--keep)',
        'o_clean': 'تنظيف التكرارات',
        'o_lock': 'حماية ملف العلامات التجارية من السحابة',
        'o_rmprint': 'حذف نسخ الطباعة (ID 0000x)',
        'o_reboot': 'إعادة التشغيل بعد ذلك',
        'o_hupd': 'تحديث materials.h',
        'check': 'فحص',
        'apply': 'رفع إلى الطابعة',
        'open_bk': 'فتح مجلد النسخ',
        'reboot_btn': 'إعادة تشغيل الطابعة',
        'st_ready': 'أضف ملف .3mf واضغط «فحص». لا يتغير شيء بعد.',
        'bk_label': 'مجلد النسخ: %s',
        'tab_changes': 'التغييرات',
        'tab_log': 'السجل',
        'tab_fil': 'الخيوط',
        'f_search': 'بحث:',
        'f_noz': 'الفوهة:',
        'f_all_noz': 'الكل',
        'f_count': 'عرض %d من %d',
        'f_count_std': 'عرض %d من %d  (خاصة %d، قياسية %d)',
        'f_std': 'إظهار القياسية',
        'f_scope_own': 'المواد الخاصة فقط (المعرّفات 9xxxx).',
        'f_scope_std': 'المواد الخاصة (المعرّفات 9xxxx) والقياسية Generic/Creality (رمادية).',
        'f_src_cache': 'من الذاكرة المؤقتة: قُرئت من الطابعة %s في %s. اضغط «تحديث من الطابعة» لإعادة القراءة.',
        'bk_del': 'حذف كل النسخ الاحتياطية',
        'delete': 'حذف',
        'bk_none': 'لا شيء للحذف: المجلد\n%s\nيحتوي على %d نسخة من هذا البرنامج (تُحفظ الأحدث دائمًا).',
        'q_bk_del': 'النسخ المراد حذفها: %d (%s) من المجلد\n%s\n\nتُحفظ الأحدث: %s (%s).\n\nتُحذف مجلدات النسخ الخاصة بهذا البرنامج فقط (الاسم YYYYMMDD-HHMMSS): الأصول المنزّلة من الطابعة، والملفات المرفوعة (new)، وmaterials.h.orig، وmaterials_h_lines.txt. لا تُمس الملفات الأخرى في المجلد ولا نسخ *.bak-التاريخ على الطابعة وبجانب materials.h.\n\nهل تريد الحذف؟',
        'r_bk_del': 'حُذفت %d نسخة (%s). بقيت الأحدث: %s.',
        'l_backup': 'حُفظت الأصول في %s',
        'f_refresh': 'تحديث من الطابعة',
        'f_nodata': 'لا توجد بيانات: اضغط «فحص» أو «تحديث من الطابعة». تُعرض المواد الخاصة فقط (المعرّفات 9xxxx).',
        'f_src_check': 'المصدر: الطابعة %s، قُرئت في %s (عند «فحص»).',
        'f_src_upload': 'المصدر: الطابعة %s بعد الرفع، %s.',
        'f_src_refresh': 'المصدر: الطابعة %s، قُرئت في %s (قراءة فقط).',
        'st_fil_reading': 'جارٍ قراءة ملفات الطابعة (دون تغيير أي شيء)…',
        'st_fil_done': 'تم تحديث قائمة الخيوط: %d.',
        'c_id': 'ID',
        'c_brand': 'العلامة',
        'c_name': 'الاسم',
        'c_type': 'النوع',
        'c_noz': 'الفوهة',
        'c_temp': 'الفوهة °C (أدنى–أقصى)',
        'c_bed': 'السرير °C أملس/محبب',
        'c_flow': 'التدفق',
        'c_pa': 'PA',
        'c_mvs': 'mm³/s',
        'c_h': 'materials.h',
        'c_menu': 'القائمة',
        'h_mat': 'المادة',
        'h_what': 'الإجراء',
        'h_detail': 'التفاصيل (قديم -> جديد)',
        'sel_full': 'السطر المحدد، النص الكامل',
        'h_hint': 'أسطر الكود: الصقها في materials.h (نهاية MATS) ثم أعد الرفع إلى اللوحة.',
        'copy': 'نسخ',
        'copied': 'تم نسخ أسطر materials.h.',
        'theme': 'السمة:',
        'lang': 'اللغة:',
        'th_light': 'فاتحة',
        'th_dark': 'داكنة',
        'bk_dir': 'مجلد النسخ:',
        'pick_bk': 'مجلد النسخ',
        'pick_3mf': 'مشاريع .3mf',
        'f_3mf': 'مشروع 3MF',
        'f_all': 'الكل',
        'pick_h': 'ملف materials.h من الكود',
        'w_add': 'إضافة',
        'w_upd': 'استبدال المعاملات',
        'w_pc_del': 'نسخة طباعة: حذف',
        'w_pc_keep': 'نسخة طباعة: إبقاء',
        'w_dup_clean': 'مكرر: تنظيف',
        'w_dup': 'مكرر: موجود',
        'noz_w': 'الفوهة',
        'w_note': 'ملاحظة',
        'w_skip': 'بلا تغيير',
        'printer_files': '(ملفات الطابعة)',
        'd_add': 'الفوهة %s: النوع %s، %s °C، السرير %s °C (القالب %s)',
        'd_addv': 'أُضيف إدخال للفوهة %s (نسخة من إدخال %s، %s °C، السرير %s °C)، المعرّف دون تغيير',
        'd_upd': 'الفوهة %s: تغيّر %d حقلًا، المعرّف دون تغيير',
        'd_pc': 'أضافته الطابعة أثناء الطباعة (العلامة %s)؛ معرّفاتنا 9xxxx لا تُمس',
        'd_hdup': 'materials.h: معرّفات مكررة %s',
        'w_hren': 'materials.h: إعادة تسمية',
        'd_hren': '%s / "%s" -> %s / "%s" (يبقى السطر في مكانه)',
        'st_checked': 'تم الفحص: إضافة %d، تحديث %d، مكررات %d، نسخ طباعة %d',
        'st_nochange': 'تم الفحص: لا تغييرات.',
        'st_checking': 'جارٍ التنزيل والفحص…',
        'st_err': 'خطأ.',
        'st_cancel': 'أُلغي، لم يتغير شيء على الطابعة.',
        'st_upload': 'جارٍ الرفع…',
        'st_lock': 'جارٍ الحماية…',
        'st_done': 'تم.',
        'st_rebooting': 'الطابعة تعيد التشغيل…',
        'st_send_reboot': 'جارٍ إرسال أمر إعادة التشغيل…',
        'yes': 'نعم',
        'no': 'لا',
        'ok': 'موافق',
        'cancel': 'إلغاء',
        'e_no3mf': 'أضف ملف .3mf واحدًا على الأقل',
        'e_nofile': 'الملف غير موجود: %s',
        'e_noip': 'أدخل عنوان IP للطابعة',
        'e_unexp': 'خطأ غير متوقع، راجع «السجل».\n\n%s',
        'e_open': 'تعذّر فتح المجلد:\n%s\n%s',
        'e_bkdir': 'تعذّر إنشاء مجلد النسخ:\n%s\n%s',
        'l_error': 'خطأ: %s',
        'l_download': 'جارٍ تنزيل ملفات الطابعة (لا تتغير الأصول أبدًا؛ عند الرفع تُحفظ نسخة احتياطية في مجلد النسخ)',
        'l_uploaded': 'تم الرفع. النسخ على الطابعة: *.bak-%s',
        'l_lock': 'الحماية: %s',
        'lock_fail': 'غير مؤكدة',
        'l_reboot_sent': 'أُرسل أمر إعادة التشغيل.',
        'q_nochange_lock': 'لا تغييرات.\nفحص/تفعيل حماية ملف العلامات التجارية؟',
        'q_upload': 'الرفع إلى الطابعة %s؟\n\nإضافة: %d\nتحديث: %d\nمكررات للتنظيف: %d\nنسخ طباعة للحذف: %d\n\nتحتفظ الطابعة بنسخة *.bak-%s،\nوالأصول على هذا الحاسوب: %s',
        'q_h_part': 'materials.h: إضافة %d سطرًا و%d مصنّعًا، وإعادة تسمية %d.\nالنسخة: %s.bak-%s',
        'q_h_same': 'materials.h: لا تغييرات.',
        'q_nochange_h': 'لا تغييرات على الطابعة.\n\nتحديث materials.h فقط؟\n%s',
        'e_h_changed': 'تغيّر materials.h بعد الفحص (%s). اضغط «فحص» مرة أخرى. لم تُمس الطابعة.',
        'l_h_written': 'تم تحديث materials.h: %s (نسخة %s)',
        'r_h_written': 'تم تحديث materials.h (نسخة %s).',
        'r_h_same': 'materials.h دون تغيير.',
        'r_h_err': 'لم يُكتب materials.h: %s',
        'r_uploaded': 'رُفعت الملفات إلى الطابعة.',
        'r_lock_ok': 'حماية السحابة تعمل (LOCK_OK).',
        'r_lock_fail': 'تحذير: الحماية غير مؤكدة، قد تستبدل السحابة العلامات التجارية.',
        'q_reboot_after': '%s\n\nإعادة تشغيل الطابعة الآن؟\nليس أثناء الطباعة!',
        'r_brands_hint': '\n\nتظهر العلامات عادةً فورًا؛ وإن لم تظهر فأعد تشغيل الطابعة.',
        'q_reboot': 'إعادة تشغيل الطابعة %s؟\n\nلا تُعد التشغيل أثناء الطباعة — ستتوقف الطباعة.',
        'e_reboot': 'إعادة التشغيل: أعاد ssh الرمز %d',
        'q_close': 'توجد عملية جارية مع الطابعة. الإغلاق على أي حال؟',
        'app_short': '3MF ← الطابعة',
        'nav_up': 'رفع 3MF',
        'nav_fil': 'الخيوط',
        'nav_mh': 'Arduino',
        'nav_bk': 'النسخ الاحتياطية',
        'nav_log': 'السجل',
        'nav_set': 'الإعدادات',
        'up_sub': 'خيوطك من مشاريع Creality Print ← قاعدة بيانات الطابعة وقائمة العلامات',
        'c_proj': '1. المشاريع',
        'c_opts': '2. ماذا نفعل',
        'c_prev': '3. معاينة',
        'pj_file': 'الملف',
        'pj_dir': 'المجلد',
        'pj_n': 'الخيوط',
        'dz_text': 'اسحب مشاريع .3mf إلى هنا أو اضغط «إضافة…»',
        'dz_text_nodnd': 'اضغط «إضافة…» لاختيار مشاريع .3mf',
        'dz_sub': 'مشروع Creality Print يحتوي على خيوطك',
        'dz_hover': 'أفلت لإضافة مشاريع .3mf',
        'pj_more': '⇩ يمكنك سحب المزيد من ملفات .3mf إلى هنا أو إلى أي مكان في النافذة',
        'dnd_added': 'المشاريع المضافة: %d.',
        'dnd_skipped': ' المتجاوزة: %d (ليست .3mf أو غير موجودة أو موجودة في القائمة).',
        'dnd_none': 'لا شيء للإضافة: يلزم ملفات .3mf (تُتجاوز الموجودة في القائمة).',
        'l_dnd_off': 'السحب والإفلات غير متاح (%s) — استخدم «إضافة…».',
        'pv_empty': 'أضف مشاريع .3mf أولًا',
        'pv_ready': 'اضغط «فحص» — ستظهر هنا التغييرات المطلوبة للطابعة.\nالفحص ينزّل ملفات الطابعة فقط ولا يغيّر شيئًا.',
        'pv_sum': 'إضافة %d · تحديث %d · مكررات %d · بلا تغيير %d',
        'pv_stale_tag': 'قديم',
        'pv_stale': '⚠  تغيّر بعد الفحص: %s. قد تكون القائمة أدناه غير دقيقة — اضغط «فحص» مرة أخرى.',
        'ch_proj': 'المشاريع',
        'ch_h': 'مسار materials.h',
        'ch_printer': 'الطابعة',
        'hint_add': 'ⓘ  أضف مشاريع .3mf أولًا',
        'hint_check': 'ⓘ  اضغط «فحص» أولًا',
        'hint_ok': 'تُحفظ نسخة احتياطية قبل الرفع',
        'cs_ok': '✓ تم الفحص في %s — جاهز للرفع',
        'cs_stale': 'فحص %s أصبح قديمًا',
        'cs_nochange': '✓ تم الفحص في %s — الطابعة مطابقة للمشاريع',
        'cs_reread': '✓ رُفع في %s وأُعيدت القراءة — لا تغييرات',
        'hint_nochange': 'ⓘ  لا شيء للرفع',
        'st_reread': 'تم الرفع. جارٍ إعادة قراءة الطابعة…',
        'l_reread': 'إعادة قراءة الطابعة بعد الرفع (الخيوط، materials.h، المعاينة)…',
        'r_reread_same': 'أُعيدت قراءة الطابعة: مطابقة للمشاريع، لا تغييرات.',
        'r_reread_left': 'أُعيدت قراءة الطابعة: ما زالت هناك تغييرات (إضافة %d، تحديث %d) — راجع المعاينة.',
        'r_reread_fail': 'تعذّرت إعادة قراءة الطابعة: %s',
        'pc_reboot': '◌ %s\nإعادة التشغيل…',
        'ping_reboot': 'الطابعة تعيد التشغيل — سيُفحص الاتصال تلقائيًا',
        'l_back_online': 'الطابعة %s متصلة مجددًا.',
        'l_reboot_wait_end': 'لم تستجب الطابعة %s خلال %d ثانية بعد إعادة التشغيل.',
        'cs_done': '✓ رُفع في %s',
        'e_need_check': 'اضغط «فحص» أولًا: «رفع إلى الطابعة» يعمل فقط بعد فحص حديث.',
        'fil_title': 'الخيوط على الطابعة',
        'mh_sub': 'المواد والمصنّعون والألوان لمحطة الملصقات (كود Arduino)',
        'mh_file': 'الملف',
        'mh_fw': 'البرنامج الثابت',
        'fw_nano': 'Arduino Nano · 30 720 بايت',
        'mh_nopath': 'لا يوجد مسار — اختر materials.h لكود هذا الإصدار عبر «اختيار…» (اختياري)',
        'mh_pick': 'اختيار…',
        'mh_reset': 'إعادة تعيين',
        'mh_badge': '✓ افتراضي · الكود المرفق',
        'mh_badge_custom': 'مسار مخصص',
        'mh_info': 'الملف موجود · %d مصنّعًا، %d مادة، %d لونًا · عُدّل %s',
        'fl_line': 'Flash (%s): ~%s / %s بايت (%s)',
        'fl_nano_over': '⚠ يتجاوز حد Nano العادية %s بايت — اختصر القائمة.',
        'fl_nano_near': '⚠ قريب من حد Nano العادية البالغ %s بايت (المتبقي ~%s بايت) — الأفضل عدم إضافة المزيد.',
        'fl_left': 'يتبقى ~%s بايت',
        'fl_over_by': 'زيادة ~%s بايت',
        'mh_info_none': 'الملف غير موجود',
        'mh_info_bad': 'لا يمكن قراءة الملف كـ materials.h',
        'mh_tab_upd': 'تحديثات المواد',
        'mh_tab_col': 'ألوان البرنامج الثابت (%d)',
        'l_sync_synced': 'حُدّث الكود الشقيق بالطريقة نفسها: %s (نسخة %s)',
        'l_sync_same': 'الكود الشقيق مطابق بالفعل: %s',
        'l_sync_diverged': 'تحذير: %s يختلف عن materials.h الرئيسي ولم يُستبدل. قارن الملفين وانقل التغييرات يدويًا.',
        'l_sync_error': 'لم يُحدّث الكود الشقيق %s: %s',
        'w_sync_div': 'حُفظ materials.h الرئيسي. لكن هذه الملفات في الأكواد الشقيقة كانت مختلفة عنه ولم تُغيَّر:\n\n%s\n\nقارنها وانقل التغييرات يدويًا.',
        'ch_hfile': 'ملف materials.h (الألوان)',
        'col_add': '+ إضافة لون…',
        'col_del': 'حذف المحدد',
        'col_undo': 'تراجع',
        'col_save': 'حفظ في materials.h',
        'col_save_yes': 'حفظ',
        'col_cnt': '%d → %d لونًا · %s',
        'col_dnd': '⋮⋮ اسحب الألوان بالفأرة لتحديد ترتيبها.',
        'col_moved': 'تغيّر الترتيب',
        'col_order_same': 'بلا تغيير',
        'col_order_new': 'جديد (سحب وإفلات)',
        'col_hint': 'الترتيب نفسه كما على شاشة المحطة: سطر واحد = صفحة واحدة من الشريط (7 لكل صفحة). حدّد لونًا ← ✕ أو «حذف المحدد»؛ «↶ استعادة» يلغي ذلك. الأخضر = جديد. لا يُكتب إلا عند «حفظ في materials.h».',
        'col_nonames': 'لا يحتوي materials.h هذا على COLOR_NAMES — لا تُحفظ الأسماء، ويُعرض اللون فقط.',
        'col_nopath': 'لا يوجد مسار materials.h — اختر الملف أعلاه.',
        'col_nofile': 'الملف غير موجود: %s',
        'col_err': 'لم تُقرأ الألوان: %s',
        'col_restore': '↶ استعادة',
        'col_plus': '+%d (%s)',
        'col_minus': '−%d (%s)',
        'col_unsaved': 'غير محفوظ: %s',
        'col_clean': 'لا تغييرات',
        'st_col_added': 'أُضيف اللون %s إلى القائمة — احفظ في materials.h عند الانتهاء.',
        'st_col_moved': 'نُقل اللون %s إلى الموضع %d — احفظ في materials.h عند الانتهاء.',
        'st_col_reverted': 'أُلغيت تغييرات الألوان، وأُعيدت قراءة القائمة من الملف.',
        'st_col_saved': 'حُفظت الألوان: %d، نسخة %s',
        'l_col_saved': 'كُتبت الألوان في %s: +%d، −%d، المجموع %d. النسخة: %s',
        'l_col_dropped': 'تغيّر مسار materials.h — أُهملت تعديلات الألوان غير المحفوظة لـ %s.',
        'e_col_changed': 'تغيّر %s بعد قراءته. اضغط «تراجع» لإعادة قراءته ثم كرّر التعديلات.',
        'q_col_save': 'حفظ الألوان في materials.h؟\n\nالألوان: %d → %d\nإضافة: %s\nحذف: %s\nالترتيب: %s\n\nالملف: %s\nالنسخة: %s.bak-%s (بجانب الملف)\n\nيُعاد كتابة COLORS[] وCOLOR_NAMES[] فقط، ويبقى كل ما عداها (المصنّعون، المواد، نهايات الأسطر). ثم ارفع الكود إلى المحطة.',
        'q_close_col': 'توجد تغييرات ألوان غير محفوظة. الإغلاق دون حفظ؟',
        'cd_title': 'إضافة لون',
        'cd_presets': 'ألوان جاهزة',
        'cd_system': 'لوحة ألوان النظام…',
        'cd_name': 'الاسم',
        'cd_add': 'إضافة',
        'cd_namehint': 'أحرف إنجليزية A–Z وأرقام ومسافة و - + . / ( ) _، حتى 12 حرفًا (%d/12)\nيمكن تركه فارغًا — ستعرض الشاشة «Custom» و #hex',
        'cd_nonames': 'الأسماء غير مدعومة في materials.h هذا (لا يوجد COLOR_NAMES)',
        'cd_screen': 'على شاشة المحطة (ST7789، RGB565 → %s)',
        'cd_colno': 'اللون %d/%d',
        'cd_first': '✓ أول لون في القائمة',
        'cd_dup': '⚠ هذا اللون موجود بالفعل: %s — لا حاجة لإضافته',
        'cd_close': '⚠ قريب جدًا من %s — يصعب التمييز بينهما على الشاشة',
        'cd_new': '✓ غير موجود في القائمة بعد (الأقرب — %s)',
        'cd_pos': 'يُضاف إلى نهاية القائمة (رقم %d)؛ ويُكتب عند «حفظ في materials.h»',
        'o_hupd2': 'التحديث مع الرفع إلى الطابعة (نسخة .bak-التاريخ بجانب الملف)',
        'mh_st_nocheck': 'لم يُفحص بعد',
        'mh_st_nocheck2': 'اضغط «فحص» في صفحة «رفع 3MF» — ستظهر أسطر الكود هنا.',
        'mh_st_behind': '⚠  متأخر عن الطابعة: إضافة %d سطرًا و%d مصنّعًا، وإعادة تسمية %d',
        'mh_st_same': '✓ مطابق للطابعة',
        'mh_st_nofile': 'لم يُختر ملف',
        'mh_st_nofile2': 'أدناه الأسطر الناقصة في materials.h مقارنة بالطابعة (فُحصت مقابل نسخة الكود في البرنامج).',
        'mh_st_file': 'الملف: %s',
        'mh_st_stale': ' الفحص قديم — اضغط «فحص» مرة أخرى.',
        'mh_st_written': '✓ تم تحديث materials.h (نسخة %s)',
        'mh_lines': 'أسطر الكود',
        'mh_update': 'تحديث الملف',
        'mh_hint_path': 'يكتب التغييرات في materials.h، وتبقى بجانبه نسخة materials.h.bak-التاريخ',
        'mh_hint_nopath': 'ⓘ  لا يوجد مسار — اضغط «نسخ» والصق الأسطر في materials.h يدويًا',
        'mh_hint_same': 'لا شيء يلزم تغييره في الملف',
        'mh_hint_check': 'ⓘ  اضغط «فحص» في صفحة «رفع 3MF» أولًا',
        'q_h_only': 'تحديث materials.h؟ لن تتغير الطابعة.\n\n%s',
        'bk_sub': 'تُحفظ نسخة من ملفات الطابعة قبل كل رفع (الفحص لا ينشئ نسخًا)',
        'bk_copies': 'النسخ الاحتياطية',
        'bk_info': '%d · %s · الأحدث %s',
        'bk_info0': 'لا توجد نسخ بعد',
        'bk_when': 'متى',
        'bk_name': 'المجلد',
        'bk_what': 'المحتوى',
        'bk_size': 'الحجم',
        'log_sub': 'كل ما فعله البرنامج بالطابعة والملفات',
        'clear': 'مسح',
        'log_copied': 'تم نسخ السجل.',
        'set_sub': 'الاتصال بالطابعة والمظهر',
        's_ip': 'عنوان IP',
        's_user': 'المستخدم',
        's_pw': 'كلمة المرور (إن لم يوجد مفتاح SSH)',
        's_pw_hint': 'لا تُحفظ كلمة المرور؛ الحقل الفارغ — مفتاح SSH فقط',
        'ping': 'اختبار الاتصال',
        'reboot_btn2': 'إعادة تشغيل الطابعة…',
        's_view': 'المظهر',
        's_theme': 'السمة',
        's_lang': 'اللغة',
        's_note': 'خيارات الرفع في صفحة «رفع 3MF»، ومسار materials.h في «Arduino»، ومجلد النسخ في «النسخ الاحتياطية».',
        'st_pinging': 'جارٍ اختبار الاتصال بالطابعة…',
        'ping_ok': '● متصل (%s)، وُجدت قاعدة بيانات المواد',
        'ping_ok_nodb': '● متصل (%s)، لكن لم تُوجد قاعدة بيانات المواد',
        'ping_fail': '✖ لا اتصال: %s',
        'ping_none': 'لم يُختبر الاتصال بعد',
        'ping_wait': 'جارٍ الاتصال… (%s)',
        'ping_needpw': 'يلزم كلمة مرور: فشل الدخول بمفتاح SSH (وبكلمة مرور المصنع). أدخل كلمة المرور وسيُفحص الاتصال تلقائيًا.',
        'ping_badpw': 'كلمة مرور خاطئة أو رُفض الدخول',
        'pc_wait': '◌ %s\nجارٍ الاتصال…',
        'pc_needpw': '● %s\nيلزم كلمة مرور',
        'pc_pwbtn': 'إدخال كلمة المرور…',
        'l_ping_auto': 'فحص تلقائي للاتصال بـ %s (%s)…',
        'l_ping_needpw': 'الاتصال بـ %s: يلزم كلمة مرور (فشل الدخول بالمفتاح).',
        'l_mux_exit': 'أُغلق اتصال SSH المشترك مع %s.',
        'auth_key': 'مفتاح SSH',
        'auth_pw': 'كلمة المرور',
        'pc_title': 'الطابعة',
        'pc_ok': '● %s\nمتصلة',
        'pc_fail': '● %s\nغير متصلة',
        'pc_unk': '○ %s',
        'pc_key': '%s · مفتاح SSH',
        'pc_pw': '%s · كلمة المرور',
        'pc_lock_on': 'حماية السحابة: مفعّلة',
        'pc_lock_off': 'حماية السحابة: معطّلة',
        'reboot_short': 'إعادة التشغيل…',
        'e_ascii': 'يُسمح فقط بالأحرف الإنجليزية (A–Z) والأرقام والمسافة و - + . / ( ) _',
        'e_ascii_ch': 'الحرف «%s» غير مسموح. يُسمح فقط بالأحرف الإنجليزية (A–Z) والأرقام والمسافة و - + . / ( ) _',
        'e_name_long': 'الاسم أطول من %d حرفًا.',
        'u_kb': 'ك.بايت',
        'u_mb': 'م.بايت',
        'code_n': 'الرمز %d',
    },
}


def tr_raw(key, lang=None):
    """Строка перевода без подстановок и без обработки RTL."""
    lang = lang or LANG["v"]
    if lang == "ru":
        return TR[key][0]
    d = TRX.get(lang)
    return (d.get(key) if d else None) or TR[key][1]


def t_all(key):
    """Все варианты строки на всех языках (для сравнения «это ещё стандартный текст?»)."""
    out = {tr_raw(key, c) for c in LANG_CODES}
    if _RTL["x11"]:
        out.add(rtl_vis(tr_raw(key, "ar"), record=False))
    return out


# ---------- арабский на Linux (Tk/X11 не соединяет буквы и не пишет справа налево) ----------
# Строка переводится в «формы представления» (FE70-FEFF) и переставляется в видимый порядок.
# На Windows/macOS это делает сама система, там текст отдаётся как есть.
_RTL = {"x11": not (sys.platform.startswith("win") or sys.platform == "darwin")}
_VLINE = {}                                  # видимая строка -> логическая (для переноса и заголовков окон)
_AR_FORMS = {                                # изолированная, конечная, начальная, срединная
    0x0621: (0xFE80,), 0x0622: (0xFE81, 0xFE82), 0x0623: (0xFE83, 0xFE84), 0x0624: (0xFE85, 0xFE86),
    0x0625: (0xFE87, 0xFE88), 0x0626: (0xFE89, 0xFE8A, 0xFE8B, 0xFE8C), 0x0627: (0xFE8D, 0xFE8E),
    0x0628: (0xFE8F, 0xFE90, 0xFE91, 0xFE92), 0x0629: (0xFE93, 0xFE94), 0x062A: (0xFE95, 0xFE96, 0xFE97, 0xFE98),
    0x062B: (0xFE99, 0xFE9A, 0xFE9B, 0xFE9C), 0x062C: (0xFE9D, 0xFE9E, 0xFE9F, 0xFEA0),
    0x062D: (0xFEA1, 0xFEA2, 0xFEA3, 0xFEA4), 0x062E: (0xFEA5, 0xFEA6, 0xFEA7, 0xFEA8), 0x062F: (0xFEA9, 0xFEAA),
    0x0630: (0xFEAB, 0xFEAC), 0x0631: (0xFEAD, 0xFEAE), 0x0632: (0xFEAF, 0xFEB0),
    0x0633: (0xFEB1, 0xFEB2, 0xFEB3, 0xFEB4), 0x0634: (0xFEB5, 0xFEB6, 0xFEB7, 0xFEB8),
    0x0635: (0xFEB9, 0xFEBA, 0xFEBB, 0xFEBC), 0x0636: (0xFEBD, 0xFEBE, 0xFEBF, 0xFEC0),
    0x0637: (0xFEC1, 0xFEC2, 0xFEC3, 0xFEC4), 0x0638: (0xFEC5, 0xFEC6, 0xFEC7, 0xFEC8),
    0x0639: (0xFEC9, 0xFECA, 0xFECB, 0xFECC), 0x063A: (0xFECD, 0xFECE, 0xFECF, 0xFED0),
    0x0641: (0xFED1, 0xFED2, 0xFED3, 0xFED4), 0x0642: (0xFED5, 0xFED6, 0xFED7, 0xFED8),
    0x0643: (0xFED9, 0xFEDA, 0xFEDB, 0xFEDC), 0x0644: (0xFEDD, 0xFEDE, 0xFEDF, 0xFEE0),
    0x0645: (0xFEE1, 0xFEE2, 0xFEE3, 0xFEE4), 0x0646: (0xFEE5, 0xFEE6, 0xFEE7, 0xFEE8),
    0x0647: (0xFEE9, 0xFEEA, 0xFEEB, 0xFEEC), 0x0648: (0xFEED, 0xFEEE), 0x0649: (0xFEEF, 0xFEF0),
    0x064A: (0xFEF1, 0xFEF2, 0xFEF3, 0xFEF4),
}
_LAMALEF = {0x0622: (0xFEF5, 0xFEF6), 0x0623: (0xFEF7, 0xFEF8), 0x0625: (0xFEF9, 0xFEFA), 0x0627: (0xFEFB, 0xFEFC)}
_MIRROR = str.maketrans("()[]{}<>«»", ")(][}{><»«")


def _ar_dual(ch):
    f = _AR_FORMS.get(ord(ch))
    return ch == "\u0640" or (f is not None and len(f) == 4)


def _ar_joins(ch):
    f = _AR_FORMS.get(ord(ch))
    return ch == "\u0640" or (f is not None and len(f) >= 2)


def _ar_shape(s):
    s = "".join(c for c in s if not (0x064B <= ord(c) <= 0x065F or ord(c) == 0x0670))   # огласовки не нужны
    out, i, n = [], 0, len(s)
    while i < n:
        ch = s[i]
        f = _AR_FORMS.get(ord(ch))
        if f is None:
            out.append(ch)
            i += 1
            continue
        jp = i > 0 and _ar_dual(s[i - 1]) and len(f) >= 2
        if ch == "\u0644" and i + 1 < n and ord(s[i + 1]) in _LAMALEF:      # лам-алиф - одна лигатура
            out.append(chr(_LAMALEF[ord(s[i + 1])][1 if jp else 0]))
            i += 2
            continue
        jn = len(f) == 4 and i + 1 < n and _ar_joins(s[i + 1])
        out.append(chr(f[3] if jp and jn else f[2] if jn else f[1] if jp else f[0]))
        i += 1
    return "".join(out)


def _is_r(ch):
    o = ord(ch)
    return 0x0590 <= o <= 0x08FF or 0xFB1D <= o <= 0xFDFF or 0xFE70 <= o <= 0xFEFF


def _bidi_line(s):
    """Упрощённый bidi для одной строки с основным направлением справа налево: латиница/цифры остаются слева
    направо внутри своих кусков, порядок кусков и арабские куски переворачиваются, скобки зеркалятся."""
    if not any(_is_r(c) for c in s):
        return s
    res = ["R" if _is_r(c) else "L" if (c.isalnum()) else "N" for c in s]
    i, n = 0, len(s)
    ch = True                                  # знаки, прилипшие к латинице без пробела (.3mf, (A–Z), --keep) - с ней
    while ch:
        ch = False
        for k in range(n):
            if res[k] == "N" and not s[k].isspace():
                p, q = (res[k - 1] if k else ""), (res[k + 1] if k + 1 < n else "")
                if "R" not in (p, q) and "L" in (p, q):
                    res[k] = "L"
                    ch = True
    while i < n:
        if res[i] != "N":
            i += 1
            continue
        j = i
        while j < n and res[j] == "N":
            j += 1
        a, b = (res[i - 1] if i else "R"), (res[j] if j < n else "R")
        for k in range(i, j):
            res[k] = a if a == b else "R"
        i = j
    runs = []
    for c, d in zip(s, res):
        if runs and runs[-1][0] == d:
            runs[-1][1].append(c)
        else:
            runs.append([d, [c]])
    return "".join(("".join(cs)[::-1].translate(_MIRROR) if d == "R" else "".join(cs)) for d, cs in reversed(runs))


def rtl_vis(s, record=True):
    """Логический текст -> видимый (по строкам)."""
    out = []
    for line in str(s).split("\n"):
        v = _bidi_line(_ar_shape(line))
        if record and v != line:
            if len(_VLINE) > 20000:
                _VLINE.clear()
            _VLINE[v] = line
        out.append(v)
    return "\n".join(out)


def rtl_logical(s):
    """Видимый текст (после rtl_vis) -> логический; чужой текст возвращается как есть."""
    if not _VLINE or not isinstance(s, str):
        return s
    return "\n".join(_VLINE.get(l, l) for l in s.split("\n"))


def rtl_active():
    return LANG["v"] == "ar" and _RTL["x11"]


def rtl_wrap(s, px, measure):
    """Перенос по словам по ширине px (логический порядок), затем каждая строка - в видимый порядок."""
    out = []
    for line in rtl_logical(s).split("\n"):
        cur = ""
        for w in line.split(" "):
            cand = (cur + " " + w) if cur else w
            if cur and measure(rtl_vis(cand, record=False)) > px:
                out.append(cur)
                cur = w
            else:
                cur = cand
        out.append(cur)
    return rtl_vis("\n".join(out))


def lang_display_names():
    """Пункты списка языков: всегда самоназвания (на X11 арабское - в видимой форме, чтобы буквы соединялись)."""
    return tuple(rtl_vis(n, record=False) if _RTL["x11"] else n for n in LANG_NAMES)


def _rtl_label(w, kw):
    if "text" in kw:
        w._rtl_log = rtl_logical(str(kw["text"]))
    if not rtl_active():
        return
    log = getattr(w, "_rtl_log", "")
    # нечего делать: нет арабского или строка уже видимая и не наша (склейка кусков) - иначе перевернётся дважды
    if not log or not any(_is_r(c) for c in log) or any(0xFB50 <= ord(c) <= 0xFEFF for c in log):
        return
    try:
        wl = w.winfo_fpixels(w.cget("wraplength") or 0)
        if wl <= 0:
            return
        font = w.cget("font")
        if not str(font):
            font = ttk.Style(w).lookup(str(w.cget("style")) or "TLabel", "font") or "TkDefaultFont"
        vis = rtl_wrap(log, wl, lambda s: int(w.tk.call("font", "measure", font, s)))
        w._rtl_orig_conf(text=vis, justify="right")
    except tk.TclError:
        pass


def _install_rtl_hooks():
    """Метки с переносом (wraplength) на X11 переносятся заново по логическому тексту; заголовки окон - логические
    (оконный менеджер сам пишет их справа налево)."""
    for cls in (tk.Label, ttk.Label):
        if cls.__dict__.get("_rtl_patched"):
            continue
        oi, oc = cls.__init__, cls.configure

        def __init__(self, *a, _oi=oi, **kw):
            _oi(self, *a, **kw)
            if "text" in kw or "wraplength" in kw:
                _rtl_label(self, kw)

        def configure(self, cnf=None, _oc=oc, **kw):
            r = _oc(self, cnf, **kw)
            k = dict(cnf) if isinstance(cnf, dict) else {}
            k.update(kw)
            if "text" in k or "wraplength" in k:
                _rtl_label(self, k)
            return r
        cls.__init__ = __init__
        cls.configure = cls.config = configure
        cls._rtl_orig_conf = oc
        cls._rtl_patched = True
    if not getattr(tk.Wm, "_rtl_patched", False):
        ot = tk.Wm.wm_title

        def wm_title(self, string=None, _ot=ot):
            return _ot(self, rtl_logical(string) if string else string)
        tk.Wm.wm_title = tk.Wm.title = wm_title
        tk.Wm._rtl_patched = True


_install_rtl_hooks()


def t(key, *args):
    s = tr_raw(key)
    if args:
        s = s % (tuple(rtl_logical(a) for a in args) if _VLINE else args)
    return rtl_vis(s) if rtl_active() else s


def tc(text):
    """Перевод текста, пришедшего из 3mf_to_printer.py (ошибки, заметки, строки журнала), на язык окна.
    ru - как есть; остальные 8 языков - по шаблонам CORE_TR (нет строки на языке - английская)."""
    lang = LANG["v"]
    if lang == "ru" or not text:
        return text
    out = []
    for line in str(text).split("\n"):
        orig = line
        for pat, reps in CORE_TR:
            line = re.sub(pat, reps.get(lang) or reps["en"], line)
        if line != orig and rtl_active():               # арабский на Linux - в видимый порядок, как и t()
            line = rtl_vis(line)
        out.append(line)
    return "\n".join(out)


# ---------- темы ----------
PALETTES = {
    "light": dict(bg="#dcdad5", fg="#1a1a1a", field="#ffffff", fieldfg="#000000", sel="#4a6984", selfg="#ffffff",
                  btn="#e4e2dd", active="#eeebe7", border="#9e9a91", trough="#c9c5bc", head="#d0cdc6",
                  dis="#8a8a8a", status="#2a3a66", card="#f4f3f0", side="#c9c6bf", sidehov="#bdb9b1", acc="#2f6fb2",
                  accact="#3b7cc2", ok="#1b7f37", warn="#a35d00", info="#2f6fb2", hov="#dce8f6", err="#b00020", banfg="#ffffff",
                  okbg="#dcefe0", newbg="#dcefe0", delbg="#f6d8d4",
                  tags=dict(new="#0a6b0a", upd="#8a5a00", dup="#a00000", skip="#5a5a5a", pc="#4040a0")),
    "dark": dict(bg="#2b2d31", fg="#e4e4e4", field="#1e1f22", fieldfg="#e8e8e8", sel="#3d5a80", selfg="#ffffff",
                 btn="#3a3d42", active="#4a4e55", border="#55595f", trough="#24262a", head="#34373c",
                 dis="#7d7f84", status="#9cc3ff", card="#33363b", side="#232529", sidehov="#2e3136", acc="#4f8fd8",
                 accact="#5f9be0", ok="#6fdc8c", warn="#f0c060", info="#8fb8ea", hov="#24364d", err="#ff8a80", banfg="#1e1e1e",
                 okbg="#25402c", newbg="#25402c", delbg="#4a2b2b",
                 tags=dict(new="#7fd67f", upd="#f0c060", dup="#ff8a80", skip="#a8a8a8", pc="#a9a9ff")),
}
PAL = dict(PALETTES["light"])


# ---------- цвет бренда: md5 названия -> один из 12 цветов (светлая, тёмная тема) ----------
BRAND_PAL = [("#c62828", "#ff7b72"), ("#c45000", "#ffa657"), ("#946200", "#e3c25b"), ("#4f7f00", "#b5e05b"),
             ("#1b7f37", "#6fdc8c"), ("#00796b", "#4fd6c4"), ("#007a9e", "#56cfef"), ("#1f5fbf", "#79b8ff"),
             ("#3b3bbf", "#9a9cff"), ("#7a2fc0", "#c39bff"), ("#a8239a", "#f08bdc"), ("#c2185b", "#ff8fb3")]
BRAND_FIXED = {"generic": ("#6b6b6b", "#a8a8a8"), "creality": ("#4a5a6a", "#9fb3c8")}      # стандартные - спокойные серые


def brand_color(brand, theme):
    """Бренд (строчными, без пробелов по краям) -> md5 -> число % 12 -> цвет из BRAND_PAL (шаг 5 по кругу, чтобы
    соседние номера давали далёкие оттенки). Один бренд - всегда один цвет. Generic/Creality - фиксированные серые."""
    k = (brand or "").strip().lower()
    if not k:
        return None
    pair = BRAND_FIXED.get(k) or BRAND_PAL[(int(hashlib.md5(k.encode("utf-8")).hexdigest()[:8], 16) % 12) * 5 % 12]
    return pair[0 if theme == "light" else 1]


# ---------- настройки ----------
def settings_path():
    if core.WINDOWS:
        base = os.environ.get("APPDATA") or os.path.expanduser("~")
    else:
        base = os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config")
    return os.path.join(base, "3mf_to_printer", "settings.json")


def load_settings():
    try:
        with open(settings_path(), encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


FIL_KEYS = {"id", "brand", "name", "type", "noz", "temp", "tmin", "tmax", "bed", "tex", "flow", "pa", "mvs",
            "in_h", "in_menu", "std"}


def cache_path():
    return os.path.join(os.path.dirname(settings_path()), "filaments_cache.json")


def load_fil_cache():
    """Список филаментов, сохранённый при последнем чтении принтера: (строки, IP, 'ДД.ММ.ГГГГ ЧЧ:ММ') или None."""
    try:
        with open(cache_path(), encoding="utf-8") as f:
            d = json.load(f)
        rows = d["rows"]
        if not (isinstance(rows, list) and all(isinstance(r, dict) and FIL_KEYS <= set(r) for r in rows)):
            return None
        when = core.datetime.datetime.fromisoformat(d["time"]).strftime("%d.%m.%Y %H:%M")
        return rows, str(d.get("ip", "")), when
    except (OSError, ValueError, KeyError, TypeError):
        return None


def save_fil_cache(rows, ip):
    p = cache_path()
    try:
        os.makedirs(os.path.dirname(p), exist_ok=True)
        tmp = p + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(dict(version=1, ip=ip, time=core.datetime.datetime.now().isoformat(timespec="minutes"), rows=rows),
                      f, ensure_ascii=False, indent=1)
        os.replace(tmp, p)
    except OSError:
        pass                                             # кэш - удобство, ошибка записи не мешает работе


def save_settings(d):
    d = {k: v for k, v in d.items() if k != "password"}       # пароль никогда не сохраняется
    p = settings_path()
    try:
        os.makedirs(os.path.dirname(p), exist_ok=True)
        tmp = p + ".tmp"
        with open(tmp, "w", encoding="utf-8", newline="\n") as f:
            json.dump(d, f, ensure_ascii=False, indent=2)
        os.replace(tmp, p)
    except OSError:
        pass


# ---------- SSH_ASKPASS: ssh спрашивает пароль у маленькой программы, она печатает переменную ----------
class AskPass:
    """Временный помощник: печатает переменную CFS_SSH_PW. Сам пароль в файл не попадает."""

    def __init__(self):
        self.dir = tempfile.mkdtemp(prefix="cfs_askpass_")
        py = os.path.join(self.dir, "askpass.py")
        with open(py, "w", encoding="utf-8", newline="\n") as f:
            f.write("import os, sys\nsys.stdout.write(os.environ.get('CFS_SSH_PW', '') + '\\n')\n")
        if core.WINDOWS:
            exe = sys.executable
            if exe.lower().endswith("pythonw.exe"):            # pythonw не пишет в stdout
                cand = exe[:-len("pythonw.exe")] + "python.exe"
                exe = cand if os.path.isfile(cand) else exe
            self.path = os.path.join(self.dir, "askpass.cmd")
            body = '@echo off\r\n"%s" "%s"\r\n' % (exe, py)
            try:
                data = body.encode("oem")                      # cmd.exe читает .cmd в OEM-кодировке (кириллица в путях)
            except (LookupError, UnicodeEncodeError):
                data = body.encode("mbcs", "replace")
            with open(self.path, "wb") as f:
                f.write(data)
        else:
            self.path = os.path.join(self.dir, "askpass.sh")
            with open(self.path, "w", encoding="utf-8", newline="\n") as f:
                f.write('#!/bin/sh\nexec "%s" "%s"\n' % (sys.executable, py))
            os.chmod(self.path, 0o700)

    def env(self, password):
        e = dict(os.environ)
        e.update(SSH_ASKPASS=self.path, SSH_ASKPASS_REQUIRE="force", CFS_SSH_PW=password,
                 PYTHONIOENCODING="utf-8")
        e.setdefault("DISPLAY", ":0")                           # старые ssh зовут askpass только при DISPLAY
        return e

    def cleanup(self):
        try:
            for n in os.listdir(self.dir):
                os.remove(os.path.join(self.dir, n))
            os.rmdir(self.dir)
        except OSError:
            pass


# ---------- свои диалоги вместо tkinter.messagebox (в KDE/XWayland/HiDPI те получаются узкими) ----------
class Dialogs:
    """Те же вызовы, что у messagebox: showinfo/showwarning/showerror/askyesno/askokcancel."""
    ICONS = {"info": ("i", "#2b6cb0"), "warning": ("!", "#b7791f"), "error": ("✖", "#c53030"), "question": ("?", "#2b6cb0")}

    def _show(self, title, message, kind="info", buttons=None, default=0, parent=None):
        buttons = buttons or ((t("ok"), True),)
        parent = parent or tk._default_root
        f = tkfont.nametofont("TkDefaultFont")
        avg = max(6, f.measure("абвгдеёжзийклмнопрстуфхцчшщыэюя abcdefghijklmnopqrstuvwxyz") // 59)
        lines = message.splitlines() or [""]
        chars = max(45, min(70, max(len(l) for l in lines)))   # ширина: 45-70 символов, по длине текста
        top = tk.Toplevel(parent, background=PAL["bg"])
        top.withdraw()
        top.title(title)
        top.transient(parent)
        top.resizable(True, True)
        res = {"v": None}
        body = ttk.Frame(top, padding=(int(avg * 2), int(avg * 1.5)))
        body.pack(fill="both", expand=True)
        sym, color = self.ICONS.get(kind, self.ICONS["info"])
        big = tkfont.Font(family=f.cget("family"), size=int(abs(f.cget("size")) * 2.2) or 20, weight="bold")
        tk.Label(body, text=sym, font=big, fg=color, bg=PAL["bg"]).grid(row=0, column=0, sticky="n", padx=(0, avg * 2))
        txt = tk.Text(body, wrap="word", width=chars, height=1, font=f, relief="flat", borderwidth=0,
                      highlightthickness=0, background=PAL["bg"], foreground=PAL["fg"], cursor="xterm",
                      selectbackground=PAL["sel"], selectforeground=PAL["selfg"], insertbackground=PAL["fg"])
        if rtl_active():                                # арабский на X11: свой перенос и выравнивание вправо
            txt.tag_configure("rtl", justify="right")
            txt.insert("1.0", rtl_wrap(message, f.measure("0") * chars - 4, f.measure), "rtl")
        else:
            txt.insert("1.0", message)
        txt.grid(row=0, column=1, sticky="nsew")
        body.columnconfigure(1, weight=1)
        body.rowconfigure(0, weight=1)
        px_w = f.measure("0") * chars                 # ширина Text в пикселях (width - в символах «0»)
        n = 0                                          # строк после переноса по словам (оценка по шрифту)
        for l in lines:
            cur, k = 0, 1
            for w in l.split(" "):
                ww = f.measure(w + " ")
                if cur and cur + ww > px_w:
                    k, cur = k + 1, 0
                if ww > px_w:                          # слово длиннее строки (путь): переносится по символам
                    k += int(ww // px_w)
                    ww = ww % px_w
                cur += ww
            n += k
        txt.configure(height=max(2, min(n, 22)))
        if n > 22:
            sb = ttk.Scrollbar(body, orient="vertical", command=txt.yview)
            txt.configure(yscrollcommand=sb.set)
            sb.grid(row=0, column=2, sticky="ns")
        txt.configure(state="disabled")              # только чтение, но выделять и копировать можно
        txt.bind("<Control-c>", lambda e: (top.clipboard_clear(), top.clipboard_append(
            txt.get("sel.first", "sel.last") if txt.tag_ranges("sel") else rtl_logical(message))))
        bar = ttk.Frame(body)
        bar.grid(row=1, column=0, columnspan=3, sticky="e", pady=(avg * 2, 0))
        btns = []

        def done(v):
            res["v"] = v
            try:
                top.grab_release()
            except tk.TclError:
                pass
            top.destroy()
        for label, val in buttons:
            b = ttk.Button(bar, text=label, width=max(8, len(label) + 2), command=lambda v=val: done(v))
            b.pack(side="left", padx=avg // 2)
            btns.append(b)
        esc_val = buttons[-1][1] if len(buttons) > 1 else buttons[0][1]
        top.bind("<Return>", lambda e: done(buttons[btns.index(top.focus_get())][1]) if top.focus_get() in btns
                 else done(buttons[default][1]))
        top.bind("<KP_Enter>", lambda e: top.event_generate("<Return>"))
        top.bind("<Escape>", lambda e: done(esc_val))
        top.protocol("WM_DELETE_WINDOW", lambda: done(esc_val))
        top.update_idletasks()                       # по центру главного окна, но не за краем экрана
        w, h = top.winfo_reqwidth(), top.winfo_reqheight()
        try:
            px, py, pw, ph = parent.winfo_rootx(), parent.winfo_rooty(), parent.winfo_width(), parent.winfo_height()
        except Exception:
            px = py = 0; pw, ph = top.winfo_screenwidth(), top.winfo_screenheight()
        x = max(0, min(px + (pw - w) // 2, top.winfo_screenwidth() - w))
        y = max(0, min(py + (ph - h) // 3, top.winfo_screenheight() - h))
        top.geometry("+%d+%d" % (x, y))
        top.minsize(min(w, avg * 40), min(h, 200))
        top.deiconify()
        top.lift()
        try:
            top.wait_visibility()
            top.grab_set()
        except tk.TclError:
            pass
        btns[default].focus_set()
        self.last = top                              # для теста/скриншота
        top.wait_window()
        return res["v"]

    def showinfo(self, title, message, **kw):
        self._show(title, message, "info", parent=kw.get("parent"))

    def showwarning(self, title, message, **kw):
        self._show(title, message, "warning", parent=kw.get("parent"))

    def showerror(self, title, message, **kw):
        self._show(title, message, "error", parent=kw.get("parent"))

    def askyesno(self, title, message, default="yes", **kw):
        return bool(self._show(title, message, "question", ((kw.get("yes") or t("yes"), True), (kw.get("no") or t("no"), False)),
                               0 if default == "yes" else 1, kw.get("parent")))

    def askokcancel(self, title, message, default="ok", **kw):
        return bool(self._show(title, message, "question", ((t("ok"), True), (t("cancel"), False)),
                               0 if default == "ok" else 1, kw.get("parent")))


messagebox = Dialogs()


# ---------- названия для materials.h: только английские буквы, цифры, пробел и - + . / ( ) _ ----------
NAME_CHARS = frozenset("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789 -+./()_")


def name_input_error(s, maxlen=None):
    """None, если название цвета/бренда/материала годится для materials.h и экрана ST7789, иначе переведённый текст."""
    bad = next((c for c in (s or "") if c not in NAME_CHARS), None)
    if bad is not None:
        return t("e_ascii_ch", bad)
    if maxlen and len(s) > maxlen:
        return t("e_name_long", maxlen)
    return None


# ---------- «Добавить цвет»: квадрат S/V + полоса тона, готовые цвета, HEX/R/G/B, имя, вид на ST7789 ----------
class ColorDialog:
    PRESETS = [0xE53935, 0xFB8C00, 0xFDD835, 0x43A047, 0x2E8B57, 0x00ACC1, 0x1E88E5, 0x3949AB, 0x8E24AA, 0xD81B60,
               0x6D4C41, 0x757575, 0xFFFFFF, 0x000000, 0xFFD54F, 0x80CBC4, 0xB39DDB, 0xF48FB1, 0xA1887F, 0x90A4AE]

    def __init__(self, app, items, names_ok, mat_title="PLA", mat_id="90001", start=None):
        """items - текущие цвета [[0xRRGGBB, имя, состояние], ...] без помеченных на удаление."""
        import colorsys
        self.cs = colorsys
        self.app, self.items, self.names_ok = app, items, names_ok
        self.mat_title, self.mat_id = mat_title, mat_id
        P, T = PAL, t
        top = self.top = tk.Toplevel(app.root)
        top.withdraw()
        top.title(T("cd_title"))
        top.configure(background=P["bg"])
        top.transient(app.root)
        cw = app.char_w
        ls = tkfont.nametofont("TkDefaultFont").metrics("linespace")
        self.W, self.H = cw * 28, int(cw * 19)
        self._lock = False
        self.cur = None
        if start is None:                                  # первый готовый цвет, которого ещё нет в списке
            have = {it[0] for it in items}
            start = next((c for c in self.PRESETS if c not in have), 0x2E8B57)
        body = ttk.Frame(top, padding=(18, 12, 18, 14))
        body.pack(fill="both", expand=True)
        ttk.Label(body, text=T("cd_title"), style="H1.TLabel").grid(row=0, column=0, columnspan=2, sticky="w", pady=(0, 8))
        # левая колонка: квадрат, тон, готовые, системная палитра
        L = ttk.Frame(body)
        L.grid(row=1, column=0, sticky="nw", padx=(0, 20))
        self.sv = tk.Canvas(L, width=self.W, height=self.H, highlightthickness=1, highlightbackground=P["border"],
                            borderwidth=0, cursor="crosshair")
        self.sv.pack(anchor="w")
        self.sv_img = tk.PhotoImage(width=self.W, height=self.H)
        self.sv_item = self.sv.create_image(0, 0, image=self.sv_img, anchor="nw")
        r = max(5, ls // 3)
        self.sv_mark = self.sv.create_oval(0, 0, 2 * r, 2 * r, outline="#ffffff", width=2)
        self.sv_mark2 = self.sv.create_oval(0, 0, 2 * r + 2, 2 * r + 2, outline="#000000", width=1)
        self.mr = r
        hh = max(12, ls - 2)
        self.hue = tk.Canvas(L, width=self.W, height=hh, highlightthickness=1, highlightbackground=P["border"],
                             borderwidth=0, cursor="sb_h_double_arrow")
        self.hue.pack(anchor="w", pady=(6, 0))
        self.hue_img = tk.PhotoImage(width=self.W, height=hh)
        row = "{" + " ".join("#%02x%02x%02x" % tuple(int(v * 255) for v in colorsys.hsv_to_rgb(x / float(self.W - 1), 1, 1))
                             for x in range(self.W)) + "}"
        self.hue_img.put(" ".join([row] * hh))
        self.hue.create_image(0, 0, image=self.hue_img, anchor="nw")
        self.hue_mark = self.hue.create_rectangle(0, 0, 4, hh + 2, outline="#000000", fill="#ffffff", width=1)
        self.hh = hh
        for ev in ("<Button-1>", "<B1-Motion>"):
            self.sv.bind(ev, self._sv_click)
            self.hue.bind(ev, self._hue_click)
        ttk.Label(L, text=T("cd_presets"), style="Dim.TLabel").pack(anchor="w", pady=(8, 2))
        pr = ttk.Frame(L)
        pr.pack(anchor="w")
        sz = max(18, int(ls * 1.2))
        for i, c in enumerate(self.PRESETS):
            b = tk.Frame(pr, width=sz, height=sz, background="#%06X" % c, highlightthickness=1,
                         highlightbackground=P["border"], cursor="hand2")
            b.grid(row=i // 10, column=i % 10, padx=1, pady=1)
            b.bind("<Button-1>", lambda e, c=c: self.set_color(c, "preset"))
        ttk.Button(L, text=T("cd_system"), command=self.system_pick).pack(anchor="w", pady=(8, 0))
        # правая колонка
        R = ttk.Frame(body)
        R.grid(row=1, column=1, sticky="nw")
        g = ttk.Frame(R)
        g.pack(anchor="w", fill="x")
        ttk.Label(g, text="HEX").grid(row=0, column=0, sticky="w", padx=(0, 8))
        self.v_hex = tk.StringVar()
        self.e_hex = ttk.Entry(g, textvariable=self.v_hex, width=9)
        self.e_hex.grid(row=0, column=1, sticky="w")
        rgbf = ttk.Frame(g)
        rgbf.grid(row=0, column=2, sticky="w", padx=(12, 0))
        self.v_rgb = []
        for k, nm in enumerate("RGB"):
            ttk.Label(rgbf, text=nm, style="Dim.TLabel").pack(side="left", padx=(6 if k else 0, 2))
            v = tk.StringVar()
            sp = ttk.Spinbox(rgbf, from_=0, to=255, width=4, textvariable=v, command=lambda: self._rgb_changed())
            sp.pack(side="left")
            self.v_rgb.append(v)
        ttk.Label(g, text=T("cd_name")).grid(row=1, column=0, sticky="w", padx=(0, 8), pady=(8, 0))
        self.v_name = tk.StringVar()
        vcmd = (top.register(self._name_ok), "%P")
        self.e_name = ttk.Entry(g, textvariable=self.v_name, width=16, validate="key", validatecommand=vcmd)
        self.e_name.grid(row=1, column=1, columnspan=2, sticky="w", pady=(8, 0))
        self.l_namehint = ttk.Label(R, text="", style="DimSm.TLabel", justify="left")
        self.l_namehint.pack(anchor="w", pady=(4, 0), padx=(cw * 6, 0))
        if not names_ok:
            self.e_name.state(["disabled"])
        self.l_scr = ttk.Label(R, text="", style="DimSm.TLabel")
        self.l_scr.pack(anchor="w", pady=(12, 2))
        self.PW, self.PH = cw * 36, int(ls * 8.2)
        self.pv = tk.Canvas(R, width=self.PW, height=self.PH, background="#000000", highlightthickness=3,
                            highlightbackground="#3a3a3a", borderwidth=0)
        self.pv.pack(anchor="w")
        self.l_near = ttk.Label(R, text="", style="Ok.TLabel", justify="left")
        self.l_near.pack(anchor="w", pady=(8, 0))
        self.l_pos = ttk.Label(R, text="", style="DimSm.TLabel", justify="left")
        self.l_pos.pack(anchor="w", pady=(2, 0))
        for lb in (self.l_near, self.l_pos, self.l_namehint):
            lb.configure(wraplength=self.PW)
        bar = ttk.Frame(body)
        bar.grid(row=2, column=0, columnspan=2, sticky="e", pady=(14, 0))
        ttk.Button(bar, text=T("cancel"), command=self.close).pack(side="left", padx=(0, 8))
        self.b_ok = ttk.Button(bar, text=T("cd_add"), style="Accent.TButton", command=self.ok)
        self.b_ok.pack(side="left")
        self.v_hex.trace_add("write", lambda *a: self._hex_changed())
        for v in self.v_rgb:
            v.trace_add("write", lambda *a: self._rgb_changed())
        self.v_name.trace_add("write", lambda *a: self._update_info())
        top.bind("<Return>", lambda e: self.ok())
        top.bind("<KP_Enter>", lambda e: self.ok())
        top.bind("<Escape>", lambda e: self.close())
        top.protocol("WM_DELETE_WINDOW", self.close)
        self._hue_drawn = None
        self.set_color(start, "init")
        top.update_idletasks()
        w, h = top.winfo_reqwidth(), top.winfo_reqheight()
        rt = app.root
        x = max(0, min(rt.winfo_rootx() + (rt.winfo_width() - w) // 2, top.winfo_screenwidth() - w))
        y = max(0, min(rt.winfo_rooty() + (rt.winfo_height() - h) // 3, top.winfo_screenheight() - h))
        top.geometry("+%d+%d" % (x, y))
        top.deiconify()
        try:
            top.grab_set()
        except tk.TclError:
            pass
        (self.e_name if names_ok else self.e_hex).focus_set()

    # --- цвет ---
    def _draw_sv(self, h):
        if self._hue_drawn == h:
            return
        self._hue_drawn = h
        step = 2                                         # картинка вдвое мельче и растянута: быстро и без заметной ступеньки
        w, hh = (self.W + step - 1) // step, (self.H + step - 1) // step
        small = tk.PhotoImage(width=w, height=hh)
        hsv = self.cs.hsv_to_rgb
        rows = []
        for y in range(hh):
            v = 1 - y / float(hh - 1)
            rows.append("{" + " ".join("#%02x%02x%02x" % tuple(int(q * 255 + 0.5) for q in hsv(h, x / float(w - 1), v))
                                       for x in range(w)) + "}")
        small.put(" ".join(rows))
        self.sv_img = small.zoom(step, step)
        self.sv.itemconfigure(self.sv_item, image=self.sv_img)

    def set_color(self, c, src=""):
        c = int(c) & 0xFFFFFF
        self.cur = c
        r, g, b = (c >> 16) & 255, (c >> 8) & 255, c & 255
        if src not in ("sv", "hue"):
            h, s, v = self.cs.rgb_to_hsv(r / 255.0, g / 255.0, b / 255.0)
            if s == 0 and src != "init":
                h = getattr(self, "h", h)
            self.h, self.s, self.v = h, s, v
        self._lock = True
        try:
            if src != "hex":
                self.v_hex.set("#%06X" % c)
            if src != "rgb":
                for var, val in zip(self.v_rgb, (r, g, b)):
                    var.set(str(val))
        finally:
            self._lock = False
        self._draw_sv(self.h)
        x, y = self.s * (self.W - 1), (1 - self.v) * (self.H - 1)
        m = self.mr
        self.sv.coords(self.sv_mark, x - m, y - m, x + m, y + m)
        self.sv.coords(self.sv_mark2, x - m - 1, y - m - 1, x + m + 1, y + m + 1)
        hx = self.h * (self.W - 1)
        self.hue.coords(self.hue_mark, hx - 2, 0, hx + 2, self.hh + 1)
        self._update_info()

    def _sv_click(self, e):
        self.s = min(1.0, max(0.0, e.x / float(self.W - 1)))
        self.v = min(1.0, max(0.0, 1 - e.y / float(self.H - 1)))
        self._from_hsv("sv")

    def _hue_click(self, e):
        self.h = min(1.0, max(0.0, e.x / float(self.W - 1)))
        self._from_hsv("hue")

    def _from_hsv(self, src):
        r, g, b = (int(q * 255 + 0.5) for q in self.cs.hsv_to_rgb(self.h, self.s, self.v))
        self.set_color((r << 16) | (g << 8) | b, src)

    def _hex_changed(self):
        if self._lock:
            return
        s = self.v_hex.get().strip().lstrip("#")
        if re.fullmatch(r"[0-9A-Fa-f]{6}", s):
            self.set_color(int(s, 16), "hex")

    def _rgb_changed(self):
        if self._lock:
            return
        try:
            r, g, b = (int(v.get()) for v in self.v_rgb)
        except ValueError:
            return
        if all(0 <= q <= 255 for q in (r, g, b)):
            self.set_color((r << 16) | (g << 8) | b, "rgb")

    def system_pick(self):
        from tkinter import colorchooser
        res = colorchooser.askcolor(color="#%06X" % self.cur, parent=self.top, title=t("cd_title"))
        if res and res[1]:
            self.set_color(int(res[1].lstrip("#")[:6], 16), "system")

    def _name_ok(self, new):
        """validatecommand поля «Имя»: недопустимый символ (кириллица, диакритика, иероглифы, | " \\ ...) не вводится,
        вставка с такими символами отклоняется целиком; под полем - переведённая подсказка."""
        e = name_input_error(new, core.COLOR_NAME_MAX)
        if e is None:
            return True
        self.name_err = e
        try:
            self.l_namehint.configure(text=e, style="WarnB.TLabel")
            self.top.bell()
        except tk.TclError:
            pass
        return False

    # --- подписи, вид на экране, проверка повтора ---
    def _update_info(self):
        T, P = t, PAL
        c = self.cur
        if c is None:
            return
        name = self.v_name.get().strip() if self.names_ok else ""
        self.name_err = None
        self.l_namehint.configure(text=T("cd_namehint", len(self.v_name.get())) if self.names_ok else T("cd_nonames"),
                                  style="DimSm.TLabel")
        c565 = core.rgb565(c)
        self.l_scr.configure(text=T("cd_screen", core.hex6(c565)))
        pv, W, H = self.pv, self.PW, self.PH
        pv.delete("all")
        ls = tkfont.nametofont("TkDefaultFont").metrics("linespace")
        n = len(self.items) + 1
        pad = ls // 2 + 4
        pv.create_text(pad, pad, text=self.mat_title, anchor="nw", fill="#ffffff", font=self.app.f_h2)
        pv.create_text(pad, pad + int(ls * 1.3), text="%s · %s" % (self.mat_id, T("cd_colno", n, n)), anchor="nw",
                       fill="#bbbbbb", font=self.app.f_sm)
        strip = [it[0] for it in self.items[-5:]] + [c]
        sw = (W - 2 * pad - 5 * 8) // 6
        sh = int(ls * 1.7)
        y0 = pad + int(ls * 2.7)
        for i, cc in enumerate(strip):
            x0 = pad + i * (sw + 8)
            last = i == len(strip) - 1
            pv.create_rectangle(x0, y0, x0 + sw, y0 + sh, fill=core.hex6(core.rgb565(cc)),
                                outline="#ffffff" if last else "", width=3 if last else 0)
        by = y0 + sh + int(ls * 0.8)
        pv.create_rectangle(pad, by, W - pad, by + int(ls * 1.9), fill=core.hex6(c565), outline="")
        lum = 0.299 * ((c565 >> 16) & 255) + 0.587 * ((c565 >> 8) & 255) + 0.114 * (c565 & 255)
        pv.create_text(W // 2, by + int(ls * 0.95), text="%s  %s" % (name or "Custom", core.hex6(c)),
                       fill="#000000" if lum > 140 else "#ffffff", font=self.app.f_h2)
        cols = [it[0] for it in self.items]
        idx, d = core.nearest_color(c, cols)
        self.dup = False
        if idx is None:
            self.l_near.configure(text=T("cd_first"), style="Ok.TLabel")
        else:
            it = self.items[idx]
            who = "№%d %s %s" % (idx + 1, it[1] or "Custom", core.hex6(it[0]))
            if d == 0:
                self.dup = True
                self.l_near.configure(text=T("cd_dup", who), style="WarnB.TLabel")
            elif d < 24:
                self.l_near.configure(text=T("cd_close", who), style="WarnB.TLabel")
            else:
                self.l_near.configure(text=T("cd_new", who), style="Ok.TLabel")
        self.l_pos.configure(text=T("cd_pos", n))
        self.b_ok.state(["disabled"] if self.dup else ["!disabled"])

    def ok(self):
        if self.dup or self.cur is None:
            return
        name = self.v_name.get().strip() if self.names_ok else ""
        e = name_input_error(name, core.COLOR_NAME_MAX)            # проверка перед сохранением
        if e:
            self.l_namehint.configure(text=e, style="WarnB.TLabel")
            return messagebox.showerror(t("cd_title"), e, parent=self.top)
        c = self.cur
        self.close()
        self.app.add_color(c, name)

    def close(self):
        try:
            self.top.grab_release()
        except tk.TclError:
            pass
        self.top.destroy()
        if getattr(self.app, "color_dlg", None) is self:
            self.app.color_dlg = None




def open_folder(path):
    try:
        if core.WINDOWS:
            os.startfile(path)                                   # noqa
        elif sys.platform == "darwin":
            subprocess.Popen(["open", path])
        else:
            subprocess.Popen(["xdg-open", path])
    except Exception as e:
        messagebox.showerror(t("app"), t("e_open", path, e))


_N3MF = {}


def count_3mf(path):
    """Сколько разных филаментов в проекте .3mf (для таблицы проектов); '—' если не читается."""
    try:
        key = (path, os.path.getmtime(path))
        if key not in _N3MF:
            with zipfile.ZipFile(path) as z:
                cfg = json.loads(z.read("Metadata/project_settings.config").decode("utf-8"))
            _N3MF[key] = str(len(set(cfg.get("filament_settings_id") or [])))
        return _N3MF[key]
    except Exception:
        return "—"


class ProjList:
    """Список проектов (как у Listbox: insert/get/delete/curselection/size). Данные живут в App, вид - таблица/зона."""

    def __init__(self, app):
        self.app, self.items = app, []

    def get(self, first=0, last=None):
        return tuple(self.items)

    def size(self):
        return len(self.items)

    def insert(self, index, *paths):
        for p in paths:
            q = os.path.normpath(p) if p else p
            if q and q not in self.items:
                self.items.append(q)
        self.app.proj_changed()

    def delete(self, first, last=None):
        n = len(self.items)
        idx = lambda x: n - 1 if x == "end" else int(x)
        a = idx(first)
        b = a if last is None else idx(last)
        del self.items[a:b + 1]
        self.app.proj_changed()

    def curselection(self):
        tv = getattr(self.app, "ptree", None)
        if tv is None or not tv.winfo_exists():
            return ()
        return tuple(sorted(int(i) for i in tv.selection()))


class Nav:
    """Страницы бокового меню с методами как у Notebook (select/tabs/tab/index) - для совместимости с тестами."""

    def __init__(self, app):
        self.app = app

    def _key(self, w):
        keys = self.app.PAGE_KEYS
        if isinstance(w, int):
            return keys[w]
        if w in keys:
            return w
        for k, fr in self.app.pages.items():
            if fr is w or str(fr) == str(w):
                return k
        raise KeyError(w)

    def tabs(self):
        return [self.app.pages[k] for k in self.app.PAGE_KEYS]

    def tab(self, w, option="text"):
        return t("nav_" + self._key(w))

    def index(self, w):
        return self.app.PAGE_KEYS.index(self._key(w))

    def select(self, w=None):
        if w is None:
            return self.app.pages.get(self.app.page)
        self.app.show_page(self._key(w))


class App:
    OPTS = ("keep", "clean", "lock", "rmprint", "reboot", "hupd")

    def __init__(self, root):
        self.root = root
        self.q = queue.Queue()
        self.busy = False
        self.R = None            # последний план
        self.ctx = None          # dict(bdir, stamp, remote, ...)
        self.askpass = AskPass()
        S = self.S = load_settings()
        LANG["v"] = S.get("lang") if S.get("lang") in LANG_CODES else detect_system_lang()   # первый запуск - язык системы
        _RTL["x11"] = str(root.tk.call("tk", "windowingsystem")) == "x11"
        # переменные живут дольше виджетов - окно можно пересобрать (смена языка/темы) без потери ввода
        self.ip = tk.StringVar(value=S.get("ip") or core.DEF_IP)
        self.user = tk.StringVar(value=S.get("user") or "root")
        self.pw = tk.StringVar(value=DEFAULT_PW)                   # не сохраняется
        # профиль прошивки фиксирован (FIXED_PROFILE): свой лимит Flash и СВОЙ ключ пути в настройках, поэтому Nano- и
        # Optiboot-приложения на одном ПК не перебивают путь друг другу (язык, тема, принтер - общие)
        self.fw_key = FIXED_PROFILE
        _hs = S.get(HPATH_KEY) or ""
        if not (_hs and os.path.isfile(_hs)):           # сохранённого пути нет - берём встроенный скетч проекта
            _hs = core.SKETCH_H_FOR.get(self.fw_key) or core.SKETCH_H or app_sketch_h() or _hs
        self.hpaths = {self.fw_key: _hs}
        self.hpath = tk.StringVar(value=self.hpaths[self.fw_key])
        self.hpath.trace_add("write", lambda *a: self.hpaths.__setitem__(self.fw_key, self.hpath.get().strip()))
        defaults = dict(keep=False, clean=True, lock=True, rmprint=False, reboot=False, hupd=True)
        self.opt = {k: tk.BooleanVar(value=bool(S.get(k, v))) for k, v in defaults.items()}
        self.keep, self.clean, self.lock = self.opt["keep"], self.opt["clean"], self.opt["lock"]
        self.rmprint, self.reboot, self.hupd = self.opt["rmprint"], self.opt["reboot"], self.opt["hupd"]
        self.theme = S.get("theme") if S.get("theme") in PALETTES else detect_system_theme()   # первый запуск - тема системы
        self.bkdir = tk.StringVar(value=S.get("backup_dir") or BACKUP_BASE)
        self.status = tk.StringVar()
        self.bdir_var = tk.StringVar()
        self.items, self.logtext = [], ""
        self.fil_rows, self.fil_src = None, None                   # вкладка «Филаменты»: строки и источник
        self.fil_q, self.fil_noz = tk.StringVar(), tk.StringVar()
        self.fil_std = tk.BooleanVar(value=bool(S.get("fil_std", False)))   # «Показывать стандартные» (по умолчанию выключено)
        cached = load_fil_cache()                                  # при запуске сразу показываем прошлое чтение принтера
        if cached:
            self.fil_rows, self.fil_src = cached[0], ("f_src_cache", cached[1], cached[2])
        self.fil_sort = ("id", False)
        self.fil_count = tk.StringVar()
        self.fil_q.trace_add("write", lambda *a: self.fil_fill())
        self.lst = ProjList(self)                                  # проекты .3mf (переживают пересборку окна)
        self.nb = Nav(self)
        self.pages, self.page, self._page_keep = {}, None, "up"
        self.drag_hover, self.uploaded, self.h_written, self.ping = False, None, None, None
        for v in list(self.opt.values()) + [self.hpath]:
            v.trace_add("write", self.update_state)                # любая правка после проверки - проверка устарела
        self._ping_gen, self._ping_after, self.pinging, self.mux_hosts, self._reboot_until = 0, None, False, set(), None
        for v in (self.ip, self.user):
            v.trace_add("write", self._printer_changed)
        self.pw.trace_add("write", self._pw_changed)
        self._init_dnd()
        if not self.dnd:
            self.logtext += t("l_dnd_off", self.dnd_err) + "\n"
        self._style()
        self._build()
        sw, sh = root.winfo_screenwidth(), root.winfo_screenheight()   # размер окна от шрифта, не больше экрана
        w, h = min(self.char_w * 180, sw - 40), min(self.row_h * 34, sh - 80)
        # окно целиком на экране: слева не уезжает за край (иначе меню обрезано слева)
        root.geometry("%dx%d+%d+%d" % (w, h, max(0, (sw - w) // 2), max(0, (sh - h) // 3)))
        root.minsize(min(self.char_w * 80, sw - 40), min(self.row_h * 20, sh - 80))
        root.after(600, self._keep_on_screen)
        root.protocol("WM_DELETE_WINDOW", self.on_close)
        self._after = root.after(100, self._poll)
        if not os.environ.get("CFS_NO_AUTOPING"):               # при запуске сразу проверить связь (в фоне, окно не ждёт)
            root.after(300, lambda: self.start_ping(auto=True))

    # ---------- настройки ----------
    def _keep_on_screen(self):
        """Если оконный менеджер поставил окно левым краем за экран (широкое окно, HiDPI) - сдвинуть и сузить."""
        try:
            r = self.root
            x, y, w = r.winfo_rootx(), r.winfo_rooty(), r.winfo_width()
            sw = r.winfo_screenwidth()
            if x < 0 or x + w > sw:
                nw = min(w, sw - 20)
                r.geometry("%dx%d+%d+%d" % (nw, r.winfo_height(), max(0, (sw - nw) // 2), max(0, y)))
        except tk.TclError:
            pass

    def save(self):
        d = dict(self.S)
        d.update(load_settings())            # ключи другой программы (Nano/Optiboot на одном ПК) не затираем устаревшей копией
        d.update(theme=self.theme, lang=LANG["v"], backup_dir=self.bkdir.get().strip() or BACKUP_BASE,
                 ip=self.ip.get().strip(), user=self.user.get().strip())
        d[HPATH_KEY] = self.hpaths.get(self.fw_key, "")
        d.update({k: v.get() for k, v in self.opt.items()})
        d["fil_std"] = bool(self.fil_std.get())
        self.S = d
        save_settings(d)

    def _printer_changed(self, *_a):
        self.ping = None
        self._ping_gen += 1                                     # результат старой проверки уже не про этот принтер
        self.pinging = False
        self.update_state()
        self.refresh_pc()
        self._ping_later()

    def _pw_changed(self, *_a):
        if self.ping and self.ping[0] in ("needpw", "fail"):  # пароль поменяли после неудачи - проверить заново
            self.ping = None
            self._ping_gen += 1
            self.pinging = False
        self.refresh_pc()
        self._ping_later()

    PING_DEBOUNCE, PING_RETRY = 1500, 15000                    # мс: пауза после правки IP/пароля; повтор, пока принтер перезагружается

    def _ping_later(self, ms=None):
        """Повторная проверка связи после правки IP/пользователя/пароля - с задержкой (пока печатают)."""
        if os.environ.get("CFS_NO_AUTOPING"):
            return
        ms = self.PING_DEBOUNCE if ms is None else ms
        if self._ping_after:
            try:
                self.root.after_cancel(self._ping_after)
            except tk.TclError:
                pass
        self._ping_after = self.root.after(ms, lambda: self.start_ping(auto=True))

    def backup_base(self):
        return os.path.expanduser(self.bkdir.get().strip() or BACKUP_BASE)

    # ---------- оформление: размеры от шрифта (HiDPI), цвета от темы ----------
    def _style(self):
        PAL.clear(); PAL.update(PALETTES[self.theme])
        P = PAL
        st = ttk.Style(self.root)
        want = "clam"            # и в Windows: карточки, меню и акцентная кнопка требуют настраиваемой темы
        if want in st.theme_names():
            st.theme_use(want)
        f = tkfont.nametofont("TkDefaultFont")
        ls = f.metrics("linespace")                          # высота строки шрифта в пикселях
        self.row_h = int(ls * 1.4) + 4
        self.char_w = max(6, f.measure("0"))
        self.mono = tkfont.nametofont("TkFixedFont")
        if want == "clam":
            st.configure(".", background=P["bg"], foreground=P["fg"], fieldbackground=P["field"],
                         bordercolor=P["border"], lightcolor=P["bg"], darkcolor=P["border"],
                         troughcolor=P["trough"], selectbackground=P["sel"], selectforeground=P["selfg"],
                         insertcolor=P["fieldfg"], arrowcolor=P["fg"])
            st.map(".", foreground=[("disabled", P["dis"])])
            st.configure("TButton", background=P["btn"], foreground=P["fg"])
            st.map("TButton", background=[("pressed", P["sel"]), ("active", P["active"]), ("disabled", P["bg"])],
                   foreground=[("disabled", P["dis"])])
            st.configure("TEntry", fieldbackground=P["field"], foreground=P["fieldfg"])
            st.map("TEntry", fieldbackground=[("readonly", P["field"])])
            st.configure("TCombobox", fieldbackground=P["field"], foreground=P["fieldfg"], background=P["btn"],
                         arrowcolor=P["fg"])
            st.map("TCombobox", fieldbackground=[("readonly", P["field"])], foreground=[("readonly", P["fieldfg"])],
                   selectbackground=[("readonly", P["field"])], selectforeground=[("readonly", P["fieldfg"])])
            st.configure("TCheckbutton", background=P["bg"], foreground=P["fg"], indicatorbackground=P["field"],
                         indicatorforeground=P["fieldfg"])
            st.map("TCheckbutton", background=[("active", P["bg"])],
                   indicatorbackground=[("pressed", P["sel"]), ("selected", P["field"])])
            st.configure("TLabelframe", background=P["bg"], bordercolor=P["border"])
            st.configure("TLabelframe.Label", background=P["bg"], foreground=P["fg"])
            st.configure("TNotebook", background=P["bg"], bordercolor=P["border"])
            st.configure("TNotebook.Tab", background=P["btn"], foreground=P["fg"], bordercolor=P["border"])
            st.map("TNotebook.Tab", background=[("selected", P["active"])], foreground=[("selected", P["fg"])])
            st.configure("Treeview", background=P["field"], fieldbackground=P["field"], foreground=P["fieldfg"])
            st.map("Treeview", background=[("selected", P["sel"])], foreground=[("selected", P["selfg"])])
            st.configure("Treeview.Heading", background=P["head"], foreground=P["fg"])
            st.map("Treeview.Heading", background=[("active", P["active"])])
            st.configure("TScrollbar", background=P["btn"], troughcolor=P["trough"], arrowcolor=P["fg"],
                         bordercolor=P["border"])
            st.map("TScrollbar", background=[("active", P["active"])])
            st.configure("TPanedwindow", background=P["bg"])
            st.configure("Sash", background=P["border"])
        st.configure("Treeview", rowheight=self.row_h, font=f)
        st.configure("Treeview.Heading", font=tkfont.nametofont("TkHeadingFont"), padding=(4, int(ls * 0.25)))
        if want == "clam":
            ind = max(12, int(ls * 0.8))
            st.configure("TCheckbutton", indicatorsize=ind, indicatormargin=(2, 2, int(ls * 0.4), 2))
        st.configure("Status.TLabel", foreground=P["status"])
        s0, fam = f.cget("size"), f.cget("family")

        def fs(k):
            v = max(1, int(round(abs(s0 or 10) * k)))
            return -v if (s0 or 10) < 0 else v
        self.f_h1 = tkfont.Font(root=self.root, family=fam, size=fs(1.45), weight="bold")
        self.f_h2 = tkfont.Font(root=self.root, family=fam, size=fs(1.1), weight="bold")
        self.f_sm = tkfont.Font(root=self.root, family=fam, size=fs(0.9))
        self.f_b = tkfont.Font(root=self.root, family=fam, size=fs(1.0), weight="bold")
        C = P["card"]
        for name, kw in (("H1.TLabel", dict(font=self.f_h1)), ("Dim.TLabel", dict(foreground=P["dis"])),
                         ("DimSm.TLabel", dict(foreground=P["dis"], font=self.f_sm)), ("Info.TLabel", dict(foreground=P["info"])),
                         ("InfoB.TLabel", dict(foreground=P["info"], font=self.f_b)), ("WarnB.TLabel", dict(foreground=P["warn"], font=self.f_b)),
                         ("ErrB.TLabel", dict(foreground=P["err"], font=self.f_b)),
                         ("Ok.TLabel", dict(foreground=P["ok"])), ("OkB.TLabel", dict(foreground=P["ok"], font=self.f_b)),
                         ("Card.TFrame", dict(background=C)), ("Card.TLabel", dict(background=C, foreground=P["fg"])),
                         ("CardH.TLabel", dict(background=C, foreground=P["fg"], font=self.f_h2)),
                         ("CardDim.TLabel", dict(background=C, foreground=P["dis"])),
                         ("CardDimSm.TLabel", dict(background=C, foreground=P["dis"], font=self.f_sm)),
                         ("CardWarn.TLabel", dict(background=C, foreground=P["warn"])),
                         ("CardWarnH.TLabel", dict(background=C, foreground=P["warn"], font=self.f_h2)),
                         ("CardOk.TLabel", dict(background=C, foreground=P["ok"])),
                         ("CardOkH.TLabel", dict(background=C, foreground=P["ok"], font=self.f_h2)),
                         ("CardErr.TLabel", dict(background=C, foreground=P["err"])),
                         ("CardInfoB.TLabel", dict(background=C, foreground=P["info"], font=self.f_b)),
                         ("Card.TCheckbutton", dict(background=C, foreground=P["fg"]))):
            st.configure(name, **kw)
        st.map("Card.TCheckbutton", background=[("active", C), ("disabled", C)], foreground=[("disabled", P["dis"])],
               indicatorbackground=[("disabled", P["bg"]), ("pressed", P["sel"]), ("selected", P["field"])])
        st.configure("Accent.TButton", background=P["acc"], foreground="#ffffff", font=self.f_h2, bordercolor=P["acc"],
                     padding=(self.char_w * 2, int(ls * 0.35)))
        st.map("Accent.TButton", background=[("disabled", P["btn"]), ("pressed", P["accact"]), ("active", P["accact"])],
               foreground=[("disabled", P["dis"])], bordercolor=[("disabled", P["border"])])
        self.root.configure(background=P["bg"])
        # выпадающий список Combobox и обычные tk-виджеты берут цвета из базы опций
        for k, v in (("*TCombobox*Listbox.background", P["field"]), ("*TCombobox*Listbox.foreground", P["fieldfg"]),
                     ("*TCombobox*Listbox.selectBackground", P["sel"]), ("*TCombobox*Listbox.selectForeground", P["selfg"]),
                     ("*Toplevel.background", P["bg"])):
            self.root.option_add(k, v)

    def _tkcolors(self, w):
        P = PAL
        w.configure(background=P["field"], foreground=P["fieldfg"], selectbackground=P["sel"],
                    selectforeground=P["selfg"], highlightbackground=P["border"], highlightcolor=P["sel"])
        if isinstance(w, tk.Text):
            w.configure(insertbackground=P["fieldfg"])

    # ---------- окно: боковое меню + страницы ----------
    PAGE_KEYS = ("up", "fil", "mh", "bk", "log", "set")
    PAGE_ICONS = {"up": "⇪", "fil": "▤", "mh": "◧", "bk": "⟲", "log": "≡", "set": "⚙"}

    @staticmethod
    def _fit(text, font, width):
        """Текст в ширину width пикселей: не влезает - обрезать с «…» справа."""
        if font.measure(text) <= width:
            return text
        while text and font.measure(text + "…") > width:
            text = text[:-1]
        return text.rstrip() + "…"

    def _build(self):
        T, P = t, PAL
        self.root.title(T("app"))
        cw = self.char_w
        # --- боковое меню ---
        sw_ = self.side_w = cw * 27                               # ширина меню фиксирована: окно сужается за счёт основной части
        wl = sw_ - 30                                             # длинный текст в меню переносится, а не обрезается
        side = self.side = tk.Frame(self.root, background=P["side"], width=sw_)
        side.pack(side="left", fill="y")
        side.pack_propagate(False)
        tk.Label(side, text=T("app_short"), font=self.f_h1, bg=P["side"], fg=P["fg"], anchor="w", justify="left",
                 wraplength=wl).pack(fill="x", padx=14, pady=(14, 0))
        tk.Label(side, text="SparkX i7 · CFS", font=self.f_sm, bg=P["side"], fg=P["dis"], anchor="w", justify="left",
                 wraplength=wl).pack(fill="x", padx=14, pady=(0, 12))
        self.nav_w = {}
        for k in self.PAGE_KEYS:
            lb = tk.Label(side, text=self._fit("  %s   %s" % (self.PAGE_ICONS[k], T("nav_" + k)), tkfont.nametofont("TkDefaultFont"), sw_ - 36),
                          anchor="w", bg=P["side"], fg=P["fg"],
                          padx=8, pady=int(self.row_h * 0.3), cursor="hand2")
            lb.pack(fill="x", padx=8, pady=1)
            lb.bind("<Button-1>", lambda e, k=k: self.show_page(k))
            lb.bind("<Enter>", lambda e, k=k: self._nav_hover(k, True))
            lb.bind("<Leave>", lambda e, k=k: self._nav_hover(k, False))
            self.nav_w[k] = lb
        pc = tk.Frame(side, background=P["side"])
        pc.pack(side="bottom", fill="x", padx=14, pady=14)
        tk.Label(pc, text=T("pc_title"), font=self.f_h2, bg=P["side"], fg=P["fg"], anchor="w").pack(fill="x")
        self.pc_ip = tk.Label(pc, bg=P["side"], anchor="w", justify="left", wraplength=wl)
        self.pc_ip.pack(fill="x")
        self.pc_user = tk.Label(pc, bg=P["side"], fg=P["dis"], font=self.f_sm, anchor="w", justify="left", wraplength=wl)
        self.pc_user.pack(fill="x")
        self.pc_lock = tk.Label(pc, bg=P["side"], fg=P["dis"], font=self.f_sm, anchor="w", justify="left", wraplength=wl)
        self.pc_lock.pack(fill="x")
        self.pc_pwbtn = ttk.Button(pc, text=T("pc_pwbtn"), command=self.goto_pw)   # видна только при «нужен пароль»
        self.b_reboots = [ttk.Button(pc, text=T("reboot_short"), command=self.on_reboot)]
        self.b_reboots[0].pack(anchor="w", pady=(6, 0))
        # --- основная часть ---
        main = ttk.Frame(self.root)
        main.pack(side="left", fill="both", expand=True)
        sb = ttk.Frame(main)
        sb.pack(side="bottom", fill="x")
        ttk.Separator(sb, orient="horizontal").pack(fill="x")
        ttk.Label(sb, textvariable=self.status, style="Status.TLabel").pack(side="left", padx=12, pady=3)
        self.pages = {}
        for k in self.PAGE_KEYS:
            fr = ttk.Frame(main, padding=(18, 12, 18, 8))
            self.pages[k] = fr
        self.fil_tab = self.pages["fil"]
        self._page_up(self.pages["up"])
        self._page_fil(self.pages["fil"])
        self._page_mh(self.pages["mh"])
        self._page_bk(self.pages["bk"])
        self._page_log(self.pages["log"])
        self._page_set(self.pages["set"])
        for i, k in enumerate(self.PAGE_KEYS):
            self.root.bind("<Control-Key-%d>" % (i + 1), lambda e, k=k: self.show_page(k))
        self.page = None
        self.show_page(getattr(self, "_page_keep", "up"))
        if self.R:
            self.show(self.R, self.ctx, keep_state=True)
        elif not self.status.get() or self.status.get() in t_all("st_ready"):
            self.status.set(T("st_ready"))
        self.bdir_var.set(self.bdir_var.get() or T("bk_label", self.backup_base()))
        self.update_state()
        if self.busy:
            self.set_busy(True)

    def _nav_hover(self, k, on):
        if k != self.page and self.nav_w.get(k) is not None and self.nav_w[k].winfo_exists():
            self.nav_w[k].configure(background=PAL["sidehov"] if on else PAL["side"])

    def show_page(self, k):
        if k not in self.pages:
            return
        if self.page and self.page in self.pages:
            self.pages[self.page].pack_forget()
        self.page = self._page_keep = k
        self.pages[k].pack(fill="both", expand=True)
        for kk, lb in self.nav_w.items():
            on = kk == k
            lb.configure(background=PAL["acc"] if on else PAL["side"], foreground="#ffffff" if on else PAL["fg"],
                         font=self.f_h2 if on else tkfont.nametofont("TkDefaultFont"))
        if k == "bk":
            self.refresh_bk()
        elif k == "mh":
            self.refresh_mh()

    def _header(self, parent, title, sub):
        ttk.Label(parent, text=title, style="H1.TLabel").pack(anchor="w")
        lb = ttk.Label(parent, text=sub, style="Dim.TLabel")
        lb.pack(anchor="w", fill="x", pady=(0, 8))
        parent.bind("<Configure>", lambda e: lb.configure(wraplength=max(200, e.width - 40)), add="+")

    def _card(self, parent, title=None, **pk):
        c = tk.Frame(parent, background=PAL["card"], highlightthickness=1, highlightbackground=PAL["border"],
                     highlightcolor=PAL["border"], padx=12, pady=8)
        c.pack(fill="x", **pk)
        if title:
            ttk.Label(c, text=title, style="CardH.TLabel").pack(anchor="w", pady=(0, 6))
        return c

    # --- 1. Заливка 3MF ---
    def _page_up(self, pg):
        T = t
        self._header(pg, T("nav_up"), T("up_sub"))
        c1 = self.proj_card = self._card(pg)
        hr = ttk.Frame(c1, style="Card.TFrame")
        hr.pack(fill="x", pady=(0, 6))
        ttk.Label(hr, text=T("c_proj"), style="CardH.TLabel").pack(side="left")
        self.b_del3 = ttk.Button(hr, text=T("remove"), command=self.del_3mf)
        self.b_del3.pack(side="right")
        ttk.Button(hr, text=T("add"), command=self.add_3mf).pack(side="right", padx=(0, 6))
        self.proj_body = ttk.Frame(c1, style="Card.TFrame")
        self.proj_body.pack(fill="x")
        self.refresh_proj_view()
        c2 = self._card(pg, pady=10)
        ttk.Label(c2, text=T("c_opts"), style="CardH.TLabel").pack(anchor="w", pady=(0, 4))
        g = ttk.Frame(c2, style="Card.TFrame")
        g.pack(fill="x")
        cbs = [ttk.Checkbutton(g, text=T("o_" + k), variable=self.opt[k], style="Card.TCheckbutton", command=self.save)
               for k in ("keep", "clean", "rmprint", "lock", "hupd", "reboot")]
        self.opt_cbs, self._opt_cols = cbs, None

        def reflow(e=None):                                       # узкое окно / крупный шрифт: 3 -> 2 -> 1 колонка
            cw_ = max(c.winfo_reqwidth() for c in cbs) + 24
            n = max(1, min(3, (g.winfo_width() or cw_ * 3) // cw_))
            if n == self._opt_cols:
                return
            self._opt_cols = n
            for i, c in enumerate(cbs):
                c.grid(row=i // n, column=i % n, sticky="w", padx=(0, 24), pady=1)
            for i in range(3):
                g.columnconfigure(i, weight=1 if i < n else 0)
        reflow()
        g.bind("<Configure>", reflow, add="+")
        # действия - внизу (pack до таблицы, чтобы не уехали за край при маленьком окне)
        act = ttk.Frame(pg)
        act.pack(side="bottom", fill="x", pady=(10, 0))
        self.b_check = ttk.Button(act, text=T("check"), command=self.on_check)
        self.b_check.pack(side="left")
        self.chk_lbl = ttk.Label(act, text="")
        self.chk_lbl.pack(side="left", padx=10)
        self.b_apply = ttk.Button(act, text=T("apply"), style="Accent.TButton", command=self.on_apply)
        self.b_apply.pack(side="right")
        self.hint_lbl = ttk.Label(act, text="")
        self.hint_lbl.pack(side="right", padx=12)
        act.bind("<Configure>", lambda e: (self.chk_lbl.configure(wraplength=max(120, int(e.width * 0.36))),
                                           self.hint_lbl.configure(wraplength=max(100, int(e.width * 0.22)))), add="+")
        c3 = tk.Frame(pg, background=PAL["card"], highlightthickness=1, highlightbackground=PAL["border"], padx=12, pady=8)
        c3.pack(fill="both", expand=True)
        hr = ttk.Frame(c3, style="Card.TFrame")
        hr.pack(fill="x", pady=(0, 6))
        ttk.Label(hr, text=T("c_prev"), style="CardH.TLabel").pack(side="left")
        self.pv_tag = ttk.Label(hr, text="", style="CardWarn.TLabel")
        self.pv_tag.pack(side="left", padx=(10, 0))
        self.pv_sum = ttk.Label(hr, text="", style="CardDim.TLabel")
        self.pv_sum.pack(side="left", padx=(10, 0))
        self.pv_banner = tk.Label(c3, bg=PAL["warn"], fg=PAL["banfg"], anchor="w", justify="left", padx=8, pady=4)
        c3.bind("<Configure>", lambda e: self.pv_banner.configure(wraplength=max(200, e.width - 40)), add="+")
        self.pv_stack = ttk.Frame(c3, style="Card.TFrame")
        self.pv_stack.pack(fill="both", expand=True)
        self.pv_place = tk.Label(self.pv_stack, text="", bg=PAL["field"], fg=PAL["dis"], justify="center",
                                 highlightthickness=1, highlightbackground=PAL["border"])
        ft = self.pv_tree = ttk.Frame(self.pv_stack, style="Card.TFrame")
        self.tree = ttk.Treeview(ft, columns=("what", "id", "detail"), show="tree headings", height=6)
        self.tree.heading("#0", text=T("h_mat"))
        self.tree.heading("what", text=T("h_what"))
        self.tree.heading("id", text="ID")
        self.tree.heading("detail", text=T("h_detail"))
        cw = self.char_w
        self.tree.column("#0", width=cw * 24, minwidth=cw * 10, stretch=False)
        self.tree.column("what", width=cw * 24, minwidth=cw * 8, stretch=False)
        self.tree.column("id", width=cw * 8, minwidth=cw * 6, anchor="center", stretch=False)
        self.tree.column("detail", width=cw * 70, minwidth=cw * 20, stretch=True)
        sb = ttk.Scrollbar(ft, orient="vertical", command=self.tree.yview)
        hsb = ttk.Scrollbar(ft, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=sb.set, xscrollcommand=hsb.set)
        self.tree.grid(row=0, column=0, sticky="nsew")
        sb.grid(row=0, column=1, sticky="ns")
        hsb.grid(row=1, column=0, sticky="ew")
        ft.rowconfigure(0, weight=1)
        ft.columnconfigure(0, weight=1)
        self.tree.bind("<<TreeviewSelect>>", self.on_select)
        self.details = tk.Text(ft, height=2, wrap="word", font=tkfont.nametofont("TkDefaultFont"), relief="flat", highlightthickness=0)
        self._tkcolors(self.details)
        self.details.configure(background=PAL["card"], foreground=PAL["fg"])
        self.details.grid(row=2, column=0, columnspan=2, sticky="ew", pady=(4, 0))
        self.details.configure(state="disabled")

    def refresh_proj_view(self):
        """Список проектов: пустой - зона «перетащи сюда», иначе таблица (файл, папка, филаментов)."""
        body = getattr(self, "proj_body", None)
        if body is None or not body.winfo_exists():
            return
        for w in body.winfo_children():
            w.destroy()
        P, T = PAL, t
        hover = self.drag_hover
        c1 = self.proj_card
        c1.configure(highlightbackground=P["acc"] if hover else P["border"], highlightcolor=P["acc"] if hover else P["border"],
                     highlightthickness=2 if hover else 1)
        items = self.lst.get(0, "end")
        self.ptree = None
        if not items:
            h = int(self.row_h * 3.6)
            cv = tk.Canvas(body, height=h, background=P["hov"] if hover else P["field"], highlightthickness=0)
            cv.pack(fill="x")
            big, sm = self.f_h2, self.f_sm

            def draw(_e=None):
                cv.delete("all")
                w = cv.winfo_width()
                col = P["acc"] if hover else P["border"]
                cv.create_rectangle(4, 4, w - 4, h - 4, outline=col, width=3 if hover else 2, dash=() if hover else (6, 4))
                if hover:
                    cv.create_text(w / 2, h / 2, text="⇩  " + T("dz_hover"), fill=P["acc"], font=big)
                else:
                    cv.create_text(w / 2, h / 2 - self.row_h * 0.4, text=T("dz_text" if self.dnd else "dz_text_nodnd"), fill=P["fg"], font=big)
                    cv.create_text(w / 2, h / 2 + self.row_h * 0.5, text=T("dz_sub"), fill=P["dis"], font=sm)
            cv.bind("<Configure>", draw)
            cv.bind("<Double-Button-1>", lambda e: self.add_3mf())
            self.b_del3.state(["disabled"])
            return
        if not self.busy:
            self.b_del3.state(["!disabled"])
        tv = self.ptree = ttk.Treeview(body, columns=("file", "dir", "n"), show="headings", height=min(4, max(2, len(items))),
                                       selectmode="extended")
        cw = self.char_w
        for c, key, w, a in (("file", "pj_file", 32, "w"), ("dir", "pj_dir", 40, "w"), ("n", "pj_n", 13, "center")):
            tv.heading(c, text=T(key))
            tv.column(c, width=cw * w, anchor=a, stretch=c == "dir", minwidth=cw * 6)
        for i, p in enumerate(items):
            tv.insert("", "end", iid=str(i), values=(os.path.basename(p), os.path.dirname(p), count_3mf(p)))
        tv.pack(fill="x")
        tv.bind("<Delete>", lambda e: self.del_3mf())
        if hover:
            ttk.Label(body, text="⇩  " + T("dz_hover"), style="CardInfoB.TLabel").pack(anchor="w", pady=(4, 0))
        elif self.dnd:
            ttk.Label(body, text=T("pj_more"), style="CardDimSm.TLabel").pack(anchor="w", pady=(4, 0))

    # --- 2. Филаменты ---
    def _page_fil(self, pg):
        self._build_fil(pg)

    # --- 3. materials.h ---
    # --- 3. Arduino: путь к materials.h (фиксированный лимит Flash) + две вкладки («Обновления материалов», «Цвета в прошивке») ---
    def _page_mh(self, pg):
        T, P = t, PAL
        self._header(pg, T("nav_mh"), T("mh_sub"))
        c = self._card(pg)
        g = ttk.Frame(c, style="Card.TFrame")
        g.pack(fill="x")
        g.columnconfigure(1, weight=1)
        ttk.Label(g, text=T("mh_file"), style="Card.TLabel").grid(row=0, column=0, sticky="w")
        e = ttk.Entry(g, textvariable=self.hpath)
        e.grid(row=0, column=1, sticky="ew", padx=8)
        e.bind("<FocusOut>", lambda ev: self.save())
        e.bind("<Return>", lambda ev: self.save())
        rb = ttk.Frame(g, style="Card.TFrame")
        rb.grid(row=0, column=2, sticky="e")
        ttk.Button(rb, text=T("mh_pick"), command=self.pick_h).pack(side="left")
        self.b_hreset = ttk.Button(rb, text=T("mh_reset"), command=self.reset_h)
        self.b_hreset.pack(side="left", padx=(6, 0))
        r2 = ttk.Frame(c, style="Card.TFrame")
        r2.pack(fill="x", pady=(4, 0))
        self.mh_badge = tk.Label(r2, text=T("mh_badge"), bg=P["okbg"], fg=P["ok"], font=self.f_sm, padx=6, pady=1)
        self.mh_info = ttk.Label(r2, text="", style="CardDimSm.TLabel")
        self.mh_info.pack(side="left")
        self.mh_nopath = ttk.Label(c, text=T("mh_nopath"), style="CardDimSm.TLabel")
        c.bind("<Configure>", lambda ev: (self.mh_info.configure(wraplength=max(200, ev.width - 260)),
                                          self.mh_nopath.configure(wraplength=max(200, ev.width - 30))), add="+")
        # вкладки
        tb = ttk.Frame(pg)
        tb.pack(fill="x", pady=(10, 0))
        self.mh_tabs = {}
        for k in ("upd", "col"):
            f = tk.Frame(tb, background=P["bg"], cursor="hand2")
            f.pack(side="left", padx=(0, self.char_w * 3))
            row = tk.Frame(f, background=P["bg"])
            row.pack(side="top", pady=(0, 3))
            lb = tk.Label(row, text="", background=P["bg"], foreground=P["fg"], cursor="hand2")
            lb.pack(side="left")
            bd = tk.Label(row, text="", background=P["warn"], foreground=P["banfg"], font=self.f_sm, padx=4, cursor="hand2")
            ul = tk.Frame(f, background=P["bg"], height=3)
            ul.pack(side="top", fill="x")
            for w in (f, row, lb, bd):
                w.bind("<Button-1>", lambda ev, k=k: self.mh_show(k))
            self.mh_tabs[k] = (lb, bd, ul)
        ttk.Separator(pg, orient="horizontal").pack(fill="x")
        self.mh_body = {"upd": ttk.Frame(pg), "col": ttk.Frame(pg)}
        self._mh_upd(self.mh_body["upd"])
        self._mh_col(self.mh_body["col"])
        self.mh_show(getattr(self, "mh_tab", "upd"))
        self.hpath.trace_add("write", lambda *a: self.refresh_mh())

    def fw_label(self, k=None):
        return t("fw_" + (k or self.fw_key))

    def _log_sync(self, sync=None):
        """В журнал: что стало с соседними скетчами после записи materials.h."""
        for sp, st, info in (core.LAST_SYNC if sync is None else sync):
            if st == "synced":
                self.logln(t("l_sync_synced", sp, info))
            elif st == "same":
                self.logln(t("l_sync_same", sp))
            elif st == "diverged":
                self.logln(t("l_sync_diverged", sp))
            else:
                self.logln(t("l_sync_error", sp, info))

    def _warn_sync(self, sync=None):
        """Окно-предупреждение, если какой-то соседний скетч отличался и не был изменён."""
        bad = [sp for sp, st, info in (core.LAST_SYNC if sync is None else sync) if st in ("diverged", "error")]
        if bad:
            messagebox.showwarning(t("app"), t("w_sync_div", "\n".join(bad)))

    def mh_show(self, k):
        if getattr(self, "mh_body", None) is None or not self.mh_body[k].winfo_exists():
            return
        self.mh_tab = k
        for kk, fr in self.mh_body.items():
            if kk == k:
                fr.pack(fill="both", expand=True)
            else:
                fr.pack_forget()
        self._mh_tab_labels()
        if k == "col":
            self.load_colors()

    def _mh_tab_labels(self):
        P = PAL
        for kk, (lb, bd, ul) in self.mh_tabs.items():
            on = kk == getattr(self, "mh_tab", "upd")
            if kk == "upd":
                lb.configure(text=t("mh_tab_upd"))
                n = core.h_summary(self.R)[0] + core.h_summary(self.R)[1] if (self.R and self.R.get("h_changed")) else 0
                bd.configure(text=str(n))
                if n:
                    bd.pack(side="left", padx=(6, 0))
                else:
                    bd.pack_forget()
            else:
                lb.configure(text=t("mh_tab_col", self.col_count()))
            lb.configure(foreground=P["fg"] if on else P["dis"], font=self.f_h2 if on else tkfont.nametofont("TkDefaultFont"))
            ul.configure(background=P["acc"] if on else P["bg"])

    def _mh_upd(self, pg):
        T = t
        c = self._card(pg, pady=(10, 0))
        self.mh_cb = ttk.Checkbutton(c, text=T("o_hupd2"), variable=self.hupd, style="Card.TCheckbutton", command=self.save)
        self.mh_cb.pack(anchor="w")
        s = self._card(pg, pady=10)
        self.mh_st1 = ttk.Label(s, text="", style="CardH.TLabel")
        self.mh_st1.pack(anchor="w")
        self.mh_st2 = ttk.Label(s, text="", style="CardDim.TLabel")
        self.mh_st2.pack(anchor="w", fill="x")
        s.bind("<Configure>", lambda e: (self.mh_st2.configure(wraplength=max(200, e.width - 30)),
                                         self.mh_st1.configure(wraplength=max(200, e.width - 30))), add="+")
        bar = ttk.Frame(pg)
        bar.pack(side="bottom", fill="x", pady=(10, 0))
        self.b_hcopy = ttk.Button(bar, text=T("copy"), command=self.copy_h)
        self.b_hcopy.pack(side="left")
        self.b_hupd = ttk.Button(bar, text=T("mh_update"), command=self.on_h_update)
        self.b_hupd.pack(side="left", padx=6)
        self.mh_hint = ttk.Label(bar, text="")
        self.mh_hint.pack(side="left", padx=8)
        tc_ = tk.Frame(pg, background=PAL["card"], highlightthickness=1, highlightbackground=PAL["border"], padx=12, pady=8)
        tc_.pack(fill="both", expand=True)
        ttk.Label(tc_, text=T("mh_lines"), style="CardH.TLabel").pack(anchor="w", pady=(0, 6))
        fr = ttk.Frame(tc_, style="Card.TFrame")
        fr.pack(fill="both", expand=True)
        self.htext = tk.Text(fr, height=8, font=self.mono, wrap="none", relief="flat", highlightthickness=1)
        self._tkcolors(self.htext)
        self.htext.tag_configure("add", foreground=PAL["tags"]["new"])
        hs = ttk.Scrollbar(fr, orient="vertical", command=self.htext.yview)
        self.htext.configure(yscrollcommand=hs.set)
        self.htext.pack(side="left", fill="both", expand=True)
        hs.pack(side="left", fill="y")

    # --- «Цвета в прошивке»: COLORS[] и COLOR_NAMES[] выбранного materials.h ---
    def _mh_col(self, pg):
        T, P = t, PAL
        hr = ttk.Frame(pg)
        hr.pack(fill="x", pady=(10, 6))
        self.b_cadd = ttk.Button(hr, text=T("col_add"), command=self.add_color_dlg)
        self.b_cadd.pack(side="left")
        self.b_cdel = ttk.Button(hr, text=T("col_del"), command=self.del_color_sel)
        self.b_cdel.pack(side="left", padx=6)
        self.col_cnt = ttk.Label(hr, text="", style="Dim.TLabel")
        self.col_cnt.pack(side="right")
        bot = ttk.Frame(pg)
        bot.pack(side="bottom", fill="x", pady=(10, 0))
        self.col_unsaved = ttk.Label(bot, text="", style="Dim.TLabel")
        self.col_unsaved.pack(side="left", padx=(0, 10))
        self.b_cundo = ttk.Button(bot, text=T("col_undo"), command=self.col_revert)
        self.b_cundo.pack(side="left")
        self.b_csave = ttk.Button(bot, text=T("col_save"), style="Accent.TButton", command=self.col_save)
        self.b_csave.pack(side="right")
        bot.bind("<Configure>", lambda e: self.col_unsaved.configure(wraplength=max(200, e.width - self.char_w * 48)), add="+")
        card = tk.Frame(pg, background=P["card"], highlightthickness=1, highlightbackground=P["border"], padx=10, pady=8)
        card.pack(fill="both", expand=True)
        self.col_dnd_hint = ttk.Label(card, text=T("col_dnd"), style="Card.TLabel")
        self.col_dnd_hint.pack(anchor="w", fill="x", pady=(0, 2))
        self.col_warn = ttk.Label(card, text="", style="CardWarn.TLabel")      # расчёт флеша > лимита (показ по требованию)
        self.col_hint = ttk.Label(card, text="", style="CardDimSm.TLabel")
        self.col_hint.pack(anchor="w", fill="x", pady=(0, 4))
        card.bind("<Configure>", lambda e: (self.col_hint.configure(wraplength=max(200, e.width - 30)),
                                            self.col_warn.configure(wraplength=max(200, e.width - 30))), add="+")
        wrap = tk.Frame(card, background=P["card"])
        wrap.pack(fill="both", expand=True)
        cv = self.col_cv = tk.Canvas(wrap, background=P["card"], highlightthickness=0, borderwidth=0)
        sb = ttk.Scrollbar(wrap, orient="vertical", command=cv.yview)
        cv.configure(yscrollcommand=sb.set)
        cv.pack(side="left", fill="both", expand=True)
        self.col_sb = sb
        self.col_grid = tk.Frame(cv, background=P["card"])
        win = cv.create_window(0, 0, window=self.col_grid, anchor="nw")

        def cv_conf(e):
            cv.itemconfigure(win, width=e.width)
            self._col_scroll()
        cv.bind("<Configure>", cv_conf)
        self.col_grid.bind("<Configure>", lambda e: self._col_scroll())

        def wheel(e):
            if self.col_sb.winfo_ismapped():
                cv.yview_scroll(-1 if (getattr(e, "num", 0) == 4 or getattr(e, "delta", 0) > 0) else 1, "units")
        for w in (cv, self.col_grid):
            w.bind("<Enter>", lambda e: (cv.bind_all("<MouseWheel>", wheel), cv.bind_all("<Button-4>", wheel),
                                         cv.bind_all("<Button-5>", wheel)))
            w.bind("<Leave>", lambda e: (cv.unbind_all("<MouseWheel>"), cv.unbind_all("<Button-4>"), cv.unbind_all("<Button-5>")))
        f = tkfont.nametofont("TkDefaultFont")
        self.f_strike = tkfont.Font(root=self.root, family=f.cget("family"), size=f.cget("size"), overstrike=1)
        self.f_strike_sm = tkfont.Font(root=self.root, family=f.cget("family"), size=self.f_sm.cget("size"), overstrike=1)
        self.f_idx = tkfont.Font(root=self.root, family=f.cget("family"), size=self.f_sm.cget("size"), weight="bold")
        self.col_tiles = []
        self._cdrag = None
        self.col_ins = []                         # линия-индикатор места вставки (I: вертикаль + «шляпки»)
        for _ in range(3):
            self.col_ins.append(tk.Frame(self.col_grid, background=P["acc"], borderwidth=0, highlightthickness=0))
        if not getattr(self, "_col_esc_bound", False):
            self.root.bind("<Escape>", lambda e: self._col_drag_end(drop=False), add="+")
            self._col_esc_bound = True
        self.refresh_colors()

    def _col_scroll(self):
        cv = self.col_cv
        if not cv.winfo_exists():
            return
        cv.configure(scrollregion=(0, 0, cv.winfo_width(), self.col_grid.winfo_reqheight()))
        need = self.col_grid.winfo_reqheight() > cv.winfo_height() + 2
        if need and not self.col_sb.winfo_ismapped():
            self.col_sb.pack(side="left", fill="y")
        elif not need and self.col_sb.winfo_ismapped():
            self.col_sb.pack_forget()
            cv.yview_moveto(0)

    # данные цветов: self.col_items = [[0xRRGGBB, имя, None|"del"|"new"], ...], прочитаны из self.col_path
    def col_count(self):
        return len([1 for it in getattr(self, "col_items", []) if it[2] != "del"])

    def col_dirty(self):
        return any(it[2] for it in getattr(self, "col_items", [])) or self.col_moved()

    def col_moved(self):
        """Порядок перетаскиванием изменён: итоговый список (без удалённых) не равен «как в файле + новые в конце»."""
        items = getattr(self, "col_items", [])
        exp = [it for it in getattr(self, "col_orig", []) if it[2] != "del"] + [it for it in items if it[2] == "new"]
        return [id(it) for it in items if it[2] != "del"] != [id(it) for it in exp]

    def _col_init(self):
        if not hasattr(self, "col_items"):
            self.col_path, self.col_items, self.col_sel, self.col_err = None, [], None, None
            self.col_names_ok, self.col_mtime, self.col_text = False, None, ""
            self.col_orig = []

    def load_colors(self, force=False):
        self._col_init()
        hp = self.hpath.get().strip()
        if not force and hp == self.col_path and (self.col_dirty() or self.col_mtime == self._mtime(hp)):
            return                     # тот же файл: не изменился или есть свои несохранённые правки (запись проверит дату)
        if self.col_dirty() and hp != self.col_path:
            self.logln(t("l_col_dropped", self.col_path))
        self.col_path, self.col_items, self.col_sel, self.col_err = hp, [], None, None
        self.col_names_ok, self.col_mtime, self.col_text = False, None, ""
        self.col_orig = []
        if hp:
            try:
                with open(hp, encoding="utf-8-sig") as fh:
                    self.col_text = fh.read()
                cols, names = core.parse_colors(self.col_text)
                self.col_names_ok = names is not None
                self.col_items = [[c, (names[i] if names else ""), None] for i, c in enumerate(cols)]
                self.col_orig = list(self.col_items)           # те же объекты: по ним видно, что порядок изменён
                self.col_mtime = self._mtime(hp)
            except FileNotFoundError:
                self.col_err = t("col_nofile", hp)
            except (OSError, UnicodeDecodeError, core.CoreError) as e:
                self.col_err = t("col_err", tc(str(e)))
        self.refresh_colors()

    @staticmethod
    def _mtime(p):
        try:
            return os.path.getmtime(p) if p else None
        except OSError:
            return None

    def refresh_colors(self):
        if getattr(self, "col_grid", None) is None or not self.col_grid.winfo_exists():
            return
        T, P = t, PAL
        self._col_init()
        if getattr(self, "_cdrag", None):
            self._col_drag_end(drop=False, refresh=False)
        for w in self.col_tiles:
            w.destroy()
        self.col_tiles = []
        hp = self.hpath.get().strip()
        if not hp:
            hint = T("col_nopath")
        elif self.col_err:
            hint = self.col_err
        else:
            hint = T("col_hint") + ("" if self.col_names_ok else "  " + T("col_nonames"))
        self.col_hint.configure(text=hint, style="CardDimSm.TLabel" if (hp and not self.col_err) else "CardWarn.TLabel")
        num = 0
        for k, it in enumerate(self.col_items):
            if it[2] != "del":
                num += 1
            w = self._col_tile(k, it, num if it[2] != "del" else None)
            w.grid(row=k // 7, column=k % 7, sticky="nsew", padx=2, pady=2)
            self.col_tiles.append(w)
        for cc in range(7):
            self.col_grid.columnconfigure(cc, weight=1, uniform="col")
        n0 = len([1 for it in self.col_items if it[2] != "new"])
        n1 = self.col_count()
        fin = [it for it in self.col_items if it[2] != "del"]
        est = self.col_flash_est(fin)                   # расчёт флеша прошивки: только предупреждает, не блокирует
        if est is not None and self.col_items:
            line, warn, zone = self.flash_msgs(est)
            self.col_cnt.configure(text=T("col_cnt", n0, n1, line),
                                   style={"ok": "Dim.TLabel", "near": "WarnB.TLabel", "over": "ErrB.TLabel"}[zone])
        else:
            warn, zone = "", "ok"
            self.col_cnt.configure(text="", style="Dim.TLabel")
        if hp and not self.col_err and warn:
            self.col_warn.configure(text=warn, style="CardWarn.TLabel" if zone == "near" else "CardErr.TLabel")
            if not self.col_warn.winfo_ismapped():
                self.col_warn.pack(anchor="w", fill="x", pady=(0, 2), before=self.col_hint)
        else:
            self.col_warn.configure(text="")
            self.col_warn.pack_forget()
        add = [it for it in self.col_items if it[2] == "new"]
        dl = [it for it in self.col_items if it[2] == "del"]
        moved = self.col_moved()
        if add or dl or moved:
            nm = lambda it: it[1] or core.hex6(it[0])
            parts = []
            if add:
                parts.append(T("col_plus", len(add), ", ".join(nm(i) for i in add[:4]) + ("…" if len(add) > 4 else "")))
            if dl:
                parts.append(T("col_minus", len(dl), ", ".join(nm(i) for i in dl[:4]) + ("…" if len(dl) > 4 else "")))
            if moved:
                parts.append(T("col_moved"))
            self.col_unsaved.configure(text="●  " + T("col_unsaved", ", ".join(parts)), style="WarnB.TLabel")
        else:
            self.col_unsaved.configure(text=T("col_clean") if self.col_items else "", style="Dim.TLabel")
        ok = bool(hp and not self.col_err and self.col_items is not None and self.col_mtime is not None)
        self.b_cadd.state(["!disabled"] if ok and n1 < core.COLOR_MAX else ["disabled"])
        sel = self.col_sel if self.col_sel is not None and self.col_sel < len(self.col_items) else None
        self.b_cdel.state(["!disabled"] if (ok and sel is not None and self.col_items[sel][2] != "del") else ["disabled"])
        dirty = self.col_dirty()
        self.b_cundo.state(["!disabled"] if dirty else ["disabled"])
        self.b_csave.state(["!disabled"] if (dirty and ok and n1 > 0) else ["disabled"])
        if getattr(self, "mh_tabs", None):
            self._mh_tab_labels()
        self.root.after_idle(self._col_scroll)

    def flash_msgs(self, est, profile=None):
        """Для профиля прошивки: (строка «Flash (Nano): ~X / 30 720 Б (запас ~Y Б)», предупреждение или '', зона ok/near/over).
        Ничего не блокирует."""
        k = profile or self.fw_key
        pr = core.FIRMWARE_PROFILES[k]
        f, left = core.fmt_bytes, pr["limit"] - est
        tail = t("fl_left", f(left)) if left >= 0 else t("fl_over_by", f(-left))
        line = t("fl_line", pr["label"], f(est), f(pr["limit"]), tail)
        zone = core.flash_zone(est, k)
        warn = (t("fl_nano_over", f(core.NANO_FLASH_LIMIT)) if zone == "over"
                else t("fl_nano_near", f(core.NANO_FLASH_LIMIT), f(left)) if zone == "near" else "")
        return line, warn, zone

    def flash_block(self, est):
        """Абзац для окон подтверждения: выбранная прошивка, строка расчёта против её лимита и предупреждение."""
        if est is None:
            return ""
        line, warn, _ = self.flash_msgs(est)
        return "\n\n" + t("mh_fw") + ": " + self.fw_label() + "\n" + line + ("\n" + warn if warn else "")

    def col_flash_est(self, fin=None):
        """Расчёт флеша для materials.h с текущим (несохранённым) списком цветов, или None, если файл не прочитан."""
        if not getattr(self, "col_text", ""):
            return None
        if fin is None:
            fin = [it for it in self.col_items if it[2] != "del"]
        try:
            v, m = core.parse_h(self.col_text)
        except Exception:
            return None
        return core.estimate_flash_bytes(v, m, [it[0] for it in fin], [it[1] for it in fin] if self.col_names_ok else None)

    def _col_tile(self, k, it, num):
        P = PAL
        c, name, stt = it
        sel = k == self.col_sel
        bg = P["delbg"] if stt == "del" else P["newbg"] if stt == "new" else P["field"]
        hl = P["acc"] if sel else P["border"]
        f = tk.Frame(self.col_grid, background=bg, highlightthickness=2 if sel else 1, highlightbackground=hl,
                     highlightcolor=hl, padx=3, pady=2, cursor="hand2")
        ls = tkfont.nametofont("TkDefaultFont").metrics("linespace")
        sw_w, sw_h = int(ls * 1.2), int(ls * 1.75)
        sw = tk.Canvas(f, width=sw_w, height=sw_h, background=core.hex6(c), highlightthickness=1,
                       highlightbackground="#888888", cursor="hand2")
        lum = 0.299 * ((c >> 16) & 255) + 0.587 * ((c >> 8) & 255) + 0.114 * (c & 255)
        sw.create_text(sw_w // 2 + 1, sw_h // 2 + 1, text=str(num if num else k + 1), font=self.f_idx,
                       fill="#000000" if lum > 140 else "#ffffff")
        if stt == "del":
            sw.create_line(0, 0, sw_w + 2, sw_h + 2, fill=P["err"], width=2)
        sw.grid(row=0, column=0, rowspan=2, padx=(0, 5), sticky="w")
        full = name or "Custom"
        dfont = tkfont.nametofont("TkDefaultFont")
        nfont = self.f_strike if stt == "del" else dfont
        nl = tk.Label(f, text=full, background=bg, anchor="w", width=1, font=nfont, cursor="hand2",
                      foreground=P["err"] if stt == "del" else (P["dis"] if not name else P["fg"]))
        nl.grid(row=0, column=1, sticky="ew")
        gr = tk.Label(f, text="⋮⋮", background=bg, foreground=P["dis"], font=self.f_sm, cursor="fleur", padx=1)
        gr.grid(row=0, column=2, sticky="ne")
        f.col_grip = gr
        if stt == "del":
            sl = tk.Label(f, text=t("col_restore"), background=bg, foreground=P["err"], font=self.f_sm, anchor="w",
                          width=1, cursor="hand2")
            sl.bind("<Button-1>", lambda e, k=k: self.col_toggle(k))
        else:
            sl = tk.Label(f, text=core.hex6(c), background=bg, font=self.f_sm, anchor="w", width=1, cursor="hand2",
                          foreground=P["ok"] if stt == "new" else P["dis"])
            sl.bind("<Button-1>", lambda e, k=k: self.col_select(k))
        sl.grid(row=1, column=1, sticky="ew")
        if sel and stt != "del":
            x = tk.Label(f, text="✕", background=bg, foreground=P["err"], font=self.f_b, cursor="hand2", padx=2)
            x.grid(row=1, column=2, sticky="e")
            x.bind("<Button-1>", lambda e, k=k: self.col_toggle(k))
            f.col_x = x
        f.columnconfigure(1, weight=1)
        drag = [f, sw, nl, gr] + ([sl] if stt != "del" else [])
        for w in drag:                    # клик (без сдвига) = выбор; сдвиг ≥ 5 px = перетаскивание
            w.bind("<ButtonPress-1>", lambda e, k=k: self._col_press(e, k))
            w.bind("<B1-Motion>", self._col_motion)
            w.bind("<ButtonRelease-1>", self._col_release)
        f.col_name, f.col_sub, f.col_drag = nl, sl, drag

        small = self.f_strike_sm if stt == "del" else self.f_sm

        def fit(e, nl=nl, full=full, font=nfont, small=small):
            w = max(10, e.width - sw_w - 20 - gr.winfo_reqwidth())   # длинное имя: сначала мельче шрифт, и только потом «…»
            if font.measure(full) <= w:
                nl.configure(text=full, font=font)
            else:
                nl.configure(text=self._fit(full, small, w), font=small)
        f.bind("<Configure>", fit, add="+")
        return f

    def col_select(self, k):
        self.col_sel = None if self.col_sel == k else k
        self.refresh_colors()

    # ---------- перетаскивание цветов мышью (порядок = порядок на экране станции и в COLORS[]) ----------
    DRAG_PX = 5                                    # порог: меньше - это клик (выбор), больше - перетаскивание

    def _col_press(self, e, k):
        self._cdrag = dict(k=k, x0=e.x_root, y0=e.y_root, x=e.x_root, y=e.y_root, on=False, w=e.widget,
                           ins=None, ghost=None, tick=None)
        return "break"

    def _col_motion(self, e):
        d = self._cdrag
        if not d:
            return
        d["x"], d["y"] = e.x_root, e.y_root
        if not d["on"]:
            if max(abs(e.x_root - d["x0"]), abs(e.y_root - d["y0"])) < self.DRAG_PX:
                return
            if len(self.col_items) < 2 or not (0 <= d["k"] < len(self.col_tiles)):
                return
            self._col_drag_start()
        self._col_drag_update()
        return "break"

    def _col_release(self, e):
        d = self._cdrag
        if not d:
            return
        if d["on"]:
            d["x"], d["y"] = e.x_root, e.y_root
            self._col_drag_end(drop=True)
        else:
            self._cdrag = None
            self.col_select(d["k"])
        return "break"

    def _col_drag_start(self):
        d, P = self._cdrag, PAL
        d["on"] = True
        tile = self.col_tiles[d["k"]]
        try:                                       # курсор «перемещение» у виджета-источника (у него неявный захват мыши)
            d["cur"] = d["w"].cget("cursor")
            d["w"].configure(cursor="fleur")
        except tk.TclError:
            pass
        try:                                       # перетаскиваемая плитка: подсветка рамкой и фоном
            tile.configure(highlightbackground=P["acc"], highlightcolor=P["acc"], highlightthickness=2, background=P["hov"])
            for w in tile.winfo_children():
                if isinstance(w, tk.Label):
                    w.configure(background=P["hov"])
        except tk.TclError:
            pass
        c, name, stt = self.col_items[d["k"]]
        try:                                       # плавающая «призрак»-плитка у курсора
            g = tk.Toplevel(self.root)
            g.overrideredirect(True)
            try:
                g.attributes("-topmost", True)
                g.attributes("-alpha", 0.88)
            except tk.TclError:
                pass
            fr = tk.Frame(g, background=P["card"], highlightthickness=2, highlightbackground=P["acc"], padx=4, pady=3)
            fr.pack()
            ls = tkfont.nametofont("TkDefaultFont").metrics("linespace")
            cv = tk.Canvas(fr, width=int(ls * 1.1), height=int(ls * 1.1), background=core.hex6(c), highlightthickness=1,
                           highlightbackground="#888888")
            cv.pack(side="left", padx=(0, 5))
            tk.Label(fr, text=(name or "Custom") + "  " + core.hex6(c), background=P["card"], foreground=P["fg"]).pack(side="left")
            g.geometry("+%d+%d" % (d["x"] + 14, d["y"] + 10))
            d["ghost"] = g
        except tk.TclError:
            d["ghost"] = None
        d["tick"] = self.root.after(40, self._col_drag_tick)

    def _col_drop_target(self, xr, yr):
        """(индекс вставки 0..n, геометрия линии x, y, h) по экранным координатам курсора."""
        tiles, n = self.col_tiles, len(self.col_tiles)
        gx, gy = xr - self.col_grid.winfo_rootx(), yr - self.col_grid.winfo_rooty()
        geo = [(w.winfo_x(), w.winfo_y(), w.winfo_width(), w.winfo_height()) for w in tiles]
        rows = (n + 6) // 7
        r = None
        for rr in range(rows):
            x, y, w, h = geo[rr * 7]
            if gy < y + h + 2:                    # строка, в полосе которой курсор (выше первой - первая)
                r = rr
                break
        if r is None:                             # ниже всех строк - в самый конец
            x, y, w, h = geo[n - 1]
            return n, x + w + 2, y, h
        first, last = r * 7, min(n, r * 7 + 7)
        for k in range(first, last):
            x, y, w, h = geo[k]
            if gx < x + w / 2.0:
                return k, x - 2, y, h
        x, y, w, h = geo[last - 1]
        return last, x + w + 2, y, h

    def _col_drag_update(self):
        d = self._cdrag
        if not (d and d["on"]):
            return
        if d["ghost"] is not None:
            try:
                d["ghost"].geometry("+%d+%d" % (d["x"] + 14, d["y"] + 10))
            except tk.TclError:
                pass
        try:
            ins, x, y, h = self._col_drop_target(d["x"], d["y"])
        except (tk.TclError, IndexError):
            return
        d["ins"] = ins
        bar, top, bot = self.col_ins
        cap = 12
        gw = self.col_grid.winfo_width()
        x = max(cap // 2, min(int(x), gw - cap // 2))     # у первой/последней колонки линия не уходит за край
        bar.place(x=x - 2, y=y - 3, width=4, height=h + 6)
        top.place(x=x - cap // 2, y=y - 4, width=cap, height=3)
        bot.place(x=x - cap // 2, y=y + h + 1, width=cap, height=3)
        for w in (bar, top, bot):
            w.lift()

    def _col_drag_tick(self):
        """Автопрокрутка у верхнего/нижнего края списка, пока тянем."""
        d = self._cdrag
        if not (d and d["on"]):
            return
        try:
            cv = self.col_cv
            if self.col_sb.winfo_ismapped():
                cy = d["y"] - cv.winfo_rooty()
                hgt = cv.winfo_height()
                zone = max(24, tkfont.nametofont("TkDefaultFont").metrics("linespace") * 2)
                zone = max(6, min(zone, hgt // 3))     # низкий список: зоны верх/низ не перекрываются
                step = 0
                if cy < zone:
                    step = -1 if cy > -zone else -2
                elif cy > hgt - zone:
                    step = 1 if cy < hgt + zone else 2
                if step:
                    cv.yview_scroll(step, "units")
                    self._col_drag_update()
        except tk.TclError:
            pass
        d["tick"] = self.root.after(40, self._col_drag_tick)

    def _col_drag_end(self, drop=True, refresh=True):
        d, self._cdrag = self._cdrag, None
        if not d:
            return
        if d.get("tick"):
            try:
                self.root.after_cancel(d["tick"])
            except tk.TclError:
                pass
        if d.get("ghost") is not None:
            try:
                d["ghost"].destroy()
            except tk.TclError:
                pass
        for w in getattr(self, "col_ins", []):
            try:
                w.place_forget()
            except tk.TclError:
                pass
        try:
            if d["w"].winfo_exists():
                d["w"].configure(cursor=d.get("cur", "hand2"))
        except (tk.TclError, KeyError):
            pass
        if not d["on"]:
            return
        if drop and d.get("ins") is not None and self.col_move(d["k"], d["ins"]):
            return
        if refresh:
            self.refresh_colors()                  # отмена: вернуть обычный вид плитки

    def col_move(self, src, ins):
        """Переставить цвет src так, чтобы он встал перед позицией ins (0..n, n = в конец). True - порядок изменился."""
        n = len(self.col_items)
        if not (0 <= src < n) or not (0 <= ins <= n):
            return False
        dst = ins - 1 if ins > src else ins
        if dst == src:
            return False
        sel = self.col_items[self.col_sel] if (self.col_sel is not None and self.col_sel < n) else None
        it = self.col_items.pop(src)
        self.col_items.insert(dst, it)
        self.col_sel = next((i for i, x in enumerate(self.col_items) if x is sel), None) if sel is not None else None
        self.refresh_colors()
        try:                                       # короткая зелёная вспышка рамки: куда встал цвет
            tile = self.col_tiles[dst]
            tile.configure(highlightbackground=PAL["ok"], highlightcolor=PAL["ok"], highlightthickness=2)

            def back(tile=tile, k=dst):
                if tile.winfo_exists():
                    hl = PAL["acc"] if k == self.col_sel else PAL["border"]
                    tile.configure(highlightbackground=hl, highlightcolor=hl, highlightthickness=2 if k == self.col_sel else 1)
            self.root.after(700, back)
        except (IndexError, tk.TclError):
            pass
        self.status.set(t("st_col_moved", it[1] or core.hex6(it[0]), self.col_num(dst)))
        return True

    def col_num(self, k):
        """Номер цвета на экране (без помеченных на удаление), как на плитке."""
        return len([1 for it in self.col_items[:k + 1] if it[2] != "del"])

    def col_toggle(self, k):
        """✕ / «Удалить выбранный» / «вернуть»: пометить на удаление, снять пометку, новый - убрать совсем."""
        if not (0 <= k < len(self.col_items)):
            return
        it = self.col_items[k]
        if it[2] == "new":
            del self.col_items[k]
            self.col_sel = None
        elif it[2] == "del":
            it[2] = None
        else:
            it[2] = "del"
            self.col_sel = None
        self.refresh_colors()

    def del_color_sel(self):
        if self.col_sel is not None and self.col_sel < len(self.col_items) and self.col_items[self.col_sel][2] != "del":
            self.col_toggle(self.col_sel)

    def add_color(self, c, name=""):
        """Добавить цвет в несохранённые изменения (зелёная плитка в конце)."""
        name = (name or "").strip() if self.col_names_ok else ""
        e = name_input_error(name, core.COLOR_NAME_MAX) or (core.color_name_error(name) and t("e_ascii"))
        if e:
            raise core.CoreError(e)
        self.col_items.append([int(c) & 0xFFFFFF, name, "new"])
        self.col_sel = len(self.col_items) - 1
        self.refresh_colors()
        self.root.after_idle(lambda: self.col_cv.winfo_exists() and self.col_cv.yview_moveto(1.0))
        self.status.set(t("st_col_added", name or core.hex6(c)))

    def add_color_dlg(self):
        if self.b_cadd.instate(["disabled"]):
            return
        vend, mats = [], []
        try:
            vend, mats = core.parse_h(self.col_text)
        except Exception:
            pass
        title = ""
        if mats:
            try:
                title = "%s %s" % (vend[int(mats[0][0])], mats[0][2])
            except (IndexError, ValueError):
                title = mats[0][2]
        self.color_dlg = ColorDialog(self, [it for it in self.col_items if it[2] != "del"], self.col_names_ok,
                                     title or "PLA", (mats[0][1] if mats else "90001"))

    def col_revert(self):
        self.load_colors(force=True)
        self.status.set(t("st_col_reverted"))

    def col_save(self):
        """«Сохранить в materials.h»: подтверждение, копия .bak-ДАТА, запись COLORS[]/COLOR_NAMES[]."""
        hp = self.col_path
        if not (hp and self.col_dirty()):
            return
        if self._mtime(hp) != self.col_mtime:
            return messagebox.showerror(t("app"), t("e_col_changed", hp))
        if self.col_names_ok:                                # новые имена - ещё раз перед записью
            for it in self.col_items:
                e = it[2] == "new" and name_input_error(it[1], core.COLOR_NAME_MAX)
                if e:
                    return messagebox.showerror(t("app"), "%s\n\n%s" % (e, it[1]))
        fin = [it for it in self.col_items if it[2] != "del"]
        add = [it[1] or core.hex6(it[0]) for it in self.col_items if it[2] == "new"]
        dl = [it[1] or core.hex6(it[0]) for it in self.col_items if it[2] == "del"]
        stamp = core.stamp_now()
        n0 = len([1 for it in self.col_items if it[2] != "new"])
        order = t("col_order_new") if self.col_moved() else t("col_order_same")
        msg = t("q_col_save", n0, len(fin), ", ".join(add) or "—", ", ".join(dl) or "—", order,
                hp + "\n" + t("mh_fw") + ": " + self.fw_label(), os.path.basename(hp), stamp)
        msg += self.flash_block(self.col_flash_est(fin))
        if not messagebox.askyesno(t("app"), msg, yes=t("col_save_yes"), no=t("cancel")):
            return
        try:
            bak = core.save_colors(hp, [it[0] for it in fin], [it[1] for it in fin] if self.col_names_ok else None, stamp,
                                   sync_other=False)          # только этот файл
        except (OSError, core.CoreError) as e:
            return messagebox.showerror(t("app"), tc(str(e)))
        self._h_rev = getattr(self, "_h_rev", 0) + 1
        self.logln(t("l_col_saved", hp, len(add), len(dl), len(fin), bak))
        self._log_sync()
        self.load_colors(force=True)
        self.status.set(t("st_col_saved", len(fin), os.path.basename(bak)))
        self.refresh_mh()
        self.update_state()
        self._warn_sync()

    def default_h(self, k=None):
        """Встроенный materials.h проекта или None."""
        k = k or self.fw_key
        return core.SKETCH_H_FOR.get(k) or core.SKETCH_H

    def reset_h(self):
        """«Сбросить»: путь - на встроенный скетч проекта."""
        d = self.default_h()
        if d:
            self.hpath.set(d)
            self.save()

    def _is_default_h(self, hp):
        d = self.default_h()
        return bool(d and hp and os.path.normcase(os.path.abspath(hp)) == os.path.normcase(os.path.abspath(d)))

    def refresh_mh_head(self):
        """Строка под путём: значок «по умолчанию», сводка файла (производители, материалы, цвета, дата)."""
        if getattr(self, "mh_info", None) is None or not self.mh_info.winfo_exists():
            return
        T = t
        hp = self.hpath.get().strip()
        dflt = self._is_default_h(hp)
        P = PAL
        if dflt:
            self.mh_badge.configure(text=T("mh_badge"), bg=P["okbg"], fg=P["ok"])
        else:
            self.mh_badge.configure(text=T("mh_badge_custom"), bg=P["bg"], fg=P["dis"])
        if hp:
            self.mh_badge.pack(side="left", padx=(0, 8), before=self.mh_info, anchor="n")
        else:
            self.mh_badge.pack_forget()
        self.b_hreset.state(["disabled"] if (dflt or not self.default_h()) else ["!disabled"])
        if not hp:
            self.mh_info.configure(text="")
            return
        inf = core.h_info(hp)
        if inf is None:
            self.mh_info.configure(text=T("mh_info_none") if not os.path.exists(hp) else T("mh_info_bad"), style="CardWarn.TLabel")
            return
        when = core.datetime.datetime.fromtimestamp(inf["mtime"]).strftime("%d.%m.%Y %H:%M")
        txt = T("mh_info", inf["vendors"], inf["mats"], inf["colors"], when)
        line, warn, zone = self.flash_msgs(inf["flash"])
        self.mh_info.configure(text=txt + "\n" + line + ("\n" + warn if warn else ""),
                               style={"ok": "CardDimSm.TLabel", "near": "CardWarn.TLabel", "over": "CardErr.TLabel"}[zone])


    def refresh_mh(self):
        if getattr(self, "mh_st1", None) is None or not self.mh_st1.winfo_exists():
            return
        T = t
        hp = self.hpath.get().strip()
        st = self.check_state()
        R = self.R
        self.refresh_mh_head()
        self.load_colors()
        if hp:
            self.mh_nopath.pack_forget()
            self.mh_cb.state(["!disabled"])
        else:
            self.mh_nopath.pack(anchor="w", pady=(2, 0))
            self.mh_cb.state(["disabled"])
        lines = (self.htext.get("1.0", "end").strip() != "")
        stale = st in ("stale", "uploaded")
        can = False
        if not R:
            self.mh_st1.configure(text=T("mh_st_nocheck"), style="CardH.TLabel")
            self.mh_st2.configure(text=T("mh_st_nocheck2"), style="CardDim.TLabel")
            hint, hstyle = T("mh_hint_check"), "Info.TLabel"
        else:
            hp_chk = (self.ctx or {}).get("opts", {}).get("h") or ""
            extra = T("mh_st_stale") if stale else ""
            if self.h_written:
                self.mh_st1.configure(text=T("mh_st_written", self.h_written), style="CardOkH.TLabel")
                self.mh_st2.configure(text=T("mh_st_file", hp_chk), style="CardDim.TLabel")
                hint, hstyle = "", "Dim.TLabel"
            elif not hp_chk:
                self.mh_st1.configure(text=T("mh_st_nofile"), style="CardH.TLabel")
                self.mh_st2.configure(text=T("mh_st_nofile2") + extra, style="CardDim.TLabel")
                hint, hstyle = T("mh_hint_nopath"), "Info.TLabel"
            elif R["h_changed"]:
                self.mh_st1.configure(text=T("mh_st_behind", *core.h_summary(R)), style="CardWarnH.TLabel")
                zone = core.flash_zone(R["h_flash"], self.fw_key) if R.get("h_flash") else "ok"
                self.mh_st2.configure(text=T("mh_st_file", hp_chk) + extra + self._h_warn_text(R).replace("\n\n", "\n"),
                                      style={"ok": "CardDim.TLabel", "near": "CardWarn.TLabel", "over": "CardErr.TLabel"}[zone])
                can = not stale and hp == hp_chk
                hint, hstyle = (T("mh_hint_path"), "Dim.TLabel") if can else (T("mh_hint_check"), "Info.TLabel")
            else:
                self.mh_st1.configure(text=T("mh_st_same"), style="CardOkH.TLabel")
                self.mh_st2.configure(text=T("mh_st_file", hp_chk) + extra, style="CardDim.TLabel")
                hint, hstyle = T("mh_hint_same"), "Dim.TLabel"
            if not hp and hp_chk:                       # путь стёрли после проверки
                hint, hstyle = T("mh_hint_nopath"), "Info.TLabel"
        self.mh_hint.configure(text=hint, style=hstyle)
        self.b_hupd.state(["!disabled"] if (can and hp and not self.busy) else ["disabled"])
        self.b_hcopy.state(["!disabled"] if lines else ["disabled"])
        self._mh_tab_labels()

    def on_h_update(self):
        """«Обновить файл»: записать строки проверки в materials.h (копия .bak-ДАТА рядом), без заливки на принтер."""
        R, hp = self.R, self.hpath.get().strip()
        if not (R and hp and self.check_state() == "checked" and R["h_changed"]):
            return
        stamp = core.stamp_now()
        n, v, k = core.h_summary(R)
        if not messagebox.askyesno(t("app"), t("q_h_only", t("q_h_part", n, v, k, hp, stamp) + self._h_warn_text(R))):
            return

        def work():
            if not core.h_is_current(R, hp):
                raise core.CoreError(t("e_h_changed", hp))
            bak = core.update_h_file(R, hp, stamp, None, sync_other=False)   # только этот файл
            self.logln(t("l_h_written", hp, bak))
            self._log_sync()
            return bak, list(core.LAST_SYNC)

        def done(r):
            bak, sync = r
            self.h_written = bak
            self.status.set(t("r_h_written", bak))
            self.refresh_mh()
            self._warn_sync(sync)
        self.in_thread(work, done, t("st_upload"))

    # --- 4. Бэкапы ---
    def _page_bk(self, pg):
        T = t
        self._header(pg, T("nav_bk"), T("bk_sub"))
        c = self._card(pg)
        r = ttk.Frame(c, style="Card.TFrame")
        r.pack(fill="x")
        ttk.Label(r, text=T("bk_dir"), style="Card.TLabel").pack(side="left")
        e = ttk.Entry(r, textvariable=self.bkdir)
        e.pack(side="left", fill="x", expand=True, padx=8)
        e.bind("<FocusOut>", lambda ev: (self.save(), self.refresh_bk()))
        e.bind("<Return>", lambda ev: (self.save(), self.refresh_bk()))
        ttk.Button(r, text=T("browse"), command=self.pick_bk).pack(side="left")
        ttk.Label(c, textvariable=self.bdir_var, style="CardDimSm.TLabel").pack(anchor="w", pady=(4, 0))
        bar = ttk.Frame(pg)
        bar.pack(side="bottom", fill="x", pady=(10, 0))
        ttk.Button(bar, text=T("open_bk"), command=self.on_open).pack(side="left")
        self.b_bkdel = ttk.Button(bar, text=T("bk_del") + "…", command=self.on_bk_del)
        self.b_bkdel.pack(side="right")
        tcard = tk.Frame(pg, background=PAL["card"], highlightthickness=1, highlightbackground=PAL["border"], padx=12, pady=8)
        tcard.pack(fill="both", expand=True, pady=(10, 0))
        hr = ttk.Frame(tcard, style="Card.TFrame")
        hr.pack(fill="x", pady=(0, 6))
        ttk.Label(hr, text=T("bk_copies"), style="CardH.TLabel").pack(side="left")
        self.bk_info = ttk.Label(hr, text="", style="CardDim.TLabel")
        self.bk_info.pack(side="left", padx=10)
        fr = ttk.Frame(tcard, style="Card.TFrame")
        fr.pack(fill="both", expand=True)
        tv = self.bk_tv = ttk.Treeview(fr, columns=("when", "name", "what", "size"), show="headings", height=6)
        cw = self.char_w
        for c_, key, w, a in (("when", "bk_when", 18, "w"), ("name", "bk_name", 20, "w"), ("what", "bk_what", 60, "w"), ("size", "bk_size", 11, "e")):
            tv.heading(c_, text=T(key))
            tv.column(c_, width=cw * w, anchor=a, stretch=c_ == "what", minwidth=cw * 6)
        ys = ttk.Scrollbar(fr, orient="vertical", command=tv.yview)
        tv.configure(yscrollcommand=ys.set)
        tv.pack(side="left", fill="both", expand=True)
        ys.pack(side="left", fill="y")
        tv.bind("<Double-Button-1>", lambda e: self._bk_open_sel())

    def refresh_bk(self):
        tv = getattr(self, "bk_tv", None)
        if tv is None or not tv.winfo_exists():
            return
        base = self.backup_base()
        bk = core.list_backups(base)
        tv.delete(*tv.get_children())
        for n, p, sz in reversed(bk):
            try:
                what = ", ".join(sorted((x + "/") if os.path.isdir(os.path.join(p, x)) else x for x in os.listdir(p)))
            except OSError:
                what = ""
            tv.insert("", "end", iid=p, values=(self.fmt_stamp(n), n, what, self.fmt_size(sz)))
        if bk:
            self.bk_info.configure(text=t("bk_info", len(bk), self.fmt_size(sum(x[2] for x in bk)), self.fmt_stamp(bk[-1][0])))
        else:
            self.bk_info.configure(text=t("bk_info0"))

    def _bk_open_sel(self):
        sel = self.bk_tv.selection()
        if sel and os.path.isdir(sel[0]):
            open_folder(sel[0])

    # --- 5. Журнал ---
    def _page_log(self, pg):
        T = t
        self._header(pg, T("nav_log"), T("log_sub"))
        bar = ttk.Frame(pg)
        bar.pack(side="bottom", fill="x", pady=(10, 0))
        ttk.Button(bar, text=T("copy"), command=self.copy_log).pack(side="left")
        ttk.Button(bar, text=T("clear"), command=self.clear_log).pack(side="left", padx=6)
        fl = ttk.Frame(pg)
        fl.pack(fill="both", expand=True)
        self.log = tk.Text(fl, height=10, font=self.mono, wrap="word", relief="flat", highlightthickness=1)
        self._tkcolors(self.log)
        lsb = ttk.Scrollbar(fl, orient="vertical", command=self.log.yview)
        self.log.configure(yscrollcommand=lsb.set)
        self.log.pack(side="left", fill="both", expand=True)
        lsb.pack(side="left", fill="y")
        self.log.insert("end", self.logtext)
        self.log.see("end")

    def copy_log(self):
        self.root.clipboard_clear()
        self.root.clipboard_append(self.log.get("1.0", "end").rstrip("\n"))
        self.status.set(t("log_copied"))

    def clear_log(self):
        self.log.delete("1.0", "end")
        self.logtext = ""

    # --- 6. Настройки ---
    def _page_set(self, pg):
        T = t
        self._header(pg, T("nav_set"), T("set_sub"))
        a = self._card(pg, T("printer"))
        g = ttk.Frame(a, style="Card.TFrame")
        g.pack(anchor="w")
        for i, (key, var, w, show) in enumerate((("s_ip", self.ip, 20, ""), ("s_user", self.user, 20, ""), ("s_pw", self.pw, 20, "•"))):
            ttk.Label(g, text=T(key), style="Card.TLabel").grid(row=i, column=0, sticky="w", pady=2)
            e = ttk.Entry(g, textvariable=var, width=w, show=show)
            e.grid(row=i, column=1, sticky="w", padx=10, pady=2)
            if var is not self.pw:
                e.bind("<FocusOut>", lambda ev: self.save())
            else:
                self.e_pw = e
        ttk.Label(g, text=T("s_pw_hint"), style="CardDimSm.TLabel").grid(row=3, column=1, sticky="w", padx=10)
        bb = ttk.Frame(a, style="Card.TFrame")
        bb.pack(anchor="w", fill="x", pady=(8, 0))
        self.b_ping = ttk.Button(bb, text=T("ping"), command=self.on_ping)
        self.b_ping.pack(side="left")
        b = ttk.Button(bb, text=T("reboot_btn2"), command=self.on_reboot)
        b.pack(side="left", padx=6)
        self.b_reboots.append(b)
        self.ping_lbl = ttk.Label(bb, text="", style="CardDim.TLabel")
        self.ping_lbl.pack(side="left", padx=10)
        v = self._card(pg, T("s_view"), pady=10)
        g = ttk.Frame(v, style="Card.TFrame")
        g.pack(anchor="w")
        ttk.Label(g, text=T("s_theme"), style="Card.TLabel").grid(row=0, column=0, sticky="w", pady=2)
        self.cb_theme = ttk.Combobox(g, state="readonly", width=12, values=(T("th_light"), T("th_dark")))
        self.cb_theme.current(1 if self.theme == "dark" else 0)
        self.cb_theme.grid(row=0, column=1, sticky="w", padx=10, pady=2)
        self.cb_theme.bind("<<ComboboxSelected>>", self.on_theme)
        ttk.Label(g, text=T("s_lang"), style="Card.TLabel").grid(row=1, column=0, sticky="w", pady=2)
        # самоназвания языков - всегда одни и те же, перевод интерфейса на них не влияет
        self.cb_lang = ttk.Combobox(g, state="readonly", width=14, values=lang_display_names(),
                                    height=len(LANG_CODES))
        self.cb_lang.current(LANG_CODES.index(LANG["v"]) if LANG["v"] in LANG_CODES else 0)
        self.cb_lang.grid(row=1, column=1, sticky="w", padx=10, pady=2)
        self.cb_lang.bind("<<ComboboxSelected>>", self.on_lang)
        nl = ttk.Label(pg, text=T("s_note"), style="Dim.TLabel")
        nl.pack(anchor="w", fill="x", pady=(4, 0))
        pg.bind("<Configure>", lambda e: nl.configure(wraplength=max(200, e.width - 40)), add="+")

    def refresh_pc(self):
        """Карточка принтера внизу меню и строка состояния связи в «Настройках»."""
        if getattr(self, "pc_ip", None) is None or not self.pc_ip.winfo_exists():
            return
        P, T = PAL, t
        ip, user = self.ip.get().strip() or "?", self.user.get().strip() or "root"
        pg = self.ping
        if pg and pg[0] == "needpw":
            if not self.pc_pwbtn.winfo_ismapped():
                self.pc_pwbtn.pack(anchor="w", pady=(6, 0), before=self.b_reboots[0])
        elif self.pc_pwbtn.winfo_manager():
            self.pc_pwbtn.pack_forget()
        if getattr(self, "b_ping", None) is not None and self.b_ping.winfo_exists():
            self.b_ping.state(["disabled"] if self.pinging or self.busy else ["!disabled"])
        if pg and pg[0] == "reboot":
            self.pc_ip.configure(text=T("pc_reboot", ip), fg=P["info"])
            self.ping_lbl.configure(text=T("ping_reboot"), style="CardDim.TLabel")
        elif pg and pg[0] == "wait" and getattr(self, "_reboot_until", None):
            self.pc_ip.configure(text=T("pc_reboot", ip), fg=P["info"])
            self.ping_lbl.configure(text=T("ping_reboot"), style="CardDim.TLabel")
        elif pg and pg[0] == "wait":
            self.pc_ip.configure(text=T("pc_wait", ip), fg=P["info"])
            self.ping_lbl.configure(text=T("ping_wait", T("auth_pw" if self.pw.get() else "auth_key")), style="CardDim.TLabel")
        elif pg and pg[0] == "needpw":
            self.pc_ip.configure(text=T("pc_needpw", ip), fg=P["warn"])
            self.ping_lbl.configure(text=T("ping_needpw"), style="CardWarn.TLabel")
        elif pg and pg[0] == "ok":
            self.pc_ip.configure(text=T("pc_ok", ip), fg=P["ok"])
            self.ping_lbl.configure(text=T("ping_ok" if pg[2] else "ping_ok_nodb", pg[1]), style="CardOk.TLabel" if pg[2] else "CardWarn.TLabel")
        elif pg and pg[0] == "fail":
            self.pc_ip.configure(text=T("pc_fail", ip), fg=P["err"])
            self.ping_lbl.configure(text=T("ping_fail", pg[1]), style="CardErr.TLabel")
        else:
            self.pc_ip.configure(text=T("pc_unk", ip), fg=P["fg"])
            self.ping_lbl.configure(text=T("ping_none"), style="CardDim.TLabel")
        self.pc_user.configure(text=T("pc_pw" if self.pw.get() else "pc_key", user))
        self.pc_lock.configure(text=T("pc_lock_on" if self.lock.get() else "pc_lock_off"))
        self.ping_lbl.configure(wraplength=max(200, self.char_w * 50))

    def on_ping(self):
        """«Проверить связь»: настоящий вход по ssh и проверка, что на принтере есть база материалов (ничего не меняет)."""
        self.start_ping(auto=False)

    def goto_pw(self):
        """Кнопка «Ввести пароль…» в карточке: открыть «Настройки» и поставить курсор в поле пароля."""
        self.show_page("set")
        e = getattr(self, "e_pw", None)
        if e is not None and e.winfo_exists():
            e.focus_set()

    def start_ping(self, auto=True):
        """Проверка связи в фоне, окно не блокируется. Без пароля - только ключ (BatchMode), с паролем - askpass.
        Общее соединение (ControlMaster, Linux) остаётся открытым для «Проверить»/«Залить» и закрывается при выходе."""
        self._ping_after = None
        ip = self.ip.get().strip()
        if not ip:
            self.ping = None
            return self.refresh_pc()
        try:
            rem = self.remote()
        except core.CoreError as e:
            if auto:
                return self.logln(tc(str(e)))
            return messagebox.showerror(t("app"), tc(str(e)))
        self._ping_gen += 1
        gen, key, has_pw = self._ping_gen, (ip, self.user.get().strip()), bool(self.pw.get())
        pw_default = self.pw.get() == DEFAULT_PW                # заводской пароль не подошёл = пароль не известен
        self.ping, self.pinging = ("wait",), True
        if auto:
            self.logln(t("l_ping_auto", rem.host, t("auth_pw" if has_pw else "auth_key")))
        else:
            self.status.set(t("st_pinging"))
        self.refresh_pc()

        def work():
            try:
                rc, out = rem.run(rem.ssh + [rem.host, "echo CFS_PING_OK; test -f %s && echo CFS_DB_OK" % core.R_DB],
                                  "проверка связи", check=False)
            except core.CoreError as e:
                rc, out = -1, str(e)
            except Exception as e:                              # не роняем окно из фонового потока
                rc, out = -1, "%s: %s" % (type(e).__name__, e)
            self.q.put(("call", lambda: done(rc, out)))

        def done(rc, out):
            if gen != self._ping_gen or (self.ip.get().strip(), self.user.get().strip()) != key:
                return                                          # принтер/пароль сменились, ждём новую проверку
            self.pinging = False
            now = core.datetime.datetime.now().strftime("%H:%M")
            if isinstance(out, list):
                out = "\n".join(out)
            rb = getattr(self, "_reboot_until", None)
            if "CFS_PING_OK" not in out and rb and time.time() < rb and "permission denied" not in out.lower():
                self.ping = ("reboot",)                         # ещё перезагружается - попробовать позже
                self.refresh_pc()
                return self._ping_later(self.PING_RETRY) if not os.environ.get("CFS_NO_AUTOPING") else None
            if rb:
                self._reboot_until = None
                if "CFS_PING_OK" in out:
                    self.logln(t("l_back_online", key[0]))
                else:
                    self.logln(t("l_reboot_wait_end", key[0], self.REBOOT_WAIT))
            if "CFS_PING_OK" in out:
                self.ping = ("ok", now, "CFS_DB_OK" in out)
                msg = t("ping_ok" if self.ping[2] else "ping_ok_nodb", now)
            elif "permission denied" in out.lower() and (not has_pw or pw_default):
                self.ping = ("needpw", now)
                msg = t("l_ping_needpw", key[0])
            else:
                if "permission denied" in out.lower():
                    why = t("ping_badpw")
                else:
                    why = tc(core.hint(out).strip()) or (out.strip().splitlines() or [t("code_n", rc)])[-1]
                self.ping = ("fail", why)
                msg = t("ping_fail", why)
            if not self.busy and not auto:                      # автопроверка - только карточка и журнал, статус не трогаем
                self.status.set(msg)
            self.logln(msg)
            self.refresh_pc()
        threading.Thread(target=work, daemon=True).start()

    # ---------- состояние «Проверить» -> «Залить» ----------
    def sig(self):
        """Всё, от чего зависит результат проверки: проекты, опции, путь materials.h, принтер."""
        return dict(proj=tuple(self.lst.get(0, "end")), opts=tuple((k, bool(v.get())) for k, v in sorted(self.opt.items())),
                    h=self.hpath.get().strip(), printer=(self.ip.get().strip(), self.user.get().strip()),
                    hrev=getattr(self, "_h_rev", 0))

    def sig_diff(self):
        a, b = (self.ctx or {}).get("sig"), self.sig()
        if not a:
            return []
        out = []
        if a["proj"] != b["proj"]:
            out.append(t("ch_proj"))
        ao, bo = dict(a["opts"]), dict(b["opts"])
        out += ["«%s»" % t("o_" + k) for k in self.OPTS if ao.get(k) != bo.get(k)]
        if a["h"] != b["h"]:
            out.append(t("ch_h"))
        elif a.get("hrev", 0) != b.get("hrev", 0):
            out.append(t("ch_hfile"))
        if a["printer"] != b["printer"]:
            out.append(t("ch_printer"))
        return out

    def check_state(self):
        """empty - нет проектов; ready - не проверено; checked - можно заливать; stale - после проверки что-то изменили;
        uploaded - уже залито по этой проверке."""
        if not self.lst.get(0, "end"):
            return "empty"
        if not (self.R and self.ctx and self.ctx.get("sig")):
            return "ready"
        if self.sig_diff():
            return "stale"
        if self.uploaded:
            return "uploaded"
        if not self.R["changed"] and not self.h_plan(self.R, self.ctx)[1]:
            return "nochange"                                    # проверено, но заливать нечего (в т.ч. перечитано после заливки)
        return "checked"

    def update_state(self, *_a):
        if getattr(self, "b_apply", None) is None or not self.b_apply.winfo_exists():
            return
        T, P = t, PAL
        st = self.check_state()
        when = (self.ctx or {}).get("when", "")
        self.b_apply.state(["!disabled"] if (st == "checked" and not self.busy) else ["disabled"])
        self.b_check.state(["disabled"] if (st == "empty" or self.busy) else ["!disabled"])
        hint = {"empty": ("hint_add", "Dim.TLabel"), "ready": ("hint_check", "InfoB.TLabel"), "stale": ("hint_check", "WarnB.TLabel"),
                "uploaded": ("hint_check", "InfoB.TLabel"), "checked": ("hint_ok", "DimSm.TLabel"),
                "nochange": ("hint_nochange", "Dim.TLabel")}[st]
        self.hint_lbl.configure(text=T(hint[0]), style=hint[1])
        if st == "checked":
            self.chk_lbl.configure(text=T("cs_ok", when), style="OkB.TLabel")
        elif st == "stale":
            self.chk_lbl.configure(text=T("cs_stale", when), style="Dim.TLabel")
        elif st == "uploaded":
            self.chk_lbl.configure(text=T("cs_done", self.uploaded), style="Ok.TLabel")
        elif st == "nochange":
            au = (self.ctx or {}).get("after_up")
            self.chk_lbl.configure(text=T("cs_reread", au) if au else T("cs_nochange", when), style="Ok.TLabel")
        else:
            self.chk_lbl.configure(text="")
        # предпросмотр
        if st in ("empty", "ready"):
            self.pv_tree.pack_forget()
            self.pv_place.configure(text=T("pv_empty" if st == "empty" else "pv_ready"))
            self.pv_place.pack(fill="both", expand=True)
            self.pv_sum.configure(text="")
        else:
            self.pv_place.pack_forget()
            self.pv_tree.pack(fill="both", expand=True)
        if st == "stale":
            self.pv_tag.configure(text=T("pv_stale_tag"))
            self.pv_banner.configure(text=T("pv_stale", ", ".join(self.sig_diff())))
            self.pv_banner.pack(fill="x", pady=(0, 6), before=self.pv_stack)
        else:
            self.pv_tag.configure(text="")
            self.pv_banner.pack_forget()
        for tag, color in P["tags"].items():
            self.tree.tag_configure(tag, foreground=P["dis"] if st == "stale" else color)
        self.refresh_mh()
        self.refresh_pc()

    def proj_changed(self):
        self.refresh_proj_view()
        self.update_state()

    # ---------- перетаскивание файлов (tkinterdnd2 / tkdnd) ----------
    def _init_dnd(self):
        """Включить приём файлов на всё окно. Нет библиотеки или не грузится - остаётся только «Добавить…»."""
        self.dnd, self.dnd_err = False, None
        if os.environ.get("CFS_NO_DND"):
            self.dnd_err = "CFS_NO_DND"
            return
        try:
            from tkinterdnd2 import TkinterDnD, DND_FILES
            TkinterDnD._require(self.root)
            for n, v in vars(TkinterDnD.DnDWrapper).items():     # главное окно - tk.Tk, а не BaseWidget: те же методы
                if not n.startswith("__") and not hasattr(tk.Tk, n):
                    setattr(tk.Tk, n, v)
            self.root.drop_target_register(DND_FILES)
            self.root.dnd_bind("<<DropEnter>>", self.on_drag_enter)
            self.root.dnd_bind("<<DropPosition>>", lambda e: "copy")
            self.root.dnd_bind("<<DropLeave>>", self.on_drag_leave)
            self.root.dnd_bind("<<Drop>>", self.on_drop)
            self.dnd = True
        except Exception as e:                      # ImportError, TclError (нет tkdnd под эту платформу/Tk) и т.п.
            self.dnd_err = ("%s: %s" % (e.__class__.__name__, e)).strip(": ")

    def on_drag_enter(self, e=None):
        self.drag_hover = True
        if self.page != "up":
            self.show_page("up")
        self.refresh_proj_view()
        return "copy"

    def on_drag_leave(self, e=None):
        self.drag_hover = False
        self.refresh_proj_view()
        return "copy"

    def on_drop(self, e):
        self.drag_hover = False
        try:
            paths = self.root.tk.splitlist(e.data)
        except tk.TclError:
            paths = [e.data]
        self.add_paths(paths)
        return "copy"

    def add_paths(self, paths):
        """Добавить файлы (перетаскиванием): только .3mf, существующие, без повторов. Возвращает (добавлено, пропущено)."""
        have = set(self.lst.get(0, "end"))
        new, skipped = [], 0
        for p in paths:
            p = str(p).strip()
            if p.startswith("file://"):
                p = p[7:]
            q = os.path.normpath(p) if p else p
            if not q or not q.lower().endswith(".3mf") or not os.path.isfile(q) or q in have:
                skipped += 1
                continue
            have.add(q)
            new.append(q)
        if new:
            self.lst.insert("end", *new)
            self.status.set(t("dnd_added", len(new)) + (t("dnd_skipped", skipped) if skipped else ""))
        else:
            self.refresh_proj_view()
            self.status.set(t("dnd_none"))
        return len(new), skipped

    # ---------- вкладка «Филаменты»: свои материалы (9xxxx) на принтере, только чтение ----------
    FIL_COLS = ("id", "brand", "name", "type", "noz", "temp", "bed", "flow", "pa", "mvs", "h", "menu")
    FIL_SQUARE = None            # None - решает проба Tk; True/False - принудительно (для тестов)

    def fil_cid(self, c):
        """Идентификатор колонки в Treeview: в режиме «квадратик» бренд - это колонка дерева '#0'."""
        return "#0" if (self.fil_sq and c == "brand") else c

    def _probe_cell_tags(self, tv):
        """Умеет ли этот Tk красить текст отдельной ячейки (Tk 9: «tag cell»; Tk 8.6 - нет)."""
        try:
            i = tv.insert("", "end", values=("",) * len(self.FIL_COLS))
            try:
                tv.tk.call(tv, "tag", "cell", "add", "probe", [(i, "brand")])
                return True
            finally:
                tv.delete(i)
        except tk.TclError:
            return False

    def _build_fil(self, ff):
        T = t
        ttk.Label(ff, text=T("fil_title"), style="H1.TLabel").pack(anchor="w", pady=(0, 6))
        bar = ttk.Frame(ff)
        bar.pack(fill="x", padx=4, pady=(6, 2))
        ttk.Label(bar, text=T("f_search")).pack(side="left", padx=(2, 2))
        ttk.Entry(bar, textvariable=self.fil_q, width=24).pack(side="left", padx=(0, 12))
        ttk.Label(bar, text=T("f_noz")).pack(side="left", padx=(0, 2))
        self.cb_fnoz = ttk.Combobox(bar, state="readonly", width=7)
        self.cb_fnoz.pack(side="left", padx=(0, 12))
        self.cb_fnoz.bind("<<ComboboxSelected>>", lambda ev: (self.fil_noz.set(self.cb_fnoz.get()), self.fil_fill()))
        self.cb_fstd = ttk.Checkbutton(bar, text=T("f_std"), variable=self.fil_std,
                                       command=lambda: (self.fil_fill(), self.save()))
        self.cb_fstd.pack(side="left", padx=(0, 12))
        ttk.Label(bar, textvariable=self.fil_count).pack(side="left", padx=6)
        self.b_fil = ttk.Button(bar, text=T("f_refresh"), command=self.on_fil_refresh)
        self.b_fil.pack(side="right", padx=2)
        self.fil_src_lbl = ttk.Label(ff, style="Status.TLabel")
        self.fil_src_lbl.pack(anchor="w", padx=8, pady=(0, 4))
        ff.bind("<Configure>", lambda e: self.fil_src_lbl.configure(wraplength=max(200, e.width - 24)))   # длинная подпись переносится
        tf = ttk.Frame(ff)
        tf.pack(fill="both", expand=True, padx=4, pady=(0, 4))
        probe = ttk.Treeview(tf, columns=self.FIL_COLS, show="headings")
        self.fil_sq = (not self._probe_cell_tags(probe)) if self.FIL_SQUARE is None else bool(self.FIL_SQUARE)
        probe.destroy()
        if self.fil_sq:        # Tk 8.6 (Windows exe): красить ячейку нельзя - у бренда слева маленький цветной квадрат
            tv = ttk.Treeview(tf, columns=[c for c in self.FIL_COLS if c != "brand"], show="tree headings", selectmode="extended")
        else:
            tv = ttk.Treeview(tf, columns=self.FIL_COLS, show="headings", selectmode="extended")
        sy = ttk.Scrollbar(tf, orient="vertical", command=tv.yview)
        sx = ttk.Scrollbar(tf, orient="horizontal", command=tv.xview)
        tv.configure(yscrollcommand=sy.set, xscrollcommand=sx.set)
        tv.grid(row=0, column=0, sticky="nsew"); sy.grid(row=0, column=1, sticky="ns"); sx.grid(row=1, column=0, sticky="we")
        tf.rowconfigure(0, weight=1); tf.columnconfigure(0, weight=1)
        for c in self.FIL_COLS:
            tv.heading(self.fil_cid(c), command=lambda c=c: self.fil_sort_by(c))
            tv.column(self.fil_cid(c), anchor="w" if c in ("brand", "name", "type") else "center", stretch=(c == "name"))
        self.fil_tv, self.fil_w, self.fil_imgs = tv, {}, {}
        tv.bind("<Configure>", self.fil_fit)
        self.fil_fill()

    def fil_values(self, r):
        rng = "%s (%s–%s)" % (r["temp"], r["tmin"], r["tmax"]) if (r["tmin"] or r["tmax"]) else r["temp"]
        return (r["id"], r["brand"], r["name"], r["type"], r["noz"], rng, "%s / %s" % (r["bed"], r["tex"]),
                r["flow"], r["pa"], r["mvs"], "✓" if r["in_h"] else "—", "✓" if r["in_menu"] else "—")

    def fil_set(self, rows, src):
        """Новые данные для вкладки (зовётся в главном потоке) + запись в кэш. src = (ключ подписи, IP, время)."""
        self.fil_rows, self.fil_src = rows, src
        if src[0] != "f_src_cache":
            save_fil_cache(rows, src[1])
        self.fil_fill()

    def fil_sort_by(self, col):
        cur, rev = self.fil_sort
        self.fil_sort = (col, not rev if cur == col else False)
        self.fil_fill()

    def fil_pool(self):
        """Строки, участвующие в показе: свои, а с галочкой «Показывать стандартные» ещё и стандартные."""
        rows = self.fil_rows or []
        return rows if self.fil_std.get() else [r for r in rows if not r.get("std")]

    def fil_visible(self):
        """Строки после поиска и фильтра сопла, отсортированные: свои сверху, стандартные ниже, сортировка внутри групп."""
        rows = self.fil_pool()
        q = self.fil_q.get().strip().lower()
        noz = self.fil_noz.get()
        if noz and noz not in t_all("f_all_noz"):
            rows = [r for r in rows if r["noz"] == noz]
        if q:
            rows = [r for r in rows if q in " ".join((r["id"], r["brand"], r["name"], r["type"], r["noz"])).lower()]
        col, rev = self.fil_sort
        i = self.FIL_COLS.index(col)

        def key(r):
            v = self.fil_values(r)[i]
            m = re.match(r"^\s*(-?\d+(?:\.\d+)?)", str(v))
            return (0, float(m.group(1)), str(v)) if m else (1, 0.0, str(v).lower())
        rows = sorted(rows, key=key, reverse=rev)
        return sorted(rows, key=lambda r: bool(r.get("std")))          # устойчиво: порядок внутри групп сохраняется

    def fil_square(self, color):
        img = self.fil_imgs.get(color)
        if img is None:
            n = max(8, int(self.row_h * 0.5))
            img = tk.PhotoImage(master=self.root, width=n, height=n)
            img.put(color, to=(0, 0, n, n))
            self.fil_imgs[color] = img
        return img

    def fil_fill(self):
        tv = getattr(self, "fil_tv", None)
        if tv is None or not tv.winfo_exists():
            return
        pool = self.fil_pool()
        nozs = sorted({r["noz"] for r in pool}, key=lambda x: float(x) if re.match(r"^\d+(\.\d+)?$", x) else 99)
        vals = [t("f_all_noz")] + nozs
        self.cb_fnoz.configure(values=vals)
        if self.fil_noz.get() not in vals:
            self.fil_noz.set(t("f_all_noz"))
        self.cb_fnoz.set(self.fil_noz.get())
        col, rev = self.fil_sort
        for c in self.FIL_COLS:
            tv.heading(self.fil_cid(c), text=t("c_" + c) + ((" ▼" if rev else " ▲") if c == col else ""))
        tv.delete(*tv.get_children())
        P = PALETTES[self.theme]
        tv.tag_configure("std", foreground=P["dis"])                    # стандартные строки - приглушённые
        vis = self.fil_visible()
        for r in vis:
            v = self.fil_values(r)
            color = brand_color(r["brand"], self.theme)
            tags = ("std",) if r.get("std") else ()
            if self.fil_sq:
                kw = dict(image=self.fil_square(color)) if color else {}
                tv.insert("", "end", text=" " + r["brand"], values=v[:1] + v[2:], tags=tags, **kw)
            else:
                iid = tv.insert("", "end", values=v, tags=tags)
                if color:
                    tg = "b" + color[1:]
                    tv.tag_configure(tg, foreground=color)
                    tv.tk.call(tv, "tag", "cell", "add", tg, [(iid, "brand")])      # Tk 9: цвет текста одной ячейки
        if self.fil_std.get():
            n_own = sum(1 for r in vis if not r.get("std"))
            self.fil_count.set(t("f_count_std", len(vis), len(pool), n_own, len(vis) - n_own))
        else:
            self.fil_count.set(t("f_count", len(vis), len(pool)))
        scope = t("f_scope_std" if self.fil_std.get() else "f_scope_own")
        if self.fil_src:
            key, ip, when = self.fil_src
            self.fil_src_lbl.configure(text=t(key, ip, when) + " " + scope)
        else:
            self.fil_src_lbl.configure(text=t("f_nodata"))
        # ширина колонок - по заголовку и данным (жирный шрифт заголовка с запасом под стрелку)
        f = tkfont.nametofont("TkDefaultFont")
        hf = tkfont.nametofont("TkHeadingFont")
        cw = self.char_w
        for i, c in enumerate(self.FIL_COLS):
            extra = (int(self.row_h * 0.5) + cw * 2) if (self.fil_sq and c == "brand") else 0   # место под квадратик
            w = max([hf.measure(t("c_" + c) + " ▲") + cw * 2] + [f.measure(str(self.fil_values(r)[i])) + cw * 2 for r in pool]) + extra
            self.fil_w[c] = w
            tv.column(self.fil_cid(c), width=w, minwidth=cw * 4)
        self.fil_fit()

    def fil_fit(self, _ev=None):
        """Если колонки шире таблицы (крупный шрифт/узкое окно) - сужаем «Название», остальное листается."""
        tv = self.fil_tv
        W = tv.winfo_width()
        if W <= 1 or not getattr(self, "fil_w", None):
            return
        rest = sum(w for c, w in self.fil_w.items() if c != "name")
        left = W - rest - 2                    # «Название» занимает остаток, но не уже ~20 знаков (иначе - горизонтальная прокрутка)
        tv.column("name", width=max(left, min(self.fil_w["name"], self.char_w * 20)))

    def fil_from(self, db, opt, hpath):
        """Строки вкладки из файлов принтера (фон или главный поток)."""
        try:
            hm = core.load_h(hpath)[2] if hpath and os.path.isfile(hpath) else []
        except (OSError, UnicodeDecodeError, core.CoreError):
            hm = []
        return core.all_filaments(db, opt, hm)

    def on_fil_refresh(self):
        try:
            rem = self.remote()
        except core.CoreError as e:
            return messagebox.showerror(t("app"), tc(str(e)))
        hp, ip = self.hpath.get().strip() or None, self.ip.get().strip()

        def work():
            d = tempfile.mkdtemp(prefix="cfs_fil_")           # только скачивание во временную папку, на принтер ничего не пишется
            try:
                dbp, optp = rem.download(d)
                return self.fil_from(core.load_json(dbp), core.load_json(optp), hp)
            finally:
                for n in os.listdir(d):
                    try:
                        os.remove(os.path.join(d, n))
                    except OSError:
                        pass
                try:
                    os.rmdir(d)
                except OSError:
                    pass

        def done(rows):
            self.fil_set(rows, ("f_src_refresh", ip, core.datetime.datetime.now().strftime("%H:%M")))
            self.status.set(t("st_fil_done", len(rows)))
        self.in_thread(work, done, t("st_fil_reading"))

    def rebuild(self):
        """Смена темы/языка на лету: пересобрать виджеты, ввод и результаты сохраняются."""
        self.logtext = self.log.get("1.0", "end-1c")
        if self.logtext:
            self.logtext += "\n"
        for w in list(self.root.children.values()):
            if not isinstance(w, tk.Toplevel):
                w.destroy()
        self._style()
        self._build()

    def on_theme(self, _ev=None):
        self.theme = "dark" if self.cb_theme.current() == 1 else "light"
        self.save()
        self.rebuild()

    def on_lang(self, _ev=None):
        i = self.cb_lang.current()
        LANG["v"] = LANG_CODES[i] if 0 <= i < len(LANG_CODES) else "ru"
        self.save()
        self.rebuild()

    def pick_bk(self):
        p = filedialog.askdirectory(title=t("pick_bk"), initialdir=self.backup_base(), mustexist=False)
        if p:
            self.bkdir.set(os.path.normpath(p))
            if not self.R:
                self.bdir_var.set(t("bk_label", self.backup_base()))
            self.save()
            self.refresh_bk()

    @staticmethod
    def fmt_size(n):
        mb = n / 1048576.0
        txt = ("%.1f %s" % (mb, tr_raw("u_mb"))) if mb >= 0.1 else ("%.0f %s" % (n / 1024.0, tr_raw("u_kb")))
        txt = txt.replace(".", ",") if LANG["v"] in ("ru", "be", "de", "es", "fr", "pt") else txt
        return rtl_vis(txt) if rtl_active() else txt

    @staticmethod
    def fmt_stamp(name):
        m = re.match(r"^(\d{4})(\d{2})(\d{2})-(\d{2})(\d{2})", name)
        return "%s.%s.%s %s:%s" % (m.group(3), m.group(2), m.group(1), m.group(4), m.group(5)) if m else name

    def on_bk_del(self):
        """Удалить все копии в папке копий, кроме самой новой (после подтверждения)."""
        base = self.backup_base()
        bk = core.list_backups(base)
        if len(bk) < 2:
            return messagebox.showinfo(t("app"), t("bk_none", base, len(bk)))
        old, last = bk[:-1], bk[-1][0]
        size = sum(x[2] for x in old)
        msg = t("q_bk_del", len(old), self.fmt_size(size), base, last, self.fmt_stamp(last))
        if not messagebox.askyesno(t("app"), msg, default="no", yes=t("delete"), no=t("cancel")):
            return
        self.in_thread(lambda: core.delete_old_backups(base),
                       lambda r: (self.status.set(t("r_bk_del", r[0], self.fmt_size(r[1]), r[2])), self.refresh_bk(),
                                  messagebox.showinfo(t("app"), t("r_bk_del", r[0], self.fmt_size(r[1]), r[2]))),
                       t("bk_del"))

    def _all_items(self, parent=""):
        for i in self.tree.get_children(parent):
            yield i
            yield from self._all_items(i)

    def on_select(self, _ev=None):
        lines = []
        for iid in self.tree.selection():
            name = self.tree.item(iid, "text")
            what, mid, det = (list(self.tree.item(iid, "values")) + ["", "", ""])[:3]
            par = self.tree.parent(iid)
            if par and not name:                             # строка-поле: показать и материал
                name = self.tree.item(par, "text")
            lines.append(" | ".join(x for x in (name, what, ("ID " + mid) if mid else "", det) if x))
            for ch in self.tree.get_children(iid):           # у материала - все изменённые поля
                lines.append("    " + self.tree.item(ch, "values")[2])
        self.details.configure(state="normal")
        self.details.delete("1.0", "end")
        self.details.insert("1.0", "\n".join(lines))
        self.details.configure(state="disabled")

    # ---------- мелочи ----------
    def add_3mf(self):
        ps = filedialog.askopenfilenames(title=t("pick_3mf"), filetypes=[(t("f_3mf"), "*.3mf"), (t("f_all"), "*.*")])
        ps = [os.path.normpath(p) for p in (ps or ()) if p]
        if ps:
            self.lst.insert("end", *ps)

    def del_3mf(self):
        for i in reversed(self.lst.curselection()):
            self.lst.delete(i)

    def pick_h(self):
        p = filedialog.askopenfilename(title=t("pick_h"), filetypes=[("materials.h", "*.h"), (t("f_all"), "*.*")])
        if p:
            self.hpath.set(os.path.normpath(p))
            self.save()

    def copy_h(self):
        self.root.clipboard_clear()
        self.root.clipboard_append(self.htext.get("1.0", "end").rstrip("\n"))
        self.status.set(t("copied"))

    def on_reboot(self):
        try:
            rem = self.remote()                      # тот же вход: ключ или пароль (askpass)
        except core.CoreError as e:
            return messagebox.showerror(t("app"), tc(str(e)))
        if not messagebox.askyesno(t("app"), t("q_reboot", self.ip.get()), default="no"):
            return

        def work():
            rc, out = rem.run(rem.ssh + [rem.host, "reboot"], "перезагрузка", check=False)
            # 255 / «connection closed» - принтер оборвал связь, уходя в перезагрузку: это успех
            if rc in (0, 255) or "closed" in out.lower():
                return True
            raise core.CoreError(t("e_reboot", rc) + core.hint(out))
        self.in_thread(work, lambda ok: self.reboot_started(), t("st_send_reboot"))

    def on_open(self):
        p = self.ctx["bdir"] if (self.ctx and self.ctx.get("bdir") and os.path.isdir(self.ctx["bdir"])) else self.backup_base()
        try:
            os.makedirs(p, exist_ok=True)
        except OSError as e:
            return messagebox.showerror(t("app"), t("e_bkdir", p, e))
        open_folder(p)

    def logln(self, s):                         # можно звать из потока
        self.q.put(("log", tc(s)))

    def _poll(self):
        try:
            while True:
                kind, val = self.q.get_nowait()
                if kind == "log":
                    self.log.insert("end", val + "\n")
                    self.log.see("end")
                elif kind == "call":
                    val()
        except queue.Empty:
            pass
        self._after = self.root.after(100, self._poll)

    def set_busy(self, b, text=None):
        self.busy = b
        st = ["disabled"] if b else ["!disabled"]
        for w in [getattr(self, n, None) for n in ("b_check", "b_apply", "b_fil", "b_ping", "b_hupd", "b_bkdel")] + \
                list(getattr(self, "b_reboots", [])):
            if w is not None and w.winfo_exists():
                w.state(st)
        if text:
            self.status.set(text)
        self.root.configure(cursor="watch" if b else "")
        if not b:
            self.update_state()
            self.refresh_pc()

    def in_thread(self, work, done, text):
        """work() в фоне; done(результат) - в окне. Ошибки - диалогом."""
        self.set_busy(True, text)

        def run():
            try:
                res = work()
                self.q.put(("call", lambda: (self.set_busy(False), done(res))))
            except core.CoreError as e:
                msg = tc(str(e))
                self.logln(t("l_error", msg))
                self.q.put(("call", lambda: (self.set_busy(False, t("st_err")), messagebox.showerror(t("app"), msg))))
            except Exception:
                tb = traceback.format_exc()
                self.logln(tb)
                self.q.put(("call", lambda: (self.set_busy(False, t("st_err")),
                                              messagebox.showerror(t("app"), t("e_unexp", tb.splitlines()[-1])))))
        threading.Thread(target=run, daemon=True).start()

    def remote(self):
        ip, user = self.ip.get().strip(), self.user.get().strip() or "root"
        if not ip:
            raise core.CoreError(t("e_noip"))
        extra = ["-o", "StrictHostKeyChecking=accept-new", "-o", "ConnectTimeout=10"]
        pw = self.pw.get()
        if pw:
            env = self.askpass.env(pw)
            extra += ["-o", "NumberOfPasswordPrompts=1"]
        else:
            env = None
            extra += ["-o", "BatchMode=yes"]                    # без пароля: только ключ, не зависать на вопросе
        ssh, scp = core.default_cmds(extra, persist=600)       # Linux: общее соединение живёт до 10 мин простоя, закрывается при выходе
        ssh = core.cmd_from(None, "CFS_SSH", ssh)
        scp = core.cmd_from(None, "CFS_SCP", scp)
        if not os.environ.get("CFS_SSH"):
            self.mux_hosts.add("%s@%s" % (user, ip))               # закрыть при выходе
        return core.Remote("%s@%s" % (user, ip), ssh, scp, log=self.logln, env=env, stdin_tty=False)

    # ---------- Проверить ----------
    def collect(self):
        projects = list(self.lst.get(0, "end"))
        if not projects:
            raise core.CoreError(t("e_no3mf"))
        for p in projects:
            if not os.path.isfile(p):
                raise core.CoreError(t("e_nofile", p))
        hp = self.hpath.get().strip() or None
        if hp and not os.path.isfile(hp):
            raise core.CoreError(t("e_nofile", hp))
        self.save()
        # всё, что читается из окна, - здесь, в главном потоке (Tk не любит вызовы из фона)
        return dict(projects=projects, h=hp, keep=self.keep.get(), clean=self.clean.get(),
                    rmprint=self.rmprint.get(), remote=self.remote(), base=self.backup_base(), hupd=self.hupd.get(),
                    sig=self.sig())

    def check_work(self, opts):
        """Фон: скачать с принтера в новую папку копий и посчитать план."""
        rem = opts["remote"]
        stamp = core.stamp_now()
        self.logln(t("l_download"))
        tmp = tempfile.mkdtemp(prefix="cfs_chk_")          # «Проверить» ничего не сохраняет в папку копий: оригиналы держим в памяти
        try:
            dbp, optp = rem.download(tmp)
            orig = {}
            for pth in (dbp, optp):
                with open(pth, "rb") as fh:
                    orig[os.path.basename(pth)] = fh.read()
            db, opt = core.load_json(dbp), core.load_json(optp)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
        fil = self.fil_from(db, opt, opts["h"])            # для вкладки «Филаменты»: как сейчас на принтере
        R = core.plan(opts["projects"], db, opt, core.load_h(opts["h"]),
                      keep=opts["keep"], clean=opts["clean"], remove_print=opts["rmprint"])
        for name, what, mid, det, _tag, kids in self.rows(R):  # журнал - в языке окна
            self.logln("  ".join(x for x in (what.upper(), name, mid and "ID " + mid, det) if x))
            for k in kids:
                self.logln("      " + k)
        return R, dict(bdir=None, stamp=stamp, orig=orig, remote=rem, opts=opts,
                       fil=(fil, ("f_src_check", rem.host.split("@")[-1], core.datetime.datetime.now().strftime("%H:%M"))))

    def rows(self, R):
        """Строки таблицы из плана: (материал, действие, ID, подробности, тег, вложенные строки)."""
        out = []
        for x in R["added"]:
            det = (t("d_addv", x["noz"], x["template"], x["nozzle"], x["bed"]) if x.get("variant")
                   else t("d_add", x["noz"], x["type"], x["nozzle"], x["bed"], x["template"]))
            out.append((x["name"], t("w_add"), x["id"], det, "new", []))
        for x in R["updated"]:
            out.append((x["name"], t("w_upd"), x["id"], t("d_upd", x["noz"], len(x["diff"])), "upd",
                        ["%s: %s -> %s" % d for d in x["diff"]]))
        for pc in R["print_copies"]:
            out.append((pc["name"], t("w_pc_del") if R["removed_print"] else t("w_pc_keep"), pc["id"],
                        t("d_pc", pc["brand"]), "pc", []))
        for s in R["dup_acts"]:
            out.append((t("printer_files"), t("w_dup_clean") if R["cleaned"] else t("w_dup"), "", tc(s), "dup", []))
        if R["h_dups"]:
            out.append((t("printer_files"), t("w_dup"), "", t("d_hdup", R["h_dups"]), "dup", []))
        for r in R.get("h_renames", ()):
            out.append(("materials.h", t("w_hren"), r["id"],
                        t("d_hren", r["old_vendor"], r["old_name"], r["new_vendor"], r["new_name"]), "upd", []))
        for s in R["notes"]:
            out.append(("", t("w_note"), "", tc(s), "skip", []))
        for x in R["skipped"]:
            why = ("%s %s: %s" % (t("noz_w"), x["noz"], tc(x["why"]))) if x.get("noz") else tc(x["why"])
            out.append((x["name"], t("w_skip"), x.get("id", ""), why, "skip", []))
        return out

    def show(self, R, ctx, keep_state=False):
        self.R, self.ctx = R, ctx
        if not keep_state:                               # новая проверка: запомнить, по чему проверяли, и когда
            ctx.setdefault("sig", (ctx.get("opts") or {}).get("sig"))
            ctx.setdefault("when", core.datetime.datetime.now().strftime("%H:%M"))
            self.uploaded = self.h_written = None
        if ctx.get("fil"):                               # свежая проверка - обновить вкладку «Филаменты» (один раз)
            self.fil_set(*ctx.pop("fil"))
        self.bdir_var.set(t("bk_label", ctx.get("bdir") or self.backup_base()))
        tr = self.tree
        tr.delete(*tr.get_children())
        for name, what, mid, det, tag, kids in self.rows(R):
            node = tr.insert("", "end", text=name, values=(what, mid, det), tags=(tag,), open=True)
            for k in kids:
                tr.insert(node, "end", text="", values=("", "", k), tags=(tag,))
        f = tkfont.nametofont("TkDefaultFont")          # колонка «Подробности» по самому длинному тексту
        longest = max([f.measure(str(tr.item(i, "values")[2])) for i in self._all_items()] + [self.char_w * 70])
        tr.column("detail", width=longest + self.char_w * 3, stretch=False)
        self.details.configure(state="normal"); self.details.delete("1.0", "end"); self.details.configure(state="disabled")
        self.htext.delete("1.0", "end")
        if R["h_lines"]:
            self.htext.insert("1.0", "\n".join(R["h_lines"]) + "\n")
        self.pv_sum.configure(text=t("pv_sum", len(R["added"]), len(R["updated"]), len(R["dup_acts"]) + (1 if R["h_dups"] else 0),
                                     len(R["skipped"])))
        if not keep_state:
            self.status.set(t("st_checked", len(R["added"]), len(R["updated"]), len(R["dup_acts"]), len(R["print_copies"]))
                            if R["changed"] else t("st_nochange"))
        self.update_state()

    def on_check(self):
        try:
            opts = self.collect()
        except core.CoreError as e:
            return messagebox.showerror(t("app"), tc(str(e)))
        self.show_page("up")
        self.in_thread(lambda: self.check_work(opts), lambda res: self.show(*res), t("st_checking"))

    # ---------- Применить ----------
    def on_apply(self):
        if self.check_state() != "checked":            # кнопка неактивна; защита и для вызова из кода
            self.status.set(t("e_need_check"))
            return
        try:
            opts = self.collect()
        except core.CoreError as e:
            return messagebox.showerror(t("app"), tc(str(e)))
        # всегда свежая проверка (файлы на принтере могли измениться), потом подтверждение
        self.in_thread(lambda: self.check_work(opts), lambda res: self.confirm_apply(*res), t("st_checking"))

    def _h_warn_text(self, R):
        """Расчёт флеша materials.h после правок (+ мягкое предупреждение) для окна подтверждения."""
        return self.flash_block(R.get("h_flash"))

    def h_plan(self, R, ctx):
        """(путь, писать ли materials.h). Пишем, если путь указан, галочка включена и в файле есть что менять."""
        hp = ctx["opts"].get("h")
        return hp, bool(hp and self.hupd.get() and R["h_changed"])

    def h_text(self, R, ctx):
        """Абзац про materials.h для окна подтверждения ('' если файл не указан или галочка снята)."""
        hp, hw = self.h_plan(R, ctx)
        if hw:
            n, v, k = core.h_summary(R)
            return t("q_h_part", n, v, k, hp, ctx["stamp"]) + self._h_warn_text(R)
        if hp and self.hupd.get():
            return t("q_h_same")
        return ""

    def confirm_apply(self, R, ctx):
        self.show(R, ctx)
        lock, ip = self.lock.get(), self.ip.get()
        hp, hw = self.h_plan(R, ctx)
        hpart = self.h_text(R, ctx)
        if not R["changed"]:
            if hw:                                   # на принтере менять нечего, а materials.h устарел
                if messagebox.askyesno(t("app"), t("q_nochange_h", hpart)):
                    self.in_thread(lambda: self.apply_work(R, ctx, upload=False, lock=lock, hw=True),
                                   self.applied, t("st_upload"))
                return
            if lock and messagebox.askyesno(t("app"), t("q_nochange_lock") + ("\n\n" + hpart if hpart else "")):
                self.in_thread(lambda: self.apply_work(R, ctx, upload=False, lock=True), self.applied, t("st_lock"))
            return
        msg = t("q_upload", ip, len(R["added"]), len(R["updated"]), len(R["dup_acts"]) if R["cleaned"] else 0,
                len(R["print_copies"]) if R["removed_print"] else 0, ctx["stamp"],
                os.path.join(ctx["opts"]["base"], ctx["stamp"]))
        if hpart:
            msg += "\n\n" + hpart
        if not messagebox.askyesno(t("app"), msg):
            self.status.set(t("st_cancel"))
            return
        self.in_thread(lambda: self.apply_work(R, ctx, upload=True, lock=lock, hw=hw), self.applied, t("st_upload"))

    def apply_work(self, R, ctx, upload, lock, hw=False):
        rem, res = ctx["remote"], dict(uploaded=False, lock=None, h=None)
        hp = ctx["opts"].get("h")
        if hw and not core.h_is_current(R, hp):         # файл правили после проверки: принтер не трогаем
            raise core.CoreError(t("e_h_changed", hp))
        if upload:                                       # копия оригиналов - только перед заливкой
            try:
                ctx["bdir"] = core.make_backup(ctx["opts"]["base"], ctx["stamp"], ctx["orig"])
                core.save_h_lines(R, os.path.join(ctx["bdir"], "materials_h_lines.txt"))
            except OSError as e:
                raise core.CoreError(t("e_bkdir", ctx["opts"]["base"], e))
            self.logln(t("l_backup", ctx["bdir"]))
            ndir = os.path.join(ctx["bdir"], "new")
            os.makedirs(ndir, exist_ok=True)
            core.write_result(R, os.path.join(ndir, "material_database.json"), os.path.join(ndir, "material_option.brands.json"))
            rem.install(ndir, ctx["stamp"])
            res["uploaded"] = True
            self.logln(t("l_uploaded", ctx["stamp"]))
        if hw:                                           # принтер обновлён успешно (иначе сюда не дойдём) - пишем materials.h
            try:
                bak = core.update_h_file(R, hp, ctx["stamp"], ctx.get("bdir"), sync_other=False)
                res["h"] = ("written", bak)
                res["sync"] = list(core.LAST_SYNC)
                self.logln(t("l_h_written", hp, bak))
                self._log_sync(res["sync"])
            except OSError as e:
                res["h"] = ("error", str(e))
                self.logln(t("r_h_err", e))
        elif hp and ctx["opts"].get("hupd") and not R["h_changed"]:
            res["h"] = ("same", None)
        if res["uploaded"]:                               # вкладка «Филаменты»: состояние после заливки
            res["fil"] = (self.fil_from(R["db"], R["opt"], hp),
                          ("f_src_upload", ctx["remote"].host.split("@")[-1], core.datetime.datetime.now().strftime("%H:%M")))
        if lock:
            res["lock"] = rem.lock(ctx["stamp"])
            self.logln(t("l_lock", "LOCK_OK" if res["lock"] else t("lock_fail")))
        return res

    def applied(self, res):
        if self.ctx and self.ctx.get("bdir"):
            self.bdir_var.set(t("bk_label", self.ctx["bdir"]))
        if res["uploaded"]:                              # по этой проверке уже залито: для новой заливки - новая проверка
            self.uploaded = core.datetime.datetime.now().strftime("%H:%M")
        if res.get("h") and res["h"][0] == "written":
            self.h_written = res["h"][1]
        self._warn_sync(res.get("sync", []))
        self.update_state()
        self.refresh_bk()
        if res.get("fil"):
            self.fil_set(*res["fil"])
        txt = []
        if res["uploaded"]:
            txt.append(t("r_uploaded"))
        h = res.get("h")
        if h and h[0] == "written":
            txt.append(t("r_h_written", h[1]))
        elif h and h[0] == "same":
            txt.append(t("r_h_same"))
        elif h and h[0] == "error":
            txt.append(t("r_h_err", h[1]))
        if res["lock"] is True:
            txt.append(t("r_lock_ok"))
        elif res["lock"] is False:
            txt.append(t("r_lock_fail"))
        self.status.set(" ".join(txt) or t("st_done"))
        if res["uploaded"]:
            return self.reread_after_upload(txt)
        self.finish_upload(txt, False)

    def reread_after_upload(self, txt):
        """После заливки: перечитать принтер той же проверкой (Филаменты + кэш, materials.h, предпросмотр).
        Обычно получается «без изменений», и кнопка «Залить» остаётся неактивной. Перезагрузка - только после этого."""
        up, bd = self.uploaded, (self.ctx or {}).get("bdir")
        try:
            opts = self.collect()
        except core.CoreError as e:
            txt.append(t("r_reread_fail", tc(str(e))))
            return self.finish_upload(txt, True)
        self.logln(t("l_reread"))

        def work():
            try:
                return self.check_work(opts)
            except core.CoreError as e:
                return e

        def done(res):
            if isinstance(res, Exception):
                self.logln(t("r_reread_fail", tc(str(res))))
                txt.append(t("r_reread_fail", tc(str(res))))
            else:
                R, ctx = res
                ctx["after_up"], ctx["bdir"] = up, bd           # папка копий - та, что создана заливкой
                if ctx.get("fil"):
                    ctx["fil"] = (ctx["fil"][0], ("f_src_upload",) + ctx["fil"][1][1:])
                self.show(R, ctx)
                txt.append(t("r_reread_same") if not R["changed"] else t("r_reread_left", len(R["added"]), len(R["updated"])))
                self.logln(txt[-1])
            self.status.set(txt[-1])
            self.finish_upload(txt, True)
        self.in_thread(work, done, t("st_reread"))

    def finish_upload(self, txt, uploaded):
        if uploaded and self.reboot.get():
            if messagebox.askyesno(t("app"), t("q_reboot_after", "\n".join(txt)), default="no"):
                rem = self.ctx["remote"]
                self.in_thread(lambda: rem.reboot(), lambda r: self.reboot_started(), t("st_send_reboot"))
                return
        messagebox.showinfo(t("app"), "\n".join(txt) + (t("r_brands_hint") if uploaded else ""))

    REBOOT_WAIT = 240                                           # сколько секунд ждать принтер после перезагрузки

    def reboot_started(self):
        """Команда reboot отправлена: в карточке «перезагружается…», связь проверяется сама, пока принтер не вернётся."""
        self.logln(t("l_reboot_sent"))
        self.status.set(t("st_rebooting"))
        self._ping_gen += 1
        self.pinging = False
        self.ping = ("reboot",)
        self._reboot_until = time.time() + self.REBOOT_WAIT
        self.refresh_pc()
        if not os.environ.get("CFS_NO_AUTOPING"):
            self._ping_later(int(self.REBOOT_DELAY * 1000))

    REBOOT_DELAY = 40                                           # первая проверка связи через столько секунд после reboot

    def on_close(self):
        if self.busy and not messagebox.askyesno(t("app"), t("q_close")):
            return
        if self.col_dirty() and not messagebox.askyesno(t("app"), t("q_close_col"), default="no"):
            return
        self.save()
        self._ping_gen += 1
        if not os.environ.get("CFS_SSH"):                       # закрыть общие SSH-соединения (ControlMaster, только Linux)
            for h in sorted(self.mux_hosts):
                if core.mux_exit(h, timeout=3):
                    print(t("l_mux_exit", h))
        self.askpass.cleanup()
        try:
            self.root.after_cancel(self._after)
        except (tk.TclError, AttributeError):
            pass
        self.root.destroy()


def main():
    root = tk.Tk()
    App(root)
    root.mainloop()


if __name__ == "__main__":
    main()
