#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
3mf_to_printer.py - добавляет филаменты из проекта Creality Print (.3mf) в базу материалов
принтера Creality SparkX i7 (CFS), в меню брендов на экране и в скетч станции меток (materials.h).

Режим 1 (основной) - прямо с принтером по SSH:
  python3 3mf_to_printer.py проект.3mf --printer            (IP по умолчанию 192.168.1.100)
  python3 3mf_to_printer.py проект.3mf --printer 192.168.1.100 [materials.h]
  Скачивает файлы (scp -O) в ./cfs_backup/ГГГГммдд-ЧЧММСС/, показывает изменения, спрашивает y/N,
  делает копию *.bak-ДАТА на принтере, заливает новые файлы, ставит/проверяет блокировку
  material_option.json от облака (rc.local + bind-mount только для чтения) и предлагает перезагрузку.

Окно для Linux/Windows: 3mf_to_printer_gui.py (лежит рядом, использует этот файл).

Режим 2 - локальные файлы, обновляются НА МЕСТЕ (рядом копия *.bak-ДАТА):
  python3 3mf_to_printer.py проект.3mf material_database.json material_option.brands.json [materials.h]

Ключи:
  --dry-run    только показать изменения, ничего не писать на принтер/в файлы
  --out ПАПКА  (режим 2) записать результат в ПАПКУ, исходники не трогать
  --keep       уже существующие материалы не трогать (по умолчанию их параметры заменяются
               значениями из 3mf, ID остаётся прежним; в отчёте видно старое -> новое)
  -y           не спрашивать подтверждение заливки
  --clean      сразу чистить найденные дубли (без вопроса)
  --no-lock    не трогать блокировку material_option.json
  --no-h       materials.h только читать, файл не менять (иначе, если путь указан, он обновляется вместе с принтером:
               копия materials.h.bak-ДАТА, новые строки/производители в конец, у существующих ID правятся номер
               производителя и название на месте)
  --remove-print-copies  удалить записи, которые принтер сам дописал при печати
               (системный ID 0000x с чужим именем, напр. 00003 'PlastOFF PETG'); по умолчанию не трогаются
  --reboot     перезагрузить принтер после заливки без вопроса
  SSH/SCP можно подменить: --ssh-cmd "ssh -p 22", --scp-cmd "scp -O" или переменные CFS_SSH / CFS_SCP.

Правила, проверенные на принтере:
  * в material_database.json у своих материалов brand ОБЯЗАТЕЛЬНО "Generic"
    (свой бренд там роняет меню производителей); бренд остаётся в имени: "StarPlast PETG";
  * ID 5 цифр, свои с 90001, новый = максимальный 9xxxx + 1;
  * запись - копия Generic-записи того же типа (PLA/PETG/TPU...) со всеми ключами (и kvParam);
  * result.count = число записей, result.version = "9876543210";
  * material_option.brands.json: бренд -> тип -> имена через "\\n" (это меню брендов на экране);
  * бренды и имена сравниваются без учёта регистра, пробелов и знаков (KINGROON = KingRoon);
  * СОПЛО: запись базы имеет поле nozzleDiameter (["0.4"]). Сопло берётся из 3mf (nozzle_diameter,
    запасные: printer_variant, printer_settings_id, print_settings_id, суффикс в имени филамента, иначе 0.4
    с предупреждением). Для одного материала (один ID) может быть по записи на каждое сопло: «уже есть»
    ищется по (имя, сопло), запись под другое сопло создаётся копией с тем же ID. Значения других сопел
    не затрагиваются. ВАЖНО: принимает ли прошивка записи с nozzleDiameter != ["0.4"], не проверено.
"""
import argparse, copy, datetime, json, os, re, shlex, shutil, subprocess, sys, unicodedata, zipfile

# ---------- ПРОФИЛЬ ЭТОГО ПРОЕКТА (фиксированный, переключателя прошивок нет) ----------
FIXED_PROFILE = "nano"        # "nano" - обычная Arduino Nano (30 720 Б) | "optiboot" - Optiboot Uno/Nano (32 256 Б)

# значения по умолчанию - относительно папки программы (рядом лежат printer_db и arduino); если их нет, не используются
_ROOT = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
DEF_DB = os.path.join(_ROOT, "printer_db", "backup", "material_database.working_generic_90001-90007.json")
DEF_OPT = os.path.join(_ROOT, "printer_db", "upload", "material_option.json")
DEF_H = os.path.join(_ROOT, "arduino", "cfs_touch_station", "materials.h")


# папки скетчей станции рядом с программой: (папка комплекта, папка скетча); основной - первый.
# Старые имена (до 11.12.2026) оставлены запасным вариантом, если у пользователя осталась старая папка.
SKETCH_KITS = (("", "cfs_st7789_station"), ("..", "cfs_st7789_station"), ("", "cfs_st7789_nano"), ("", "cfs_st7789_optiboot_uno_nano"), ("cfs_st7789_nano_kit", "cfs_st7789_nano"))   # единый скетч cfs_st7789_station рядом с программой; остальные - старые имена (запасной вариант)


def find_sketch_h():
    """materials.h скетча станции внутри этого проекта: <папка программы>/cfs_st7789_station/materials.h (или старые cfs_st7789_nano/, cfs_st7789_optiboot_uno_nano/)
    Нет такой папки - None, программа работает как раньше."""
    heres = [os.path.dirname(os.path.abspath(__file__))]
    if getattr(sys, "frozen", False):              # собранная программа (exe / AppImage): ищем рядом с самим файлом программы
        for x in (os.environ.get("APPIMAGE"), sys.executable):
            if x:
                heres.append(os.path.dirname(os.path.abspath(x)))
    for here in heres:
        for kit, sk in SKETCH_KITS:
            first = os.path.normpath(os.path.join(here, kit, sk, "materials.h"))
            if os.path.isfile(first):
                return first
    return None


def find_sketch_hs():
    """materials.h встроенного скетча этого проекта (список из одного файла: второго скетча в проекте нет,
    поэтому «соседей» для синхронизации не бывает). Нет файла - пустой список."""
    p = find_sketch_h()
    return [p] if p else []


def find_sketch_h_for(profile):
    """materials.h встроенного скетча профиля (FIRMWARE_PROFILES) рядом с программой. Нет - None."""
    pr = FIRMWARE_PROFILES.get(profile)
    if not pr:
        return None
    heres = [os.path.dirname(os.path.abspath(__file__))]
    if getattr(sys, "frozen", False):
        for x in (os.environ.get("APPIMAGE"), sys.executable):
            if x:
                heres.append(os.path.dirname(os.path.abspath(x)))
    for here in heres:
        for kit, sk in pr["kits"]:
            p = os.path.normpath(os.path.join(here, kit, sk, "materials.h"))
            if os.path.isfile(p):
                return p
    return None


# ---------- профиль прошивки станции: свой скетч, свой лимит Flash ----------
NANO_FLASH_LIMIT = 30720           # обычный загрузчик Nano (2 КБ)
FLASH_LIMIT = NANO_FLASH_LIMIT
FLASH_NEAR_MARGIN = 256            # оранжевое предупреждение, когда запас меньше этого числа байт
FIRMWARE_PROFILES = {
    "nano": dict(label="Nano", limit=FLASH_LIMIT, kits=SKETCH_KITS),
}
assert FIXED_PROFILE in FIRMWARE_PROFILES
FIRMWARE_ORDER = (FIXED_PROFILE,)
SKETCH_H_FOR = {k: find_sketch_h_for(k) for k in FIRMWARE_ORDER}   # встроенный materials.h профиля (или None)

SKETCH_H = find_sketch_h()          # путь по умолчанию для materials.h (в окне подставляется, если свой путь не сохранён)
if SKETCH_H:
    DEF_H = SKETCH_H
VERSION = "9876543210"
# известные бренды: как писать правильно (ключ - в нижнем регистре)
BRANDS = {"starplast": "StarPlast", "plastoff": "PlastOFF", "fdplast": "FDPlast", "kingroon": "Kingroon"}
SYSTEM_BRANDS = {"generic", "creality"}          # системные филаменты не добавляем
TYPES = {"PLA", "PETG", "ABS", "ASA", "TPU", "PA", "PC", "PET", "PVA", "HIPS", "PLA-CF", "PETG-CF"}
DEF_IP = "192.168.1.100"
R_DB = "/mnt/UDISK/creality/userdata/box/material_database.json"
R_OPT = "/mnt/UDISK/creality/userdata/material_option.brands.json"      # мастер-копия меню брендов
R_BOXOPT = "/mnt/UDISK/creality/userdata/box/material_option.json"      # её читает принтер (bind-mount)
# строка блокировки в /etc/rc.local (уже проверена на принтере)
RC_LINE = ("F=%s; M=%s; cp $M $F; mount --bind $M $F && mount -o remount,ro,bind $F" % (R_BOXOPT, R_OPT))
# Заводские записи базы (ID -> имя) из прошивки SparkX i7 (material_database.orig.json).
# Запись с системным ID (< 90000) и ДРУГИМ именем принтер сам дописывает при печати 3mf
# (слайсер шлёт filament_id 00003 + имя пресета) - это «копия от печати», не наш материал.
FACTORY = {
    "00001": "Generic PLA",
    "00002": "Generic PLA-Silk",
    "00003": "Generic PETG",
    "00004": "Generic ABS",
    "00005": "Generic TPU",
    "00006": "Generic PLA-CF",
    "00007": "Generic ASA",
    "00014": "Generic PETG-CF",
    "00026": "Generic TPU 64D",
    "01001": "Hyper PLA",
    "01003": "Hyper Luminous",
    "01004": "Hyper Stardust",
    "01601": "Soleyin Ultra PLA",
    "02001": "Hyper PLA-CF",
    "03001": "Hyper ABS",
    "04001": "CR-PLA",
    "05001": "CR-Silk",
    "06001": "CR-PETG",
    "06002": "Hyper PETG",
    "06003": "Hyper PETG-CF",
    "06005": "Soleyin Basic PETG",
    "07001": "CR-ABS",
    "08001": "Ender-PLA",
    "09001": "EN-PLA+",
    "09002": "ENDER FAST PLA",
    "10001": "HP-TPU",
    "14001": "CR-PLA Matte",
    "15001": "CR-PLA Fluo",
    "16001": "CR-TPU",
    "19001": "HP-ASA",
    "29001": "Hyper Marble",
}
H_NAME_MAX = 13                                   # длина названия в materials.h (char name[14])
# строки производителей и материалов в materials.h: экран станции (ST7789) знает только ASCII,
# а « " » и « \\ » ломают C-строку, поэтому оставляем только английские буквы, цифры, пробел и - + . / ( ) _
H_TEXT_CHARS = frozenset("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789 -+./()_")
_TRANSLIT = {"а": "a", "б": "b", "в": "v", "г": "g", "д": "d", "е": "e", "ё": "yo", "ж": "zh", "з": "z", "и": "i",
             "й": "y", "к": "k", "л": "l", "м": "m", "н": "n", "о": "o", "п": "p", "р": "r", "с": "s", "т": "t",
             "у": "u", "ф": "f", "х": "kh", "ц": "ts", "ч": "ch", "ш": "sh", "щ": "shch", "ъ": "", "ы": "y", "ь": "",
             "э": "e", "ю": "yu", "я": "ya", "і": "i", "ў": "u", "ґ": "g", "є": "ye", "ї": "yi",
             "ß": "ss", "æ": "ae", "œ": "oe", "ø": "o", "ł": "l", "đ": "d", "þ": "th"}


def h_ascii(s):
    """Название -> только символы H_TEXT_CHARS: кириллица транслитерируется, диакритика снимается (é -> e),
    прочее (иероглифы, арабские буквы, | " \\ и т.п.) убирается; лишние пробелы схлопываются."""
    out = []
    for ch in str(s or ""):
        lo = ch.lower()
        if lo in _TRANSLIT:
            r = _TRANSLIT[lo]
            out.append(r[:1].upper() + r[1:] if ch != lo else r)
            continue
        for c in unicodedata.normalize("NFKD", ch):
            if c in H_TEXT_CHARS:
                out.append(c)
            elif not unicodedata.combining(c) and (c.isspace() or c in "|,;:&"):
                out.append(" ")
    return " ".join("".join(out).split())


def norm(s):
    """Для сравнения: без регистра, пробелов и знаков (KINGROON = King-Roon = kingroon)."""
    return re.sub(r"[^0-9a-zа-яё]", "", str(s).lower())


class CoreError(Exception):
    """Понятная ошибка для пользователя (в консоли печатается, в окне - показывается диалогом)."""


def is_custom(mid):
    """Свои ID 9xxxx - защищены: дедупликация их не удаляет из-за системных записей."""
    return bool(re.fullmatch(r"9\d{4}", str(mid)))


def kind(e):
    """custom | factory | print_copy | system (системный ID, которого нет в заводском списке - не трогаем)."""
    b = e.get("base") or {}
    mid, name = str(b.get("id", "")), b.get("name", "")
    if is_custom(mid):
        return "custom"
    if mid in FACTORY:
        return "factory" if norm(name) == norm(FACTORY[mid]) else "print_copy"
    return "system"


def die(msg):
    raise CoreError(msg)


def load_json(path):
    try:
        with open(path, encoding="utf-8-sig") as f:
            return json.load(f)
    except Exception as e:
        die("не читается JSON %s: %s" % (path, e))


def dump_json(obj, path):
    with open(path, "w", encoding="utf-8", newline="\n") as f:      # всегда LF, и в Windows
        json.dump(obj, f, indent="\t", ensure_ascii=False)


# ---------- сопло ----------
DEF_NOZZLE = "0.4"
NOZ_RE = re.compile(r"(\d+(?:\.\d+)?)\s*(?:mm)?\s*nozzle", re.I)             # "... 0.2 nozzle"
SUFFIX_RE = re.compile(r"\s+(\d+(?:\.\d+)?)\s*(?:mm)?\s*(?:nozzle)?\s*$", re.I)    # "FDPlast PETG 0.2"


def fmt_noz(v):
    """'0.20' / 0.2 / '0.2mm' -> '0.2'; не похоже на диаметр сопла (0.1..1.5) -> None."""
    try:
        x = float(re.sub(r"[^0-9.]", "", str(v)))
    except ValueError:
        return None
    return "%g" % x if 0.1 <= x <= 1.5 else None


def noz_of(e):
    """Сопла записи базы как список строк ('0.4')."""
    return [fmt_noz(x) or str(x) for x in (e.get("nozzleDiameter") or [])]


def slot_noz(sid):
    """Сопло, указанное в имени пресета: '... @SPARKX i7 0.2 nozzle' или 'Имя 0.2'. Нет - None."""
    m = NOZ_RE.search(sid)
    if m:
        return fmt_noz(m.group(1))
    m = SUFFIX_RE.search(re.sub(r"\s*@.*$", "", sid))
    return fmt_noz(m.group(1)) if m else None


def detect_nozzle(cfg, ids):
    """Сопло проекта. Порядок источников (надёжный -> запасной):
    nozzle_diameter, printer_variant, printer_settings_id, print_settings_id, суффиксы имён филаментов.
    Возвращает (сопло, источник, [предупреждения]). Ничего не найдено -> 0.4 с предупреждением."""
    warns, found = [], []
    nd = cfg.get("nozzle_diameter")
    vals = [fmt_noz(x) for x in (nd if isinstance(nd, list) else [nd])] if nd else []
    vals = [v for v in vals if v]
    if vals:
        found.append((vals[0], "nozzle_diameter"))
        if len(set(vals)) > 1:
            warns.append("в nozzle_diameter несколько разных сопел %s, беру первое (%s)" % (sorted(set(vals)), vals[0]))
    for key in ("printer_variant", "printer_settings_id", "print_settings_id"):
        v = cfg.get(key)
        v = v[0] if isinstance(v, list) and v else v
        if not v:
            continue
        m = NOZ_RE.search(str(v))
        n = fmt_noz(m.group(1)) if m else (fmt_noz(v) if key == "printer_variant" else None)
        if n:
            found.append((n, key))
    sl = [slot_noz(x) for x in ids]
    sl = [x for x in sl if x]
    if sl and not found:                               # имена - только запасной источник
        found.append((sl[0], "filament name"))
    if not found:
        warns.append("сопло в 3mf не указано, принято %s" % DEF_NOZZLE)
        return DEF_NOZZLE, "default", warns
    noz, src = found[0]
    other = sorted({n for n, _ in found if n != noz})
    if other:
        warns.append("источники сопла расходятся: %s; беру %s (%s)" %
                     (", ".join("%s=%s" % (k, n) for n, k in found), noz, src))
    return noz, src, warns


# ---------- чтение 3mf ----------
def read_3mf(path, known_brands, info=None):
    """Возвращает список филаментов: dict(brand, name, short, type, noz, params...).
    info - необязательный список: в него добавляется (имя файла, сопло, источник, [предупреждения])."""
    try:
        z = zipfile.ZipFile(path)
        cfg = json.loads(z.read("Metadata/project_settings.config"))
    except Exception as e:
        die("не удалось прочитать %s (нужен проект Creality Print .3mf): %s" % (path, e))
    ids = cfg.get("filament_settings_id") or []
    if not ids:
        die("в %s нет filament_settings_id" % path)
    pnoz, psrc, pwarn = detect_nozzle(cfg, ids)
    if info is not None:
        info.append((os.path.basename(path), pnoz, psrc, list(pwarn)))

    def g(key, i, default=None):
        v = cfg.get(key)
        if isinstance(v, list) and v:
            return str(v[i] if i < len(v) else v[-1])
        return default

    out = []
    for i, sid in enumerate(ids):
        snoz = slot_noz(sid)
        clean = re.sub(r"\s*@.*$", "", sid).strip()                       # " @Creality ..." 
        clean = re.sub(r"\s+\d+(\.\d+)?\s*(mm)?\s*(nozzle)?$", "", clean, flags=re.I).strip()  # " 0.4"
        words = clean.split()
        ftype = (g("filament_type", i) or "").strip() or "PLA"
        vendor = (g("filament_vendor", i) or "").strip()
        if not words:
            continue
        # бренд = первое слово имени пресета (filament_vendor в 3mf бывает неверным, напр. Generic у FDPlast)
        if words[0].upper() in TYPES and vendor:      # имя без бренда, напр. "PLA Matte"
            brand_raw, rest = vendor, words
        else:
            brand_raw, rest = words[0], words[1:]
        brand = known_brands.get(norm(brand_raw), brand_raw)
        rest = [w.upper() if w.upper() in TYPES or w.upper() in ("HS", "CF", "GF") else w for w in rest]
        short = " ".join(rest) or ftype
        warns = []
        if snoz and snoz != pnoz:                      # проект главнее имени пресета
            warns.append("%s: в имени сопло %s, а проект под %s - беру %s" % (sid, snoz, pnoz, pnoz))
        out.append(dict(
            sid=sid, brand=brand, name=(brand + " " + short).strip(), short=short, type=ftype.upper(),
            noz=pnoz, noz_src=psrc, warns=warns,
            nozzle=g("nozzle_temperature", i), nozzle0=g("nozzle_temperature_initial_layer", i),
            hot=g("hot_plate_temp", i), hot0=g("hot_plate_temp_initial_layer", i),
            tex=g("textured_plate_temp", i), tex0=g("textured_plate_temp_initial_layer", i),
            flow=g("filament_flow_ratio", i), pa=g("pressure_advance", i),
            mvs=g("filament_max_volumetric_speed", i), density=g("filament_density", i),
            tmin=g("nozzle_temperature_range_low", i), tmax=g("nozzle_temperature_range_high", i)))
    return out


# ---------- material_database.json ----------
def pick_by_nozzle(entries, noz):
    """Из записей одного материала: с нужным соплом, иначе 0.4, иначе первая."""
    for want in (noz, DEF_NOZZLE):
        for e in entries:
            if want in noz_of(e):
                return e
    return entries[0]


def find_template(lst, ftype):
    gen = [e for e in lst if kind(e) == "factory" and e["base"].get("brand") == "Generic"]
    for want in ("Generic " + ftype,):
        t = [e for e in gen if e["base"].get("name", "").lower() == want.lower()]
        if t:
            return t, None
    t = [e for e in gen if e["base"].get("meterialType", "").upper() == ftype]
    if t:
        tid = t[0]["base"]["id"]
        return [e for e in gen if e["base"]["id"] == tid], None
    t = [e for e in gen if e["base"]["id"] == "00001"]
    return t, "нет Generic %s в базе, взят шаблон Generic PLA" % ftype


def apply_params(e, f, mid):
    """Перенос параметров филамента в запись базы (brand всегда Generic!)."""
    b, kv = e["base"], e["kvParam"]
    b.update(id=mid, brand="Generic", name=f["name"], alias="", meterialType=f["type"])
    b["rank"] = 10000
    kv["filament_vendor"] = "Generic"
    kv["filament_type"] = f["type"]
    kv["filament_notes"] = json.dumps({"id": mid, "vendor": f["brand"], "type": f["type"], "name": f["name"]})
    pairs = [("nozzle_temperature", f["nozzle"]),
             ("nozzle_temperature_initial_layer", f["nozzle0"] or f["nozzle"]),
             ("hot_plate_temp", f["hot"]), ("hot_plate_temp_initial_layer", f["hot0"] or f["hot"]),
             ("textured_plate_temp", f["tex"]), ("textured_plate_temp_initial_layer", f["tex0"] or f["tex"]),
             ("filament_flow_ratio", f["flow"]), ("pressure_advance", f["pa"]),
             ("filament_max_volumetric_speed", f["mvs"]), ("filament_density", f["density"])]
    for k, v in pairs:
        if v in (None, "", "nil"):
            continue
        try:                                       # "0.90" и "0.9" - одно и то же, не трогаем
            if float(kv.get(k)) == float(v):
                continue
        except (TypeError, ValueError):
            pass
        kv[k] = v
    try:                                           # диапазон температур должен включать рабочую
        t = int(float(f["nozzle"]))
        b["minTemp"] = min(int(b.get("minTemp", t)), t)
        b["maxTemp"] = max(int(b.get("maxTemp", t)), t)
    except (TypeError, ValueError):
        pass
    try:
        b["density"] = float(f["density"])
    except (TypeError, ValueError):
        pass


def flat(e):
    """Поля, которые переносятся из 3mf, - для показа старое -> новое."""
    b, kv = e["base"], e["kvParam"]
    d = {k: kv.get(k) for k in ("nozzle_temperature", "nozzle_temperature_initial_layer", "hot_plate_temp",
                                "hot_plate_temp_initial_layer", "textured_plate_temp",
                                "textured_plate_temp_initial_layer", "filament_flow_ratio", "pressure_advance",
                                "filament_max_volumetric_speed", "filament_density", "filament_type")}
    d.update(name=b.get("name"), minTemp=b.get("minTemp"), maxTemp=b.get("maxTemp"))
    return d


def next_id(lst):
    nums = [int(e["base"]["id"]) for e in lst if re.fullmatch(r"9\d{4}", str(e["base"]["id"]))]
    return "%05d" % (max(nums) + 1 if nums else 90001)


# ---------- material_option.brands.json ----------
def opt_add(opt, brand, ftype, name):
    bkey = next((k for k in opt if norm(k) == norm(brand)), brand)   # существующее написание бренда
    types = opt.setdefault(bkey, {})
    ftype = next((t for t in types if norm(t) == norm(ftype)), ftype)
    names = [n for n in types.get(ftype, "").split("\n") if n]
    if norm(name) in (norm(n) for n in names):
        return False
    names.append(name)
    types[ftype] = "\n".join(names)
    return True


# ---------- materials.h ----------
def parse_h(text):
    vend = re.findall(r'^static const char V(\d+)\[\] PROGMEM = "([^"]*)";', text, re.M)
    vendors = [n for _, n in sorted(((int(i), n) for i, n in vend))]
    m = re.search(r"MATS\[\] PROGMEM = \{(.*?)\n\};", text, re.S)   # только массив MATS, не комментарии
    mats = re.findall(r'\{\s*(\d+)\s*,\s*"(\d{5})"\s*,\s*"([^"]*)"\s*\}', m.group(1) if m else "")
    return vendors, mats


def update_h(text, new_vendors, all_vendors, new_lines, renames=()):
    """Добавляет производителей и строки в конец MATS; у уже существующих ID правит номер производителя и название
    прямо на месте (строки не переставляются и не удаляются: в серийнике метки хранится номер строки).
    Пробелы, запятые и переводы строк вокруг правимых значений остаются как были."""
    if new_vendors:
        last = list(re.finditer(r'^static const char V\d+\[\] PROGMEM = "[^"]*";\n', text, re.M))[-1]
        add = "".join('static const char V%d[] PROGMEM = "%s";\n' % (all_vendors.index(v), v) for v in new_vendors)
        text = text[:last.end()] + add + text[last.end():]
        arr = ", ".join("V%d" % i for i in range(len(all_vendors)))
        text = re.sub(r"(VENDORS\[\] PROGMEM = \{)[^}]*(\};)", r"\g<1>" + arr + r"\g<2>", text)
    if renames:
        m = re.search(r"(MATS\[\] PROGMEM = \{)(.*?)(\n\};)", text, re.S)
        if not m:
            die("в materials.h не найден массив MATS")
        body = m.group(2)
        for r in renames:
            pat = re.compile(r'(\{\s*)\d+(\s*,\s*"%s"\s*,\s*")[^"]*("\s*\})' % re.escape(r["id"]))
            body = pat.sub(lambda mm: "%s%d%s%s%s" % (mm.group(1), r["new_vi"], mm.group(2), r["new_name"], mm.group(3)), body)
        text = text[:m.start(2)] + body + text[m.end(2):]
    if new_lines:
        m = re.search(r"static const Mat MATS\[\] PROGMEM = \{.*?\n(\};)", text, re.S)
        if not m:
            die("в materials.h не найден массив MATS")
        ins = "  " + ",".join(new_lines) + ",\n"
        text = text[:m.start(1)] + ins + text[m.start(1):]
    return text


# ---------- дубли в файлах принтера ----------
def clean_dups(db, opt, h_ids=()):
    """Ищет и убирает дубли (меняет db/opt на месте). Возвращает список действий."""
    acts = []
    # 1) бренды, отличающиеся только регистром/пробелами: сливаем в одно написание
    groups = {}
    for k in list(opt):
        groups.setdefault(norm(k), []).append(k)
    for n, keys in groups.items():
        if len(keys) < 2:
            continue
        main = BRANDS.get(n) if BRANDS.get(n) in keys else keys[0]
        for k in keys:
            if k == main:
                continue
            for t, names in opt.pop(k).items():
                for nm in [x for x in names.split("\n") if x]:
                    opt_add(opt, main, t, nm)
            acts.append("меню: бренд '%s' слит с '%s'" % (k, main))
    # 2) типы и имена внутри бренда
    for b, types in opt.items():
        tg = {}
        for t in list(types):
            tg.setdefault(norm(t), []).append(t)
        for n, ts in tg.items():
            for t in ts[1:]:
                for nm in [x for x in types.pop(t).split("\n") if x]:
                    opt_add(opt, b, ts[0], nm)
                acts.append("меню: %s - тип '%s' слит с '%s'" % (b, t, ts[0]))
        for t, names in types.items():
            out, seen = [], set()
            for nm in [x for x in names.split("\n") if x]:
                if norm(nm) in seen:
                    acts.append("меню: %s / %s - повтор имени '%s' убран" % (b, t, nm))
                    continue
                seen.add(norm(nm)); out.append(nm)
            types[t] = "\n".join(out)
    # 3) база - ТОЛЬКО свои ID 9xxxx (системные и «копии от печати» здесь не трогаются)
    lst = db["result"]["list"]
    h_ids = set(h_ids or ())
    groups = {}
    for e in lst:
        if kind(e) == "custom":
            groups.setdefault(norm(e["base"].get("name", "")), set()).add(e["base"]["id"])
    drop_ids = set()
    for n, ids in groups.items():
        if len(ids) < 2:
            continue
        inh = sorted(i for i in ids if i in h_ids)
        main = inh[0] if inh else min(ids)          # оставить тот, что в materials.h, иначе наименьший
        for i in sorted(ids - {main}):
            drop_ids.add(i)
            acts.append("база: одно имя у своих ID %s - оставлен %s%s, ID %s убран "
                        "(метки с ID %s перестанут узнаваться!)" % (sorted(ids), main,
                        " (он в materials.h)" if inh else "", i, i))
    keep, seen = [], set()
    for e in lst:
        b = e["base"]
        if kind(e) == "custom":
            if b["id"] in drop_ids:
                continue
            k = (b["id"], tuple(e.get("nozzleDiameter", [])))
            if k in seen:                              # точный повтор той же записи (ID сохраняется)
                acts.append("база: повтор записи ID %s (%s) убран, ID остаётся" % (b["id"], b.get("name")))
                continue
            seen.add(k)
        keep.append(e)
    lst[:] = keep
    db["result"]["count"] = len(lst)
    return acts


def print_copies(db):
    """Записи, которые принтер дописал сам при печати: системный ID, но чужое имя,
    или повтор заводской записи. Возвращает (список описаний, функция удаления)."""
    found, seen = [], set()
    for idx, e in enumerate(db["result"]["list"]):
        b = e.get("base") or {}
        k = kind(e)
        key = (str(b.get("id")), norm(b.get("name", "")), tuple(e.get("nozzleDiameter", [])))
        if k == "print_copy" or (k == "factory" and key in seen):
            found.append(dict(idx=idx, id=str(b.get("id")), name=b.get("name", ""), brand=b.get("brand", "")))
        seen.add(key)
    return found


def remove_print_copies(db):
    pcs = print_copies(db)
    bad = {p["idx"] for p in pcs}
    lst = db["result"]["list"]
    lst[:] = [e for i, e in enumerate(lst) if i not in bad]
    db["result"]["count"] = len(lst)
    return pcs


def ask(q, auto=False):
    if auto:
        print(q + " [y/N] y (авто)")
        return True
    try:
        return input(q + " [y/N] ").strip().lower() in ("y", "yes", "д", "да")
    except EOFError:
        print()
        return False


# ---------- скрипты для принтера (BusyBox sh) ----------
def remote_install_script(tmp, stamp):
    return "\n".join([
        "set -e",
        "T=%s; S=%s" % (tmp, stamp),
        "D=%s; M=%s" % (R_DB, R_OPT),
        "[ -f $D ] && cp $D $D.bak-$S",
        "[ -f $M ] && cp $M $M.bak-$S",
        "cp $T/material_database.json $D",
        "cp $T/material_option.brands.json $M",
        "sync",
        "echo INSTALL_OK backup=.bak-$S",
    ])


def remote_lock_script(tmp, stamp):
    return "\n".join([
        "T=%s; S=%s; R=/etc/rc.local" % (tmp, stamp),
        "F=%s; M=%s" % (R_BOXOPT, R_OPT),
        # 1) строка в rc.local (вставляется перед exit 0)
        "if grep -q material_option.brands.json $R; then echo RC_OK; else",
        "  cp $R $R.bak-$S",
        "  printf '%%s\\n' '%s' > $T/rcline" % RC_LINE,
        "  awk 'FNR==NR{l=$0;next} /^exit 0/&&!d{print l;d=1} {print} END{if(!d)print l}' $T/rcline $R > $T/rc.new"
        " && cat $T/rc.new > $R && echo RC_ADDED",
        "fi",
        # 2) блокировка сейчас, без перезагрузки
        "n=0; while grep -q \" $F \" /proc/mounts && [ $n -lt 5 ]; do umount $F; n=$((n+1)); done",
        "cp $M $F",
        "mount --bind $M $F && mount -o remount,ro,bind $F",
        "if grep -q \" $F \" /proc/mounts && ! touch $F 2>/dev/null; then echo LOCK_OK; else echo LOCK_FAIL; fi",
        "rm -rf $T",
    ])


# ---------- основная логика (общая для командной строки и окна) ----------
def load_h(path):
    """materials.h -> (текст или None, бренды, материалы). Без файла бренды берутся из копии скетча."""
    if path:
        with open(path, encoding="utf-8-sig") as fh:          # CRLF из Windows читается как \n
            text = fh.read()
        v, m = parse_h(text)
        return text, v, m
    if DEF_H and os.path.isfile(DEF_H):
        with open(DEF_H, encoding="utf-8") as fh:
            v, m = parse_h(fh.read())
        return None, v, m
    return None, ["Generic", "Creality"], []


def plan(projects, db, opt, hinfo=(None, ["Generic", "Creality"], []), keep=False, clean=False,
         remove_print=False):
    """Считает изменения, ничего не пишет. projects - список путей .3mf.
    Возвращает dict: db/opt (новые), added/updated/skipped/notes/dups, строки materials.h, changed."""
    db, opt = copy.deepcopy(db), copy.deepcopy(opt)
    try:
        db["result"]["list"]
    except (KeyError, TypeError):
        raise CoreError("файл базы не похож на material_database.json (нет result.list)")
    if not isinstance(opt, dict):
        raise CoreError("material_option.brands.json: ожидался объект бренд -> тип -> имена")
    htext, vendors, hmats = hinfo[0], list(hinfo[1]), list(hinfo[2])

    pcs = print_copies(db)                         # «копии от печати» - отдельная категория
    removed_print = bool(remove_print and pcs)
    if removed_print:
        remove_print_copies(db)
    c_db, c_opt = copy.deepcopy(db), copy.deepcopy(opt)
    dup_acts = clean_dups(c_db, c_opt, {m[1] for m in hmats})
    cleaned = bool(clean and dup_acts)
    if cleaned:
        db, opt = c_db, c_opt
    lst = db["result"]["list"]
    h_dups = sorted({m[1] for m in hmats if [x[1] for x in hmats].count(m[1]) > 1})

    known = dict(BRANDS)                          # написание брендов: как уже есть на принтере/в скетче
    known.update({norm(v): v for v in vendors + list(opt.keys())})
    fils, pinfo = [], []
    for p in projects:
        for f in read_3mf(p, known, pinfo):
            f["src"] = os.path.basename(p)
            fils.append(f)

    by_name = {}                                   # «уже есть» - только среди своих ID 9xxxx
    for e in lst:
        if kind(e) == "custom":
            by_name.setdefault(norm(e["base"].get("name", "")), []).append(e)
    h_ids = {m[1] for m in hmats}
    vidx = lambda b: next((i for i, v in enumerate(vendors) if norm(v) == norm(b)), None)
    R = dict(added=[], updated=[], skipped=[], notes=[], new_lines=[], new_vendors=[], h_all=[], h_renames=[])
    h_cur = {}                                     # ID -> (номер производителя, название) как сейчас в materials.h
    for hv, hid, hn in hmats:
        h_cur.setdefault(hid, (int(hv), hn))
    seen, opt_changed = {}, False

    for name, noz, src, warns in pinfo:            # сопло каждого проекта - в заметки
        R["notes"].append("проект %s: сопло %s (источник: %s)" % (name, noz, src))
        R["notes"] += ["%s: %s" % (name, w) for w in warns]
    for f in fils:
        R["notes"] += [w for w in f["warns"] if w not in R["notes"]]

    for f in fils:
        key, noz = norm(f["name"]), f["noz"]
        skey = (key, noz)
        if skey in seen:                           # тот же филамент в другом слоте этого же сопла
            R["skipped"].append(dict(name=f["name"], noz=noz,
                                     why="повтор в 3mf (%s), объединён с '%s'" % (f["sid"], seen[skey])))
            continue
        seen[skey] = f["sid"]
        if f["brand"].lower() in SYSTEM_BRANDS:
            R["skipped"].append(dict(name=f["name"], noz=noz, why="системный бренд, не трогаю (%s)" % f["sid"]))
            continue
        if key in by_name:
            allents = by_name[key]
            ids = sorted({e["base"]["id"] for e in allents})
            mid = next((i for i in ids if i in h_ids), ids[0])
            ents = [e for e in allents if e["base"]["id"] == mid]
            mine = [e for e in ents if noz in noz_of(e)]          # записи именно под это сопло
            if mine:
                shared = sorted({n for e in mine for n in noz_of(e)} - {noz})
                if shared and not keep:
                    R["notes"].append("%s: запись ID %s общая для сопел %s - параметры заменены для всех"
                                      % (f["name"], mid, [noz] + shared))
                if not keep:
                    old = flat(mine[0])
                    for e in mine:                 # ID остаётся прежним - метки и materials.h не ломаются
                        apply_params(e, f, mid)
                    diff = [(k, old.get(k), v) for k, v in flat(mine[0]).items() if old.get(k) != v]
                    if diff:
                        R["updated"].append(dict(name=f["name"], id=mid, noz=noz, diff=diff))
                    else:
                        R["skipped"].append(dict(name=f["name"], id=mid, noz=noz, why="уже есть, параметры совпадают"))
                else:
                    R["skipped"].append(dict(name=f["name"], id=mid, noz=noz, why="уже есть (не трогать существующие)"))
            else:                                  # материал есть, а записи под это сопло нет: копия с тем же ID
                src_e = pick_by_nozzle(ents, noz)
                e = copy.deepcopy(src_e)
                e["nozzleDiameter"] = [noz]
                apply_params(e, f, mid)
                pos = max(i for i, x in enumerate(lst) if x["base"]["id"] == mid) + 1
                lst.insert(pos, e)
                allents.append(e)
                R["added"].append(dict(name=f["name"], id=mid, type=f["type"], nozzle=f["nozzle"], bed=f["tex"],
                                       template="/".join(noz_of(src_e)), noz=noz, variant=True))
        else:
            tpls, warn = find_template(lst, f["type"])
            if not tpls:
                raise CoreError("в базе нет Generic-шаблонов")
            if warn:
                R["notes"].append(f["name"] + ": " + warn)
            mid = next_id(lst)
            e = copy.deepcopy(pick_by_nozzle(tpls, noz))
            e["nozzleDiameter"] = [noz]
            apply_params(e, f, mid)
            lst.append(e)
            by_name[key] = [x for x in lst if x["base"]["id"] == mid]
            R["added"].append(dict(name=f["name"], id=mid, type=f["type"], nozzle=f["nozzle"], bed=f["tex"],
                                   template=tpls[0]["base"]["name"], noz=noz, variant=False))
        if opt_add(opt, f["brand"], f["type"], f["name"]):
            opt_changed = True
            R["notes"].append("в меню брендов добавлено: %s / %s / %s" % (f["brand"], f["type"], f["name"]))
        hb = h_ascii(f["brand"]) or "Brand"                 # в materials.h - только ASCII (экран станции)
        hs = h_ascii(f["short"]) or h_ascii(f["type"]) or "PLA"
        if (hb, hs) != (f["brand"], f["short"]):
            R["notes"].append("%s: для materials.h записано латиницей: %s / %s" % (f["name"], hb, hs[:H_NAME_MAX]))
        vi = vidx(hb)
        if vi is None:
            vendors.append(hb); R["new_vendors"].append(hb); vi = len(vendors) - 1
        line = '{%d,"%s","%s"}' % (vi, mid, hs[:H_NAME_MAX])
        if line not in R["h_all"]:
            R["h_all"].append(line)
        new_ids = {x["id"] for x in R["added"] if not x.get("variant")}      # ID, выданные в этом запуске
        if mid not in h_ids:
            R["new_lines"].append(line); h_ids.add(mid)
        elif mid in h_cur and not any(r["id"] == mid for r in R["h_renames"]):
            new_name = hs[:H_NAME_MAX]
            old_vi, old_name = h_cur[mid]
            if (old_vi, old_name) != (vi, new_name) and mid in new_ids:
                R["notes"].append("materials.h: ID %s занят строкой %s / %s, а на принтере он свободен и выдан для '%s' - "
                                  "строку не меняю, проверь вручную" % (mid, vendors[old_vi] if old_vi < len(vendors) else "?", old_name, f["name"]))
            elif (old_vi, old_name) != (vi, new_name):    # ID тот же, а производитель/название изменились
                R["h_renames"].append(dict(
                    id=mid, new_vi=vi, new_name=new_name, old_vi=old_vi, old_name=old_name,
                    new_vendor=vendors[vi], old_vendor=vendors[old_vi] if old_vi < len(vendors) else "?"))
        if len(hs) > H_NAME_MAX:
            R["notes"].append("%s: название для экрана обрезано до %d символов" % (f["name"], H_NAME_MAX))
    used = [v for v in R["new_vendors"]
            if any(('{%d,' % vendors.index(v)) in l for l in R["new_lines"])
            or any(r["new_vi"] == vendors.index(v) for r in R["h_renames"])]
    # номера производителей в строках MATS уже выданы, поэтому неиспользованного нового производителя можно убрать
    # только с конца списка: иначе в VENDORS[] появился бы номер без объявленной строки V<n> (скетч не соберётся)
    keep = max([vendors.index(v) for v in used] + [len(hinfo[1]) - 1]) + 1
    R["new_vendors"] = [v for v in R["new_vendors"] if vendors.index(v) < keep]
    del vendors[keep:]
    db["result"]["count"] = len(lst)
    db["result"]["version"] = VERSION

    hl = []
    if R["new_vendors"]:
        hl.append("// новые производители:")
        hl += ['static const char V%d[] PROGMEM = "%s";' % (vendors.index(v), v) for v in R["new_vendors"]]
        hl.append("static const char* const VENDORS[] PROGMEM = {%s};" % ", ".join("V%d" % i for i in range(len(vendors))))
    hl.append("// новые строки в конец MATS:" if R["new_lines"] else "// новых строк для MATS нет")
    hl += ["  " + l + "," for l in R["new_lines"]]
    if R["h_renames"]:
        hl.append("// изменить на месте (порядок строк не трогать):")
        hl += ['//  {%d,"%s","%s"}  ->  {%d,"%s","%s"}' % (r["old_vi"], r["id"], r["old_name"], r["new_vi"], r["id"], r["new_name"])
               for r in R["h_renames"]]
    hl.append("// все материалы из 3mf (для сверки):")
    hl += ["//  " + l for l in R["h_all"]]
    R.update(db=db, opt=opt, vendors=vendors, htext=htext, h_lines=hl, h_dups=h_dups,
             print_copies=pcs, removed_print=removed_print, dup_acts=dup_acts, cleaned=cleaned, nfils=len(fils), count=len(lst),
             changed=bool(R["added"] or R["updated"] or opt_changed or cleaned or removed_print))
    R["h_changed"] = bool(htext and (R["new_lines"] or R["new_vendors"] or R["h_renames"]))
    R["h_flash"] = R["h_warn"] = None
    if htext:                                      # расчёт флеша прошивки для materials.h после правок (мягко, не блокирует)
        try:
            new_h = update_h(htext, R["new_vendors"], vendors, R["new_lines"], R["h_renames"]) if R["h_changed"] else htext
            R["h_flash"] = estimate_flash_text(new_h)
            R["h_warn"] = flash_warn(R["h_flash"])
        except (CoreError, SystemExit, ValueError, IndexError):
            pass
    if R["h_warn"]:
        R["notes"].insert(0, "materials.h: " + R["h_warn"])
    return R


def _fil_rows(db, opt, hmats, want):
    """Строки вкладки «Филаменты» для записей базы, у которых kind() входит в want ('custom' -> свои 9xxxx,
    'factory' -> стандартные Generic/Creality). Строка на (ID, сопло), точные повторы слиты."""
    menu = {norm(n) for b in (opt or {}).values() if isinstance(b, dict)
            for v in b.values() if isinstance(v, str) for n in v.split("\n") if n.strip()}
    h_ids = {m[1] for m in hmats}
    rows, seen = [], set()
    for e in (db.get("result") or {}).get("list") or []:
        k = kind(e)
        if k not in want:                      # «копии от печати» и системные записи не показываем никогда
            continue
        b, kv = e.get("base") or {}, e.get("kvParam") or {}
        mid, name = str(b.get("id", "")), str(b.get("name", ""))
        brand = ""
        if k == "custom":                      # у своих в base.brand стоит Generic - настоящий бренд в filament_notes
            try:
                notes = json.loads(kv.get("filament_notes") or "{}")
                brand = str(notes.get("vendor") or "") if isinstance(notes, dict) else ""
            except (ValueError, TypeError):
                pass
        else:
            brand = str(b.get("brand") or "")
        brand = brand or (name.split()[0] if name.split() else "")
        for noz in noz_of(e) or [DEF_NOZZLE]:
            row = dict(id=mid, brand=brand, name=name, type=str(b.get("meterialType") or kv.get("filament_type") or ""),
                       noz=noz, temp=str(kv.get("nozzle_temperature", "")), tmin=str(b.get("minTemp", "")),
                       tmax=str(b.get("maxTemp", "")), bed=str(kv.get("hot_plate_temp", "")),
                       tex=str(kv.get("textured_plate_temp", "")), flow=str(kv.get("filament_flow_ratio", "")),
                       pa=str(kv.get("pressure_advance", "")), mvs=str(kv.get("filament_max_volumetric_speed", "")),
                       in_h=mid in h_ids, in_menu=norm(name) in menu, std=(k != "custom"))
            key = tuple(sorted(row.items()))
            if key in seen:                    # точный повтор записи - одна строка
                continue
            seen.add(key)
            rows.append(row)
    rows.sort(key=lambda r: (r["id"], r["noz"]))
    return rows


def own_filaments(db, opt=None, hmats=()):
    """Свои материалы (ID 9xxxx) из базы принтера. Бренд - настоящий (из filament_notes.vendor, иначе первое слово имени)."""
    return _fil_rows(db, opt, hmats, ("custom",))


def all_filaments(db, opt=None, hmats=()):
    """Свои (std=False) и стандартные Generic/Creality (std=True, без «копий от печати») - для вкладки «Филаменты»."""
    return _fil_rows(db, opt, hmats, ("custom",)) + _fil_rows(db, opt, hmats, ("factory",))


# ---------- папка копий: список и очистка ----------
STAMP_RE = re.compile(r"^(\d{8}-\d{6})(?:_(\d+))?$")


def list_backups(base):
    """Папки копий этой программы в base: имя ГГГГММДД-ЧЧММСС (или ..._N) и внутри material_database.json.
    Возвращает [(имя, путь, размер в байтах)] от старой к новой. Символические ссылки и чужие файлы пропускаются."""
    out = []
    try:
        names = os.listdir(base)
    except OSError:
        return out
    for n in names:
        m = STAMP_RE.match(n)
        p = os.path.join(base, n)
        if not m or os.path.islink(p) or not os.path.isdir(p) or not os.path.isfile(os.path.join(p, "material_database.json")):
            continue
        size = 0
        for dp, _dn, fn in os.walk(p):
            for f in fn:
                try:
                    size += os.path.getsize(os.path.join(dp, f))
                except OSError:
                    pass
        out.append(((m.group(1), int(m.group(2) or 1)), n, p, size))
    out.sort(key=lambda x: x[0])
    return [(n, p, sz) for _k, n, p, sz in out]


def delete_old_backups(base):
    """Удаляет все папки копий, кроме самой новой. Возвращает (удалено, байт, оставлено имя или None)."""
    bk = list_backups(base)
    if not bk:
        return 0, 0, None
    cnt = size = 0
    for _n, p, sz in bk[:-1]:
        shutil.rmtree(p)
        cnt, size = cnt + 1, size + sz
    return cnt, size, bk[-1][0]


def make_backup(base, stamp, orig):
    """Создаёт папку копий и кладёт туда оригиналы {имя файла: байты}. Возвращает путь папки."""
    os.makedirs(base, exist_ok=True)
    bdir = new_backup_dir(base, stamp)
    for name, data in orig.items():
        with open(os.path.join(bdir, name), "wb") as f:
            f.write(data)
    return bdir


def report_lines(R):
    out = []
    if R["print_copies"]:
        out.append("Добавлено принтером при печати (системные ID, наши 9xxxx не трогают)%s:"
                   % (" - БУДУТ УДАЛЕНЫ" if R["removed_print"] else " - оставлены, удалить: --remove-print-copies"))
        out += ["  ID %s  '%s' (brand %s)" % (p["id"], p["name"], p["brand"]) for p in R["print_copies"]]
    if R["dup_acts"]:
        out.append("Дубли в файлах принтера%s:" % (" (будут почищены)" if R["cleaned"] else ""))
        out += ["  " + s for s in R["dup_acts"]]
    if R["h_dups"]:
        out.append("  materials.h: повторяются ID %s (правь вручную)" % R["h_dups"])
    out.append("Филаментов в 3mf: %d" % R["nfils"])
    if R["added"]:
        out.append("Добавлено:")
        for x in R["added"]:
            if x.get("variant"):
                out.append("  %-22s ID %s  добавлена запись под сопло %s (копия записи %s, %s/%s °C)" % (
                    x["name"], x["id"], x["noz"], x["template"], x["nozzle"], x["bed"]))
            else:
                out.append("  %-22s ID %s  сопло %s, тип %s, %s/%s °C (шаблон %s)" % (
                    x["name"], x["id"], x["noz"], x["type"], x["nozzle"], x["bed"], x["template"]))
    if R["updated"]:
        out.append("Обновлено (ID прежний, параметры из 3mf):")
        for x in R["updated"]:
            out.append("  %-22s ID %s, сопло %s" % (x["name"], x["id"], x["noz"]))
            out += ["      %s: %s -> %s" % d for d in x["diff"]]
    if R["skipped"]:
        out.append("Пропущено:")
        out += ["  %-22s %s%s%s" % (x["name"], ("ID %s, " % x["id"]) if x.get("id") else "",
                                  ("сопло %s, " % x["noz"]) if x.get("noz") else "", x["why"]) for x in R["skipped"]]
    if R["notes"]:
        out.append("Заметки:")
        out += ["  " + s for s in R["notes"]]
    out.append("Записей в базе: %d" % R["count"])
    if R.get("h_renames"):
        out.append("materials.h: переименовано (ID тот же):")
        out += ['  ID %s: %s / "%s" -> %s / "%s"' % (r["id"], r["old_vendor"], r["old_name"], r["new_vendor"], r["new_name"])
                for r in R["h_renames"]]
    return out


def write_result(R, dst_db, dst_opt):
    dump_json(R["db"], dst_db)
    dump_json(R["opt"], dst_opt)
    load_json(dst_db), load_json(dst_opt)          # проверка, что JSON читается


# ---------- SSH/SCP ----------
WINDOWS = os.name == "nt"
# мультиплексирование: пароль спрашивается один раз (в Windows не поддерживается)
MUX_PATH = "/tmp/cfs-ssh-%r@%h-%p"
MUX = [] if WINDOWS else ["-o", "ControlMaster=auto", "-o", "ControlPath=" + MUX_PATH, "-o", "ControlPersist=120"]


def default_cmds(extra=(), persist=None):
    """persist - сколько секунд держать общее соединение после последней команды (окно держит дольше)."""
    mux = MUX if persist is None or not MUX else MUX[:-1] + ["ControlPersist=%d" % persist]
    ssh = ["ssh"] + mux + list(extra)
    scp = ["scp", "-O"] + mux + list(extra)
    return ssh, scp


def mux_exit(host, timeout=5):
    """Закрыть общее соединение ssh (ControlMaster) к host, если оно есть. В Windows мультиплексирования нет."""
    if WINDOWS:
        return False
    try:
        r = subprocess.run(["ssh", "-o", "ControlPath=" + MUX_PATH, "-O", "exit", host], stdin=subprocess.DEVNULL,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=timeout)
        return r.returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def cmd_from(opt_val, env, default):
    v = opt_val or os.environ.get(env)
    return shlex.split(v, posix=not WINDOWS) if v else default


class Remote:
    """ssh/scp к принтеру. log - функция вывода строки. env - окружение (для SSH_ASKPASS)."""

    def __init__(self, host, ssh, scp, log=print, env=None, stdin_tty=True):
        self.host, self.ssh, self.scp, self.log, self.env = host, list(ssh), list(scp), log, env
        self.stdin_tty = stdin_tty                 # False в окне: ssh не должен ждать ввода с консоли

    def run(self, cmd, what, script=None, cwd=None, check=True):
        shown = " ".join(c if " " not in c else '"%s"' % c for c in cmd)
        self.log("$ " + shown + (" <скрипт: %s>" % what if script else ""))
        kw = dict(stdout=subprocess.PIPE, stderr=subprocess.STDOUT, cwd=cwd, env=self.env)
        if WINDOWS:
            kw["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        if script is not None:
            kw["stdin"] = subprocess.PIPE
        elif not self.stdin_tty:
            kw["stdin"] = subprocess.DEVNULL
        try:
            p = subprocess.Popen(cmd, **kw)
        except FileNotFoundError:
            raise CoreError("не найдена программа %s (нужен OpenSSH: ssh и scp)" % cmd[0])
        if script is not None:                     # скрипт идёт в sh -s через stdin, только \n
            p.stdin.write(script.replace("\r\n", "\n").encode("utf-8"))
            p.stdin.close()
        out = []
        for raw in p.stdout:
            line = raw.decode("utf-8", "replace").rstrip("\r\n")
            out.append(line)
            self.log(line)
        p.wait()
        text = "\n".join(out)
        if check and p.returncode != 0:
            raise CoreError("%s: ошибка (код %d)%s" % (what, p.returncode, hint(text)))
        return p.returncode, text

    def run_scp(self, args, what, cwd=None):
        rc, text = self.run(self.scp + args, what, cwd=cwd, check=False)
        if rc != 0 and "-O" in self.scp and re.search(r"(unknown|illegal|invalid) option", text, re.I):
            self.log("scp не знает -O (старый OpenSSH) - повторяю без него")
            self.scp = [c for c in self.scp if c != "-O"]
            rc, text = self.run(self.scp + args, what, cwd=cwd, check=False)
        if rc != 0:
            raise CoreError("%s: ошибка (код %d)%s" % (what, rc, hint(text)))

    def sh(self, script, what):
        return self.run(self.ssh + [self.host, "sh -s"], what, script=script)[1]

    def download(self, bdir):
        """Скачать оба файла в bdir (scp запускается из этой папки - без проблем с C:\\ и кириллицей)."""
        self.run_scp(["%s:%s" % (self.host, R_DB), "material_database.json"], "скачивание базы", cwd=bdir)
        self.run_scp(["%s:%s" % (self.host, R_OPT), "material_option.brands.json"], "скачивание меню брендов", cwd=bdir)
        return os.path.join(bdir, "material_database.json"), os.path.join(bdir, "material_option.brands.json")

    def install(self, ndir, stamp):
        tmp = "/tmp/cfs_upload_%s" % stamp
        self.sh("mkdir -p %s\n" % tmp, "временная папка")
        self.run_scp(["material_database.json", "material_option.brands.json", "%s:%s/" % (self.host, tmp)],
                     "заливка", cwd=ndir)
        out = self.sh(remote_install_script(tmp, stamp), "установка")
        if "INSTALL_OK" not in out:
            raise CoreError("установка не подтвердилась, проверь принтер вручную")

    def lock(self, stamp):
        tmp = "/tmp/cfs_upload_%s" % stamp
        out = self.sh("mkdir -p %s\n%s\n" % (tmp, remote_lock_script(tmp, stamp)), "блокировка")
        return "LOCK_OK" in out

    def reboot(self):
        self.run(self.ssh + [self.host, "reboot"], "перезагрузка", check=False)


def hint(text):
    t = text.lower()
    if "permission denied" in t:
        return "\nНет доступа: нужен SSH-ключ или пароль."
    if "host key verification failed" in t:
        return "\nКлюч принтера не подтверждён: один раз зайди в терминале: ssh root@IP"
    if "connection timed out" in t or "no route" in t or "could not resolve" in t or "connection refused" in t:
        return "\nПринтер не отвечает: проверь IP и что он включён."
    return ""


def new_backup_dir(base, stamp):
    bdir, n = os.path.join(base, stamp), 1
    while os.path.exists(bdir):                    # не затирать прошлую копию
        n += 1
        bdir = os.path.join(base, "%s_%d" % (stamp, n))
    os.makedirs(bdir)
    return bdir


def save_h_lines(R, path):
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(R["h_lines"]) + "\n")


def write_h(R, path):
    """Обновить materials.h на месте, сохранив стиль переводов строк (CRLF/LF)."""
    with open(path, "rb") as fh:
        raw = fh.read()
    crlf, bom = b"\r\n" in raw, raw.startswith(b"\xef\xbb\xbf")
    text = update_h(R["htext"], R["new_vendors"], R["vendors"], R["new_lines"], R.get("h_renames", ()))
    with open(path, "w", encoding="utf-8-sig" if bom else "utf-8", newline="\r\n" if crlf else "\n") as fh:
        fh.write(text)


def h_summary(R):
    """Короткое описание изменений materials.h: (добавлено строк, добавлено производителей, переименовано)."""
    return len(R["new_lines"]), len(R["new_vendors"]), len(R.get("h_renames", ()))


def h_is_current(R, path):
    """True, если materials.h на диске всё ещё тот же, что читался при проверке (иначе его нельзя перезаписывать вслепую)."""
    try:
        with open(path, encoding="utf-8-sig") as fh:
            return fh.read() == R["htext"]
    except OSError:
        return False


def h_confirm_text(R):
    n, v, k = h_summary(R)
    return "добавить %d %s, %d %s; обновить на месте: %d" % (n, "строк", v, "производителей", k)


def update_h_file(R, path, stamp, bdir=None, sync_other=True):
    """Копия .bak-ДАТА (рядом с файлом) и запись materials.h. Возвращает путь копии или None, если менять нечего.
    sync_other=True (по умолчанию, консольный режим): соседние скетчи проекта обновляются так же, если были точно такими
    же (sync_siblings, итог в LAST_SYNC). sync_other=False (окно) - пишется только path."""
    global LAST_SYNC
    LAST_SYNC = []
    if not (R["htext"] and R["h_changed"]):
        return None
    with open(path, "rb") as fh:
        old_raw = fh.read()
    bak = backup(path, stamp)
    if bdir:                                        # ещё и копия в папке резервных копий
        shutil.copy2(path, os.path.join(bdir, "materials.h.orig"))
    write_h(R, path)
    if sync_other:
        sync_siblings(path, old_raw, stamp)
    return bak


# ---------- цвета скетча: COLORS[] и COLOR_NAMES[] в materials.h ----------
COLOR_MAX = 254              # индексы цветов в скетче - uint8_t, 0xFF занят под «Custom»
COLOR_NAME_MAX = 12
_RE_COLORS = re.compile(r"(\bCOLORS\s*\[\s*\]\s*(?:PROGMEM\s*)?=\s*\{)(.*?)(\}\s*;)", re.S)
_RE_CNAMES = re.compile(r'(\bCOLOR_NAMES\s*\[\s*\]\s*(?:PROGMEM\s*)?=)((?:\s*"(?:[^"\\\n]|\\.)*")+)(\s*;)', re.S)


def _strip_c_comments(s):
    return re.sub(r"/\*.*?\*/", " ", re.sub(r"//[^\n]*", " ", s), flags=re.S)


def parse_colors(text):
    """materials.h -> (цвета [0xRRGGBB], имена [str] той же длины или None, если COLOR_NAMES в файле нет).
    Нет COLORS[] - CoreError."""
    m = _RE_COLORS.search(text or "")
    if not m:
        raise CoreError("в materials.h не найден массив COLORS[]")
    cols = []
    for tok in _strip_c_comments(m.group(2)).split(","):
        tok = tok.strip()
        if not tok:
            continue
        try:
            v = int(tok.rstrip("uUlL"), 0)
        except ValueError:
            raise CoreError("COLORS[]: непонятное значение %r" % tok)
        cols.append(v & 0xFFFFFF)
    n = _RE_CNAMES.search(text, m.end()) or _RE_CNAMES.search(text)
    if not n:
        return cols, None
    raw = "".join(re.findall(r'"((?:[^"\\\n]|\\.)*)"', n.group(2)))
    raw = re.sub(r"\\(.)", r"\1", raw)
    names = raw.split("|") if raw else []
    names = (names + [""] * len(cols))[:len(cols)]       # имён меньше, чем цветов - остальные пустые (на экране «Custom»)
    return cols, names


def color_name_error(name):
    """None, если имя цвета годится для скетча (латиница/цифры/знаки, без | " \\, не длиннее 12), иначе текст ошибки."""
    if len(name) > COLOR_NAME_MAX:
        return "имя цвета длиннее %d символов" % COLOR_NAME_MAX
    for ch in name:
        if not (" " <= ch <= "~") or ch in '|"\\':
            return "в имени цвета допустимы только латиница, цифры, пробел и знаки (кроме | \" \\)"
    return None


def hex6(v):
    return "#%06X" % (v & 0xFFFFFF)


def rgb565(v):
    """0xRRGGBB -> цвет, каким его покажет ST7789 (RGB565), снова в 0xRRGGBB."""
    r, g, b = (v >> 16) & 255, (v >> 8) & 255, v & 255
    r5, g6, b5 = r >> 3, g >> 2, b >> 3
    return ((r5 << 3 | r5 >> 2) << 16) | ((g6 << 2 | g6 >> 4) << 8) | (b5 << 3 | b5 >> 2)


def nearest_color(v, cols):
    """(индекс, расстояние) ближайшего цвета из cols по RGB (евклидово), или (None, None) для пустого списка."""
    best = (None, None)
    r, g, b = (v >> 16) & 255, (v >> 8) & 255, v & 255
    for i, c in enumerate(cols):
        d = ((((c >> 16) & 255) - r) ** 2 + (((c >> 8) & 255) - g) ** 2 + ((c & 255) - b) ** 2) ** 0.5
        if best[0] is None or d < best[1]:
            best = (i, d)
    return best


def colors_flash(cols, names):
    """Примерный расход флеша: 4 байта на цвет + строка имён с разделителями и нулём."""
    return 4 * len(cols) + ((len("|".join(names)) + 1) if names is not None else 0)


# ---------- оценка флеша прошивки по materials.h ----------
# Данные materials.h в PROGMEM: производитель = строка + \0 + 2-байтный указатель в VENDORS[];
# материал = struct Mat { uint8_t v; char id[6]; char name[14]; } = 21 Б; цвет = 4 Б + строка имён "a|b|...\0".
# BASE_CODE_FLASH - всё остальное (код, шрифты): единый скетч cfs_st7789_station (Nano/Uno) при materials.h от 13.12.2026
# (8 производителей, 40 материалов, 25 цветов = 1 196 Б) весит ровно 27 516 Б.
MAT_BYTES = 21
BASE_CODE_FLASH = 27516 - 1196     # = 26 320 Б (единая прошивка cfs_st7789_station 27 516 Б от 13.12.2026: компактный интерфейс, 8 произв. / 40 мат. / 25 цветов = 1 196 Б)


def estimate_data_bytes(vendors, mats, colors, color_names):
    """Байты, которые materials.h занимает во флеше (color_names=None - массива COLOR_NAMES в файле нет)."""
    vb = sum(len(v.encode("utf-8")) + 1 + 2 for v in vendors)
    mb = len(mats) * MAT_BYTES
    cb = len(colors) * 4 + ((len("|".join(color_names).encode("utf-8")) + 1) if color_names is not None else 0)
    return vb + mb + cb


def estimate_flash_bytes(vendors, mats, colors, color_names):
    """Расчётный размер прошивки cfs_st7789_station (Б) при таком содержимом materials.h."""
    return BASE_CODE_FLASH + estimate_data_bytes(vendors, mats, colors, color_names)


def estimate_flash_text(text):
    """Расчёт флеша по тексту materials.h (без COLORS[] - цвета считаются нулём)."""
    v, m = parse_h(text)
    try:
        cols, names = parse_colors(text)
    except CoreError:
        cols, names = [], None
    return estimate_flash_bytes(v, m, cols, names)


def flash_zone(est, profile=FIXED_PROFILE):
    """Зона расчёта: 'ok' - с запасом, 'near' (оранжевое) - до лимита меньше FLASH_NEAR_MARGIN Б, 'over' (красное) - больше лимита."""
    lim = flash_limit(profile)
    if est > lim:
        return "over"
    return "near" if est > lim - FLASH_NEAR_MARGIN else "ok"


def flash_limit(profile=FIXED_PROFILE):
    return FIRMWARE_PROFILES.get(profile, FIRMWARE_PROFILES[FIXED_PROFILE])["limit"]


def fmt_bytes(n):
    return "{:,}".format(int(n)).replace(",", " ")


def flash_line(est, profile=FIXED_PROFILE):
    """«Flash (Nano): ~30 358 / 30 720 Б (запас ~362 Б)»."""
    pr = FIRMWARE_PROFILES.get(profile, FIRMWARE_PROFILES[FIXED_PROFILE])
    left = pr["limit"] - est
    tail = ("запас ~%s Б" % fmt_bytes(left)) if left >= 0 else ("перебор ~%s Б" % fmt_bytes(-left))
    return "Flash (%s): ~%s / %s Б (%s)" % (pr["label"], fmt_bytes(est), fmt_bytes(pr["limit"]), tail)


def flash_warn(est, profile=FIXED_PROFILE):
    """Мягкое предупреждение (ничего не блокирует) или None."""
    z = flash_zone(est, profile)
    if z == "over":
        return "⚠ Превышает лимит обычной Nano %s Б (~%s Б) — сократите список." % (fmt_bytes(NANO_FLASH_LIMIT), fmt_bytes(est))
    if z == "near":
        return ("⚠ Расчёт ~%s Б близко к лимиту обычной Nano %s Б (запас ~%s Б) — лучше не добавлять лишнее."
                % (fmt_bytes(est), fmt_bytes(NANO_FLASH_LIMIT), fmt_bytes(NANO_FLASH_LIMIT - est)))
    return None


def update_colors(text, cols, names, per_line=8):
    """Текст materials.h с новыми COLORS[] (и COLOR_NAMES[], если он есть в файле). Остальное не трогается.
    names=None или файл без COLOR_NAMES - имена не пишутся. Переводы строк - \n (как при чтении)."""
    if not cols:
        raise CoreError("нужен хотя бы один цвет")
    if len(cols) > COLOR_MAX:
        raise CoreError("цветов больше %d - скетч их не поддерживает" % COLOR_MAX)
    m = _RE_COLORS.search(text)
    if not m:
        raise CoreError("в materials.h не найден массив COLORS[]")
    ls = text.rfind("\n", 0, m.start()) + 1
    ind0 = re.match(r"[ \t]*", text[ls:]).group(0)
    im = re.search(r"\n([ \t]+)\S", m.group(2))
    ind = im.group(1) if im else ind0 + "  "
    rows = [", ".join("0x%06X" % (c & 0xFFFFFF) for c in cols[i:i + per_line]) + "," for i in range(0, len(cols), per_line)]
    body = "\n" + "\n".join(ind + r for r in rows) + "\n" + ind0
    out = text[:m.start(2)] + body + text[m.end(2):]
    n = _RE_CNAMES.search(out, m.start() + len(m.group(1)) + len(body))
    if n and names is not None:
        names = (list(names) + [""] * len(cols))[:len(cols)]
        for nm in names:
            e = color_name_error(nm)
            if e:
                raise CoreError("%s: %r" % (e, nm))
        im = re.search(r"\n([ \t]+)\"", n.group(2))
        nind = im.group(1) if im else "  "
        parts = []
        for i in range(0, len(names), per_line):
            chunk = "|".join(names[i:i + per_line])
            parts.append(chunk + ("|" if i + per_line < len(names) else ""))
        lit = "".join("\n%s\"%s\"" % (nind, p) for p in parts)
        out = out[:n.start(2)] + lit + out[n.end(2):]
    return out


def save_colors(path, cols, names, stamp, sync_other=True):
    """Записать цвета в materials.h: копия .bak-ДАТА рядом, CRLF/LF и BOM как были. Возвращает путь копии.
    sync_other=False - только этот файл, соседние скетчи не трогаются (окно)."""
    with open(path, "rb") as fh:
        raw = fh.read()
    crlf, bom = b"\r\n" in raw, raw.startswith(b"\xef\xbb\xbf")
    text = raw.decode("utf-8-sig").replace("\r\n", "\n")
    new = update_colors(text, cols, names)
    parse_colors(new)                                # проверка: результат снова читается
    global LAST_SYNC
    LAST_SYNC = []
    bak = backup(path, stamp)
    with open(path, "w", encoding="utf-8-sig" if bom else "utf-8", newline="\r\n" if crlf else "\n") as fh:
        fh.write(new)
    if sync_other:
        sync_siblings(path, raw, stamp)              # то же самое в соседних скетчах проекта, если они были такими же
    return bak


# ---------- один materials.h в нескольких скетчах проекта ----------
LAST_SYNC = []        # итог последней записи: [(путь соседнего materials.h, "synced" | "same" | "diverged" | "error", копия или текст ошибки)]


def _realpath(p):
    return os.path.normcase(os.path.realpath(p))


def sync_status(path):
    """(в проекте ли файл, [(соседний materials.h, совпадает ли с этим файлом по байтам)]). Файл не из проекта -> (False, [])."""
    hs = find_sketch_hs()
    if not path or _realpath(path) not in {_realpath(h) for h in hs}:
        return False, []
    try:
        with open(path, "rb") as fh:
            mine = fh.read()
    except OSError:
        return True, []
    out = []
    for h in hs:
        if _realpath(h) == _realpath(path):
            continue
        try:
            with open(h, "rb") as fh:
                out.append((h, fh.read() == mine))
        except OSError:
            out.append((h, False))
    return True, out


def sync_siblings(path, old_raw, stamp):
    """После записи materials.h по пути path: то же самое в соседних скетчах проекта (find_sketch_hs), но только если
    сосед до правки был байт-в-байт таким же, как этот файл (old_raw). Перед записью - копия .bak-ДАТА соседа.
    Отличающийся сосед не трогается (\"diverged\"). Файл вне проекта (свой путь) не синхронизируется вообще.
    Итог - список (путь, статус, копия/ошибка), он же в LAST_SYNC."""
    global LAST_SYNC
    LAST_SYNC = res = []
    try:
        with open(path, "rb") as fh:
            new_raw = fh.read()
    except OSError:
        return res
    hs = find_sketch_hs()
    if _realpath(path) not in {_realpath(h) for h in hs}:
        return res
    for h in hs:
        if _realpath(h) == _realpath(path):
            continue
        try:
            with open(h, "rb") as fh:
                raw = fh.read()
            if raw == new_raw:
                res.append((h, "same", None))
            elif old_raw is not None and raw == old_raw:
                bak = backup(h, stamp)
                with open(h, "wb") as fh:
                    fh.write(new_raw)
                res.append((h, "synced", bak))
            else:
                res.append((h, "diverged", None))
        except OSError as e:
            res.append((h, "error", str(e)))
    return res


# ---------- HIST_CAP: только чтение ----------
# Экран HISTORY хранит фиксированно 20 операций (#define HIST_CAP 20 в materials.h). Программа это число НЕ меняет:
# правки цветов и материалов затрагивают только COLORS[]/COLOR_NAMES[]/VENDORS/MATS, строка HIST_CAP остаётся как есть.
HIST_CAP_FIXED = 20
_RE_HCAP = re.compile(r"^([ \t]*#[ \t]*define[ \t]+HIST_CAP[ \t]+)(\d+)([ \t]*(?://[^\r\n]*)?)(?=\r?$)", re.M)


def parse_hist_cap(text):
    """HIST_CAP из materials.h (целое) или None, если строки \"#define HIST_CAP N\" нет."""
    m = _RE_HCAP.search(text)
    return int(m.group(2)) if m else None


def h_info(path):
    """Короткая сводка файла materials.h: dict(vendors, mats, colors, names, mtime) или None, если файла нет/не читается."""
    try:
        with open(path, encoding="utf-8-sig") as fh:
            text = fh.read()
        v, m = parse_h(text)
        try:
            cols, names = parse_colors(text)
        except CoreError:
            cols, names = [], None
        return dict(vendors=len(v), mats=len(m), colors=len(cols), names=names is not None,
                    mtime=os.path.getmtime(path), hist_cap=parse_hist_cap(text), flash=estimate_flash_text(text))
    except (OSError, UnicodeDecodeError, CoreError, ValueError):
        return None


def stamp_now():
    return datetime.datetime.now().strftime("%Y%m%d-%H%M%S")


def backup(path, stamp):
    b = "%s.bak-%s" % (path, stamp)
    shutil.copy2(path, b)
    return b


# ---------- командная строка ----------
def main():
    ap = argparse.ArgumentParser(
        description="Филаменты из .3mf Creality Print -> material_database.json, "
                    "material_option.brands.json и materials.h для SparkX i7 (CFS).",
        epilog="Примеры:\n  python3 3mf_to_printer.py мои.3mf --printer\n"
               "  python3 3mf_to_printer.py мои.3mf material_database.json material_option.brands.json materials.h\n"
               "Окно: python3 3mf_to_printer_gui.py",
        formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("project", help="проект Creality Print .3mf")
    ap.add_argument("db", nargs="?", help="material_database.json (режим 2) или materials.h (с --printer)")
    ap.add_argument("opt", nargs="?", help="material_option.brands.json (режим 2)")
    ap.add_argument("h", nargs="?", help="materials.h из скетча (необязательно)")
    ap.add_argument("--also", action="append", default=[], metavar="3MF", help="ещё один .3mf (можно несколько раз)")
    ap.add_argument("--printer", nargs="?", const=DEF_IP, metavar="IP", help="работать с принтером по SSH (IP по умолч. %s)" % DEF_IP)
    ap.add_argument("--user", default="root", help="пользователь SSH (root)")
    ap.add_argument("--materials-h", dest="h2", help="materials.h из скетча")
    ap.add_argument("--backup-dir", help="куда скачать файлы с принтера (по умолч. ./cfs_backup/ДАТА)")
    ap.add_argument("--out", help="режим 2: записать результат в эту папку")
    ap.add_argument("--dry-run", action="store_true", help="только показать изменения")
    ap.add_argument("--keep", action="store_true", help="уже существующие материалы не трогать (по умолчанию их параметры заменяются из 3mf)")
    ap.add_argument("--update", action="store_true", help=argparse.SUPPRESS)   # старый ключ, теперь это поведение по умолчанию
    ap.add_argument("-y", "--yes", action="store_true", help="не спрашивать подтверждение заливки")
    ap.add_argument("--clean", action="store_true", help="чистить дубли без вопроса")
    ap.add_argument("--remove-print-copies", action="store_true",
                    help="удалить записи, которые принтер дописал при печати (системный ID + чужое имя); заводские и 9xxxx не трогаются")
    ap.add_argument("--no-lock", action="store_true", help="не трогать блокировку material_option.json")
    ap.add_argument("--no-h", action="store_true", help="materials.h только читать, файл не менять (по умолчанию, если путь указан, он обновляется вместе с принтером)")
    ap.add_argument("--reboot", action="store_true", help="перезагрузить принтер без вопроса")
    ap.add_argument("--ssh-cmd", help="команда ssh (или CFS_SSH)")
    ap.add_argument("--scp-cmd", help="команда scp (или CFS_SCP)")
    a = ap.parse_args()
    try:
        cli(a)
    except CoreError as e:
        sys.exit("ОШИБКА: %s" % e)
    except KeyboardInterrupt:
        sys.exit("\nПрервано.")


def cli(a):
    stamp = stamp_now()
    printer, hpath = a.printer, a.h or a.h2
    if printer and printer.endswith(".h"):          # "--printer materials.h" - это не IP
        hpath, printer = hpath or printer, DEF_IP
    projects = [a.project] + a.also
    if printer:
        if a.opt or a.out:
            raise CoreError("с --printer файлы базы не указываются (они скачиваются), --out тоже не нужен")
        if a.db:
            hpath = hpath or a.db
        ssh, scp = default_cmds()
        rem = Remote("%s@%s" % (a.user, printer), cmd_from(a.ssh_cmd, "CFS_SSH", ssh), cmd_from(a.scp_cmd, "CFS_SCP", scp))
        if a.backup_dir:
            bdir = a.backup_dir
            os.makedirs(bdir, exist_ok=True)
        else:
            bdir = new_backup_dir("cfs_backup", stamp)
        print("Скачиваю с принтера %s в %s/ (оригиналы, не меняются)" % (printer, bdir))
        db_path, opt_path = rem.download(bdir)
    else:
        db_path, opt_path = a.db or DEF_DB, a.opt or DEF_OPT
        if (not a.db or not a.opt) and not (a.out or a.dry_run):
            raise CoreError("не указаны файлы принтера. Варианты:\n  --printer            работать с принтером напрямую\n"
                            "  db.json opt.json     обновить свои файлы на месте\n"
                            "  --out ПАПКА / --dry-run   взять резервные копии из папки printer_db рядом с программой")
    if not hpath and SKETCH_H:
        hpath = SKETCH_H
        print("materials.h не указан - беру скетч из проекта: " + hpath + ("  (только чтение, --no-h)" if a.no_h else ""))
    for p in projects + [db_path, opt_path] + ([hpath] if hpath else []):
        if not os.path.isfile(p):
            raise CoreError("нет файла " + p)
    db, opt, hinfo = load_json(db_path), load_json(opt_path), load_h(hpath)

    rp = a.remove_print_copies
    R = plan(projects, db, opt, hinfo, keep=a.keep, clean=False, remove_print=rp)
    if R.get("h_flash") and not a.no_h:
        print("\nmaterials.h: " + flash_line(R["h_flash"]) + ("\n" + R["h_warn"] if R.get("h_warn") else ""))
    if R["dup_acts"]:
        print("\nДубли в файлах принтера:")
        for s in R["dup_acts"]:
            print("  " + s)
        if a.dry_run or ask("Почистить эти дубли?", a.clean):
            R = plan(projects, db, opt, hinfo, keep=a.keep, clean=True, remove_print=rp)
    print("\nПроекты: %s" % ", ".join(projects))
    print("\n".join(report_lines(R)))
    note = "" if hpath else "  (materials.h не указан: номера брендов по %s)" % (
        DEF_H if DEF_H and os.path.isfile(DEF_H) else "Generic=0, Creality=1")
    print("\nmaterials.h:" + note)
    print("\n".join("  " + s for s in R["h_lines"]))

    if a.dry_run:
        print("\n--dry-run: ничего не записано." + (" Скачанные файлы в %s/" % bdir if printer else ""))
        return

    hw = bool(R["h_changed"] and not a.no_h)            # materials.h будет обновлён вместе с принтером
    if printer:
        save_h_lines(R, os.path.join(bdir, "materials_h_lines.txt"))
        print("\nстроки для скетча: %s" % os.path.join(bdir, "materials_h_lines.txt"))
        hnote = (" и materials.h (%s)" % h_confirm_text(R)) if hw else ""
        if R["changed"]:
            ndir = os.path.join(bdir, "new")
            os.makedirs(ndir, exist_ok=True)
            write_result(R, os.path.join(ndir, "material_database.json"), os.path.join(ndir, "material_option.brands.json"))
            print("новые файлы: %s/" % ndir)
            if not ask("\nЗалить на принтер %s (там будет копия .bak-%s)%s?" % (printer, stamp, hnote), a.yes):
                print("Отменено. На принтере и в materials.h ничего не менялось.")
                return
            rem.install(ndir, stamp)                    # при ошибке тут исключение, materials.h не трогаем
        else:
            print("\nИзменений нет, на принтер ничего не заливаю.")
            if hw and not ask("Обновить materials.h (%s)?" % h_confirm_text(R), a.yes):
                hw = False
        if hw:
            print("materials.h: копия", update_h_file(R, hpath, stamp, bdir), "; записано:", hpath, "(%s)" % h_confirm_text(R))
            for sp, st, info in LAST_SYNC:
                print("  соседний скетч %s: %s" % (sp, {"synced": "обновлён (копия %s)" % info, "same": "уже такой же",
                      "diverged": "ОТЛИЧАЕТСЯ от основного materials.h - не перезаписан, сверь вручную", "error": "ошибка: %s" % info}[st]))
        elif hpath and not a.no_h and R["htext"]:
            print("materials.h не изменился:", hpath)
        if not a.no_lock:
            if rem.lock(stamp):
                print("Блокировка material_option.json работает (облако не перезапишет бренды).")
            else:
                print("ВНИМАНИЕ: блокировка не подтвердилась (нет LOCK_OK). Бренды может затереть облако.")
        if R["changed"]:
            print("\nГотово. Бренды в меню обычно видны сразу; если нет - перезагрузи принтер.")
            print("Не перезагружай во время печати!")
            if a.reboot or ask("Перезагрузить принтер сейчас?"):
                rem.reboot()
            print("Откат: файлы *.bak-%s на принтере и оригиналы в %s/" % (stamp, bdir))
        return

    # режим 2: локальные файлы
    if a.out:
        os.makedirs(a.out, exist_ok=True)
        dst_db, dst_opt = os.path.join(a.out, "material_database.json"), os.path.join(a.out, "material_option.brands.json")
        dst_h = os.path.join(a.out, "materials.h") if R["htext"] else None
        lines_path = os.path.join(a.out, "materials_h_lines.txt")
        if dst_h:
            shutil.copy2(hpath, dst_h)
    else:
        if not R["changed"] and not hw:
            print("\nИзменений нет, файлы не тронуты.")
            return
        dst_db, dst_opt, dst_h = db_path, opt_path, hpath
        lines_path = os.path.join(os.path.dirname(os.path.abspath(db_path)), "materials_h_lines.txt")
        for p in [db_path, opt_path] + ([hpath] if hw else []):
            print("копия:", backup(p, stamp))
    write_result(R, dst_db, dst_opt)
    print("записано:", dst_db)
    print("записано:", dst_opt)
    if dst_h and (hw or (a.out and R["h_changed"] and not a.no_h)):
        with open(dst_h, "rb") as fh:
            old_raw = fh.read()
        write_h(R, dst_h)
        print("записано:", dst_h)
        if not a.out:                                   # правка на месте: то же самое в соседнем скетче проекта
            for sp, st, info in sync_siblings(dst_h, old_raw, stamp):
                print("  соседний скетч %s: %s" % (sp, {"synced": "обновлён (копия %s)" % info, "same": "уже такой же",
                      "diverged": "ОТЛИЧАЕТСЯ от основного materials.h - не перезаписан, сверь вручную", "error": "ошибка: %s" % info}[st]))
    save_h_lines(R, lines_path)
    print("записано:", lines_path)


if __name__ == "__main__":
    main()
