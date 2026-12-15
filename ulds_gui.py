#!/usr/bin/env python3
"""ulds_gui.py — GUI для ULDS (tkinter, 4 языка)."""
import os, sys, io, zipfile, json
import tkinter as tk
from tkinter import ttk, filedialog, messagebox, scrolledtext
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path: sys.path.insert(0, HERE)
import ulds
try: import ulds_glass; HAS_GLASS = True
except ImportError: HAS_GLASS = False

LANGS = [("ru","Русский"),("en","English"),("es","Español"),("uk","Українська")]
DEFAULTS = {"profile":"Laser 600 (лазерник)","page":"A4","wh":"210 x 297",
            "media":"paper","dpi":"600","color":"mono","bits":"4","cell_px":"4",
            "ecc":"rs","nsym":"16","comp":"zlib","outer":"crc",
            "arch":"ARCHIVE","glass_profile":"accessible-40um"}
FIELDS = [
    ("profile","combo",list(ulds.PROFILES.keys())),
    ("page","combo",list(ulds.PAPER_SIZES.keys())+["Custom"]),
    ("wh","entry",None),
    ("media","combo",ulds.MEDIA_CHOICES),
    ("dpi","entry",None),
    ("color","combo",["mono","rgb"]),
    ("bits","combo",["1","2","4","8"]),
    ("cell_px","entry",None),
    ("ecc","combo",["none","repetition","rs"]),
    ("nsym","entry",None),
    ("comp","combo",["none","zlib"]),
    ("outer","combo",["none","crc","repeat"]),
    ("arch","entry",None),
    ("glass_profile","combo",["silica","accessible-40um","accessible-10um","accessible-4um"]),
]

I18N = {
"ru": {
 "sec_settings":"Настройки","lang_label":"Язык:",
 "pack_label":"Упаковывать файл/папку (сохранять имя и структуру)",
 "btn_encode_files":"Кодировать файл(ы)","btn_encode_dir":"Кодировать папку",
 "btn_encode_text":"Кодировать текст","btn_decode":"Декодировать",
 "btn_verify":"Verify","btn_selftest":"Selftest","btn_exit":"Выход",
 "btn_glass_label":"Стекло 3D:","btn_glass_enc":"→ G-code","btn_glass_dec":"← из G-code/.npy",
 "dialog_text_title":"Кодировать текст","dialog_encode":"Кодировать","dialog_cancel":"Отмена",
 "dialog_zip_title":"ZIP-контейнер","dialog_zip_ask":"Распаковать '{name}' в папку?",
 "err_title":"Ошибка","log_no_glass":"ulds_glass.py не найден",
 "log_selftest_ok":"Selftest OK: 4096 B, {n} стр.","log_selftest_fail":"Selftest FAIL: {e}",
 "log_encoding":"Кодирую {size} B ({count} файл.)...","log_decoding":"Декодирую...",
 "log_decoded":"Декодировано: {kind}, имя={name}, {size} B","log_zip_extract":"OK: распаковано → {out}",
 "log_verify":"Verify: {s}","log_glass_enc":"Кодирую в стекло {size} B, профиль {name}...",
 "log_glass_ok":"OK: {layers} → {dst} (ёмкость {cap:.4f} ГБ)",
 "log_glass_dec":"Декодирую {file}, профиль {name}...","log_no_file":"Файл не выбран",
 "log_multi_no_pack":"Для нескольких файлов включите упаковку",
 "log_bad_wh":"Не могу разобрать W×H (пример: '210 x 297')",
 "f_profile_l":"Профиль","f_profile_h":"Пресет параметров оборудования. Автозаполняет DPI/color/bits/cell_px/media/glass_profile. Выберите ближайший — потом правьте вручную.",
 "f_page_l":"Формат","f_page_h":"Размер листа/заготовки: A3, A4, A5, Letter, Legal или Custom (W×H в мм).",
 "f_wh_l":"W × H, мм","f_wh_h":"Ширина × высота в мм. Используется при 'Custom', пример: '210 x 297'.",
 "f_media_l":"media","f_media_h":"Носитель: paper / plastic / metal / wood / glass. Влияет на подсказки и подпись по краям. Для стекла: каждая пластина = одна страница архива.",
 "f_dpi_l":"DPI","f_dpi_h":"Разрешение печати и скана. 600 — офисный лазерник; 2400/4800 — струйник; 1000+ — гравировка.",
 "f_color_l":"color_mode","f_color_h":"mono — только яркость (1 канал). rgb — 3 канала (×3 ёмкости). Нужен цветной принтер и сканер.",
 "f_bits_l":"bits_per_cell","f_bits_h":"Бит на ячейку (в rgb — на каждый канал): 1 → 2 уровня, 2 → 4, 4 → 16, 8 → 256.",
 "f_cell_px_l":"cell_px","f_cell_px_h":"Размер ячейки в пикселях. 4 = усреднение 4×4 (устойчиво к шуму). 1-2 — компактнее, но капризнее.",
 "f_ecc_l":"ECC","f_ecc_h":"Внутренняя коррекция ошибок: rs (Рид-Соломон, рекомендуется), repetition (×3), none.",
 "f_nsym_l":"ECC nsym","f_nsym_h":"Байт чётности RS на блок 255 Б: 16 ≈ 6% избытка, 32 ≈ 14%, 4-8 — слабее.",
 "f_comp_l":"Compression","f_comp_h":"Сжатие перед записью: zlib (текст/код 3-5×), none (для уже сжатых jpg/mp4/zip).",
 "f_outer_l":"Outer ECC","f_outer_h":"Внешняя защита: crc (CRC32, дёшево), repeat (дубль потока ×2), none.",
 "f_arch_l":"Archive name","f_arch_h":"Имя архива: печатается по краям листа и входит в ID для сборки страниц.",
 "f_glass_profile_l":"glass_profile","f_glass_profile_h":"Профиль стекла 3D. Синхронизируется с «Профиль» выше. Кнопки — в строке «Стекло 3D».",
},
"en": {
 "sec_settings":"Settings","lang_label":"Language:",
 "pack_label":"Pack file/folder (preserve name and structure)",
 "btn_encode_files":"Encode file(s)","btn_encode_dir":"Encode folder",
 "btn_encode_text":"Encode text","btn_decode":"Decode",
 "btn_verify":"Verify","btn_selftest":"Selftest","btn_exit":"Exit",
 "btn_glass_label":"Glass 3D:","btn_glass_enc":"→ G-code","btn_glass_dec":"← from G-code/.npy",
 "dialog_text_title":"Encode text","dialog_encode":"Encode","dialog_cancel":"Cancel",
 "dialog_zip_title":"ZIP container","dialog_zip_ask":"Extract '{name}' into a folder?",
 "err_title":"Error","log_no_glass":"ulds_glass.py not found",
 "log_selftest_ok":"Selftest OK: 4096 B, {n} pages","log_selftest_fail":"Selftest FAIL: {e}",
 "log_encoding":"Encoding {size} B ({count} file(s))...","log_decoding":"Decoding...",
 "log_decoded":"Decoded: {kind}, name={name}, {size} B","log_zip_extract":"OK: extracted → {out}",
 "log_verify":"Verify: {s}","log_glass_enc":"Encoding to glass {size} B, profile {name}...",
 "log_glass_ok":"OK: {layers} → {dst} (capacity {cap:.4f} GB)",
 "log_glass_dec":"Decoding {file}, profile {name}...","log_no_file":"No file chosen",
 "log_multi_no_pack":"Enable packing for multiple files",
 "log_bad_wh":"Cannot parse W×H (example: '210 x 297')",
 "f_profile_l":"Profile","f_profile_h":"Device parameter preset. Auto-fills DPI/color/bits/cell_px/media/glass_profile. Pick the closest, then edit manually.",
 "f_page_l":"Format","f_page_h":"Sheet/blank size: A3, A4, A5, Letter, Legal or Custom (W×H in mm).",
 "f_wh_l":"W × H, mm","f_wh_h":"Width × height in mm. Used when 'Custom' is selected, e.g. '210 x 297'.",
 "f_media_l":"media","f_media_h":"Media: paper / plastic / metal / wood / glass. Affects hints and margin caption. For glass: each plate = one archive page.",
 "f_dpi_l":"DPI","f_dpi_h":"Print/scan resolution. 600 — office laser; 2400/4800 — inkjet; 1000+ — engraving.",
 "f_color_l":"color_mode","f_color_h":"mono — luminance only (1 channel). rgb — 3 channels (×3 capacity). Needs color printer and scanner.",
 "f_bits_l":"bits_per_cell","f_bits_h":"Bits per cell (in rgb — per channel): 1 → 2 levels, 2 → 4, 4 → 16, 8 → 256.",
 "f_cell_px_l":"cell_px","f_cell_px_h":"Cell size in pixels. 4 = 4×4 averaging (noise-resistant). 1-2 — denser but fragile.",
 "f_ecc_l":"ECC","f_ecc_h":"Inner error correction: rs (Reed–Solomon, recommended), repetition (×3), none.",
 "f_nsym_l":"ECC nsym","f_nsym_h":"RS parity bytes per 255 B block: 16 ≈ 6% overhead, 32 ≈ 14%, 4-8 — weaker.",
 "f_comp_l":"Compression","f_comp_h":"Pre-write compression: zlib (text/code 3-5×), none (for already compressed jpg/mp4/zip).",
 "f_outer_l":"Outer ECC","f_outer_h":"Outer protection: crc (CRC32, cheap), repeat (stream duplicated ×2), none.",
 "f_arch_l":"Archive name","f_arch_h":"Archive name: printed on margins and part of the page-assembly ID.",
 "f_glass_profile_l":"glass_profile","f_glass_profile_h":"Glass 3D profile. Synced with the Profile above. Buttons — in the Glass 3D row.",
},
"es": {
 "sec_settings":"Configuración","lang_label":"Idioma:",
 "pack_label":"Empaquetar archivo/carpeta (conservar nombre y estructura)",
 "btn_encode_files":"Codificar archivo(s)","btn_encode_dir":"Codificar carpeta",
 "btn_encode_text":"Codificar texto","btn_decode":"Decodificar",
 "btn_verify":"Verificar","btn_selftest":"Autotest","btn_exit":"Salir",
 "btn_glass_label":"Vidrio 3D:","btn_glass_enc":"→ G-code","btn_glass_dec":"← de G-code/.npy",
 "dialog_text_title":"Codificar texto","dialog_encode":"Codificar","dialog_cancel":"Cancelar",
 "dialog_zip_title":"Contenedor ZIP","dialog_zip_ask":"¿Extraer '{name}' en una carpeta?",
 "err_title":"Error","log_no_glass":"ulds_glass.py no encontrado",
 "log_selftest_ok":"Autotest OK: 4096 B, {n} pág.","log_selftest_fail":"Autotest FAIL: {e}",
 "log_encoding":"Codificando {size} B ({count} archivo(s))...","log_decoding":"Decodificando...",
 "log_decoded":"Decodificado: {kind}, nombre={name}, {size} B","log_zip_extract":"OK: extraído → {out}",
 "log_verify":"Verificar: {s}","log_glass_enc":"Codificando en vidrio {size} B, perfil {name}...",
 "log_glass_ok":"OK: {layers} → {dst} (capacidad {cap:.4f} GB)",
 "log_glass_dec":"Decodificando {file}, perfil {name}...","log_no_file":"Sin archivo",
 "log_multi_no_pack":"Active empaquetado para múltiples archivos",
 "log_bad_wh":"No se puede interpretar W×H (ejemplo: '210 x 297')",
 "f_profile_l":"Perfil","f_profile_h":"Preset de parámetros del equipo. Rellena DPI/color/bits/cell_px/media/glass_profile. Elija el más cercano y ajuste manualmente.",
 "f_page_l":"Formato","f_page_h":"Tamaño de hoja/pieza: A3, A4, A5, Letter, Legal o Custom (W×H en mm).",
 "f_wh_l":"W × H, mm","f_wh_h":"Ancho × alto en mm. Se usa con 'Custom', p.ej. '210 x 297'.",
 "f_media_l":"media","f_media_h":"Medio: paper / plastic / metal / wood / glass. Influye en las pistas y en el pie de márgenes. Para vidrio: cada placa = una página del archivo.",
 "f_dpi_l":"DPI","f_dpi_h":"Resolución de impresión/escaneo. 600 — láser de oficina; 2400/4800 — inyección de tinta; 1000+ — grabado.",
 "f_color_l":"color_mode","f_color_h":"mono — solo luminancia (1 canal). rgb — 3 canales (×3 capacidad). Necesita impresora y escáner a color.",
 "f_bits_l":"bits_per_cell","f_bits_h":"Bits por celda (en rgb — por canal): 1 → 2 niveles, 2 → 4, 4 → 16, 8 → 256.",
 "f_cell_px_l":"cell_px","f_cell_px_h":"Tamaño de celda en píxeles. 4 = promedio 4×4 (resistente al ruido). 1-2 — más denso pero frágil.",
 "f_ecc_l":"ECC","f_ecc_h":"Corrección interna: rs (Reed–Solomon, recomendado), repetition (×3), none.",
 "f_nsym_l":"ECC nsym","f_nsym_h":"Bytes de paridad RS por bloque de 255 B: 16 ≈ 6% de redundancia, 32 ≈ 14%, 4-8 — más débil.",
 "f_comp_l":"Compresión","f_comp_h":"Compresión antes de escribir: zlib (texto/código 3-5×), none (ya comprimidos jpg/mp4/zip).",
 "f_outer_l":"Outer ECC","f_outer_h":"Protección externa: crc (CRC32, económico), repeat (duplica el flujo ×2), none.",
 "f_arch_l":"Nombre archivo","f_arch_h":"Nombre del archivo: se imprime en los márgenes y forma parte del ID de ensamblaje.",
 "f_glass_profile_l":"glass_profile","f_glass_profile_h":"Perfil de vidrio 3D. Se sincroniza con «Perfil» arriba. Botones — en la fila «Vidrio 3D».",
},
"uk": {
 "sec_settings":"Налаштування","lang_label":"Мова:",
 "pack_label":"Пакувати файл/теку (зберегти ім'я та структуру)",
 "btn_encode_files":"Кодувати файл(и)","btn_encode_dir":"Кодувати теку",
 "btn_encode_text":"Кодувати текст","btn_decode":"Декодувати",
 "btn_verify":"Перевірити","btn_selftest":"Автотест","btn_exit":"Вихід",
 "btn_glass_label":"Скло 3D:","btn_glass_enc":"→ G-code","btn_glass_dec":"← з G-code/.npy",
 "dialog_text_title":"Кодувати текст","dialog_encode":"Кодувати","dialog_cancel":"Скасувати",
 "dialog_zip_title":"ZIP-контейнер","dialog_zip_ask":"Розпакувати '{name}' у теку?",
 "err_title":"Помилка","log_no_glass":"ulds_glass.py не знайдено",
 "log_selftest_ok":"Автотест OK: 4096 B, {n} стор.","log_selftest_fail":"Автотест FAIL: {e}",
 "log_encoding":"Кодую {size} B ({count} файл.)...","log_decoding":"Декодую...",
 "log_decoded":"Декодовано: {kind}, ім'я={name}, {size} B","log_zip_extract":"OK: розпаковано → {out}",
 "log_verify":"Перевірити: {s}","log_glass_enc":"Кодую в скло {size} B, профіль {name}...",
 "log_glass_ok":"OK: {layers} → {dst} (ємність {cap:.4f} ГБ)",
 "log_glass_dec":"Декодую {file}, профіль {name}...","log_no_file":"Файл не вибрано",
 "log_multi_no_pack":"Для кількох файлів увімкніть пакування",
 "log_bad_wh":"Не можу розібрати W×H (приклад: '210 x 297')",
 "f_profile_l":"Профіль","f_profile_h":"Пресет параметрів обладнання. Автозаповнює DPI/color/bits/cell_px/media/glass_profile. Виберіть найближчий — потім правте вручну.",
 "f_page_l":"Формат","f_page_h":"Розмір листа/заготовки: A3, A4, A5, Letter, Legal або Custom (W×H у мм).",
 "f_wh_l":"W × H, мм","f_wh_h":"Ширина × висота в мм. Використовується при 'Custom', приклад: '210 x 297'.",
 "f_media_l":"media","f_media_h":"Носій: paper / plastic / metal / wood / glass. Впливає на підказки та підпис по краях. Для скла: кожна пластина = одна сторінка архіву.",
 "f_dpi_l":"DPI","f_dpi_h":"Роздільна здатність друку й сканування. 600 — офісний лазерник; 2400/4800 — струминний; 1000+ — гравіювання.",
 "f_color_l":"color_mode","f_color_h":"mono — лише яскравість (1 канал). rgb — 3 канали (×3 ємності). Потрібен кольоровий принтер і сканер.",
 "f_bits_l":"bits_per_cell","f_bits_h":"Біт на ячейку (в rgb — на кожен канал): 1 → 2 рівні, 2 → 4, 4 → 16, 8 → 256.",
 "f_cell_px_l":"cell_px","f_cell_px_h":"Розмір ячейки в пікселях. 4 = усереднення 4×4 (стійко до шуму). 1-2 — компактніше, але капризніше.",
 "f_ecc_l":"ECC","f_ecc_h":"Внутрішня корекція помилок: rs (Рід-Соломон, рекомендовано), repetition (×3), none.",
 "f_nsym_l":"ECC nsym","f_nsym_h":"Байт парності RS на блок 255 Б: 16 ≈ 6% надлишку, 32 ≈ 14%, 4-8 — слабше.",
 "f_comp_l":"Стиснення","f_comp_h":"Стиснення перед записом: zlib (текст/код 3-5×), none (для вже стиснених jpg/mp4/zip).",
 "f_outer_l":"Outer ECC","f_outer_h":"Зовнішній захист: crc (CRC32, дешево), repeat (дублює потік ×2), none.",
 "f_arch_l":"Назва архіву","f_arch_h":"Назва архіву: друкується по краях і входить в ID для складання сторінок.",
 "f_glass_profile_l":"glass_profile","f_glass_profile_h":"Профіль скла 3D. Синхронізується з «Профіль» вище. Кнопки — в рядку «Скло 3D».",
},
}

def _load_lang():
    try:
        with open(os.path.join(os.path.expanduser("~"), ".ulds_gui.json"), encoding="utf-8") as f:
            return json.load(f).get("lang", "ru")
    except Exception: return "ru"

def _save_lang(lang):
    try:
        with open(os.path.join(os.path.expanduser("~"), ".ulds_gui.json"), "w", encoding="utf-8") as f:
            json.dump({"lang": lang}, f)
    except Exception: pass

def launch_gui():
    state = {"lang": _load_lang()}; vv = {}
    refs = {"labels":{}, "hints":{}, "buttons":{}, "pack":None, "lang_lbl":None,
            "glass_lbl":None, "title":None, "lang_combo":None}
    root = tk.Tk(); root.geometry("1060x920"); root.minsize(1060, 720)

    def T(k, **kw):
        d = I18N.get(state["lang"], I18N["en"])
        s = d.get(k) or I18N["en"].get(k, k)
        return s.format(**kw) if kw else s

    def L(msg):
        log.insert("end", msg + "\n"); log.see("end"); root.update()

    def apply_profile(*_):
        p = vv["profile"].get()
        if p not in ulds.PROFILES: return
        pr = ulds.PROFILES[p]
        for k, vk in [("dpi","dpi"),("color","color"),("bits","bits"),("cell_px","cell_px")]:
            vv[vk].set(str(pr[k]))
        vv["media"].set(pr.get("media","paper"))
        if "glass_profile" in pr: vv["glass_profile"].set(pr["glass_profile"])

    def apply_page(*_):
        p = vv["page"].get()
        if p in ulds.PAPER_SIZES:
            w, h = ulds.PAPER_SIZES[p]; vv["wh"].set(f"{w:g} x {h:g}")

    def parse_page():
        p = vv["page"].get()
        if p in ulds.PAPER_SIZES: return p, ulds.PAPER_SIZES[p][0], ulds.PAPER_SIZES[p][1]
        try:
            s = vv["wh"].get().lower().replace("x"," ").split()
            return "Custom", float(s[0]), float(s[1])
        except Exception: raise ValueError(T("log_bad_wh"))

    def cfg():
        preset, pw, ph = parse_page()
        return ulds.Config(dpi=int(vv["dpi"].get()), bits_per_cell=int(vv["bits"].get()),
                           cell_px=int(vv["cell_px"].get()), ecc_mode=vv["ecc"].get(),
                           ecc_nsym=int(vv["nsym"].get()), compression=vv["comp"].get(),
                           outer_ecc=vv["outer"].get(), color_mode=vv["color"].get(),
                           page_preset=preset, page_w_mm=pw, page_h_mm=ph,
                           media=vv["media"].get(), archive_name=vv["arch"].get())

    def set_lang(lang):
        state["lang"] = lang; _save_lang(lang)
        root.title(f"ULDS v{ulds.VERSION} — {T('sec_settings')}")
        if refs["title"]: refs["title"].config(text=T("sec_settings"))
        for k, w in refs["labels"].items(): w.config(text=T(f"f_{k}_l"))
        for k, w in refs["hints"].items(): w.config(text=T(f"f_{k}_h"))
        for k, w in refs["buttons"].items(): w.config(text=T(k))
        if refs["pack"]: refs["pack"].config(text=T("pack_label"))
        if refs["lang_lbl"]: refs["lang_lbl"].config(text=T("lang_label"))
        if refs["glass_lbl"]: refs["glass_lbl"].config(text=T("btn_glass_label"))
        refs["lang_combo"].set(dict(LANGS)[lang])

    refs["title"] = ttk.Label(root, text=T("sec_settings"), font=("",10,"bold"))
    refs["title"].pack(anchor="w", padx=10, pady=(8,2))
    grid = ttk.Frame(root); grid.pack(fill="x", padx=10, pady=2)
    for row, (key, kind, choices) in enumerate(FIELDS):
        lb = ttk.Label(grid, text=T(f"f_{key}_l"), width=15)
        lb.grid(row=row, column=0, sticky="w", pady=1); refs["labels"][key] = lb
        v = tk.StringVar(value=DEFAULTS.get(key,"")); vv[key] = v
        w = ttk.Combobox(grid, textvariable=v, values=choices, width=22, state="readonly") \
            if kind == "combo" else ttk.Entry(grid, textvariable=v, width=24)
        w.grid(row=row, column=1, sticky="w", padx=6)
        hb = ttk.Label(grid, text=T(f"f_{key}_h"), foreground="#555",
                       wraplength=660, justify="left")
        hb.grid(row=row, column=2, sticky="w", padx=8); refs["hints"][key] = hb
    grid.columnconfigure(2, weight=1)
    vv["profile"].trace_add("write", apply_profile)
    vv["page"].trace_add("write", apply_page)

    lrow = ttk.Frame(root); lrow.pack(fill="x", padx=10, pady=(6,2))
    refs["lang_lbl"] = ttk.Label(lrow, text=T("lang_label"), width=15)
    refs["lang_lbl"].pack(side="left")
    lang_var = tk.StringVar(value=dict(LANGS)[state["lang"]])
    refs["lang_combo"] = ttk.Combobox(lrow, textvariable=lang_var, width=15, state="readonly",
                                      values=[n for _,n in LANGS])
    refs["lang_combo"].pack(side="left", padx=6)
    def on_lang(_=None):
        for c, n in LANGS:
            if n == lang_var.get(): set_lang(c); break
    refs["lang_combo"].bind("<<ComboboxSelected>>", on_lang)

    opts = ttk.Frame(root); opts.pack(fill="x", padx=10, pady=(6,2))
    pack_var = tk.BooleanVar(value=True)
    refs["pack"] = ttk.Checkbutton(opts, variable=pack_var, text=T("pack_label"))
    refs["pack"].pack(side="left")

    log = scrolledtext.ScrolledText(root, height=12)
    log.pack(fill="both", expand=True, padx=10, pady=5)

    def _gcfg(name): return ulds_glass.get_profile(name)
    def do_enc(payload, dst, c):
        imgs = ulds.encode_archive(payload, c); ulds._save(imgs, dst, c.dpi)
        L(f"OK: {len(payload)} B → {len(imgs)} стр. → {dst}")

    def enc_files():
        s = filedialog.askopenfilenames(filetypes=[("Все файлы","*.*")])
        if not s: L(T("log_no_file")); return
        d = filedialog.asksaveasfilename(defaultextension=".pdf",
                filetypes=[("PDF","*.pdf"),("PNG","*.png")])
        if not d: return
        try:
            c = cfg()
            payload = ulds.pack_paths(s) if pack_var.get() else open(s[0],"rb").read()
            if not pack_var.get() and len(s) > 1: raise ValueError(T("log_multi_no_pack"))
            L(T("log_encoding", size=len(payload), count=len(s))); do_enc(payload, d, c)
        except Exception as e: L(f"ERR: {e}"); messagebox.showerror(T("err_title"), str(e))

    def enc_dir():
        s = filedialog.askdirectory()
        if not s: return
        d = filedialog.asksaveasfilename(defaultextension=".pdf",
                filetypes=[("PDF","*.pdf"),("PNG","*.png")])
        if not d: return
        try:
            c = cfg(); payload = ulds.pack_paths([s])
            L(T("log_encoding", size=len(payload), count=1)); do_enc(payload, d, c)
        except Exception as e: L(f"ERR: {e}"); messagebox.showerror(T("err_title"), str(e))

    def enc_text():
        top = tk.Toplevel(root); top.title(T("dialog_text_title")); top.geometry("520x400")
        txt = tk.Text(top, wrap="word"); txt.pack(fill="both", expand=True, padx=6, pady=6)
        txt.insert("1.0", "Hello, ULDS!")
        def ok():
            s = txt.get("1.0","end-1c").encode("utf-8"); top.destroy()
            d = filedialog.asksaveasfilename(defaultextension=".pdf",
                    filetypes=[("PDF","*.pdf"),("PNG","*.png")])
            if not d: return
            try:
                c = cfg(); payload = ulds.pack_one("text.txt", s) if pack_var.get() else s
                L(T("log_encoding", size=len(payload), count=1)); do_enc(payload, d, c)
            except Exception as e: L(f"ERR: {e}"); messagebox.showerror(T("err_title"), str(e))
        bar = ttk.Frame(top); bar.pack(fill="x")
        ttk.Button(bar, text=T("dialog_encode"), command=ok).pack(side="left", padx=6, pady=4)
        ttk.Button(bar, text=T("dialog_cancel"), command=top.destroy).pack(side="right", padx=6, pady=4)

    def dec_():
        s = filedialog.askopenfilenames(filetypes=[
            ("PDF/Изображения","*.pdf *.png *.tif *.tiff"),("Все файлы","*.*")])
        if not s: L(T("log_no_file")); return
        try:
            c = cfg()
            imgs = ulds.load_pdf(s[0], c.dpi) if len(s)==1 and s[0].lower().endswith(".pdf") \
                   else [Image.open(p) for p in s]
            L(T("log_decoding"))
            data, _ = ulds.decode_archive(imgs, c, verbose=True)
            kind, name, raw = ulds.unpack_data(data)
            L(T("log_decoded", kind=kind, name=name, size=len(raw)))
            if kind == "zip":
                if messagebox.askyesno(T("dialog_zip_title"), T("dialog_zip_ask", name=name)):
                    out = filedialog.askdirectory()
                    if not out: return
                    with zipfile.ZipFile(io.BytesIO(raw)) as z:
                        for m in z.namelist():
                            if os.path.isabs(m) or ".." in m.replace("\\","/").split("/"): continue
                            z.extract(m, out)
                    L(T("log_zip_extract", out=out))
                else:
                    d = filedialog.asksaveasfilename(initialfile=name, defaultextension=".zip")
                    if d: open(d,"wb").write(raw); L(f"OK: → {d}")
            else:
                d = filedialog.asksaveasfilename(initialfile=name)
                if d: open(d,"wb").write(raw); L(f"OK: {len(raw)} B → {d}")
        except Exception as e: L(f"ERR: {e}"); messagebox.showerror(T("err_title"), str(e))

    def ver_():
        s = filedialog.askopenfilenames(filetypes=[
            ("PDF/Изображения","*.pdf *.png *.tif *.tiff"),("Все файлы","*.*")])
        if not s: L(T("log_no_file")); return
        try:
            c = cfg()
            imgs = ulds.load_pdf(s[0], c.dpi) if len(s)==1 and s[0].lower().endswith(".pdf") \
                   else [Image.open(p) for p in s]
            r = ulds.verify_images(imgs, c)
            for p in r["pages"]: L(str(p))
            L(T("log_verify", s=r["summary"]))
        except Exception as e: L(f"ERR: {e}"); messagebox.showerror(T("err_title"), str(e))

    def st_():
        try: c = cfg(); n = ulds.selftest(c, 4096); L(T("log_selftest_ok", n=n))
        except Exception as e: L(T("log_selftest_fail", e=e))

    def glass_enc():
        if not HAS_GLASS: messagebox.showerror(T("err_title"), T("log_no_glass")); return
        s = filedialog.askopenfilenames(filetypes=[("Все файлы","*.*")])
        if not s: L(T("log_no_file")); return
        d = filedialog.asksaveasfilename(defaultextension=".gcode",
                filetypes=[("G-code","*.gcode *.nc")])
        if not d: return
        try:
            c = cfg(); g = _gcfg(vv["glass_profile"].get())
            payload = ulds.pack_paths(s) if pack_var.get() else open(s[0],"rb").read()
            L(T("log_glass_enc", size=len(payload), name=g.name))
            info = ulds.encode_to_glass(payload, c, g, d)
            L(T("log_glass_ok", layers=info["layers"], dst=d, cap=info["capacity_gb"]))
        except Exception as e: L(f"ERR: {e}"); messagebox.showerror(T("err_title"), str(e))

    def glass_dec():
        if not HAS_GLASS: messagebox.showerror(T("err_title"), T("log_no_glass")); return
        s = filedialog.askopenfilename(filetypes=[
            ("G-code/NPY","*.gcode *.nc *.npy"),("Все файлы","*.*")])
        if not s: L(T("log_no_file")); return
        d = filedialog.asksaveasfilename()
        if not d: return
        try:
            c = cfg(); g = _gcfg(vv["glass_profile"].get())
            npy = s if s.endswith(".npy") else None
            L(T("log_glass_dec", file=s, name=g.name))
            data = ulds.decode_from_glass(None if npy else s, c, g, npy_path=npy)
            kind, name, raw = ulds.unpack_data(data)
            L(T("log_decoded", kind=kind, name=name, size=len(raw)))
            if kind == "zip":
                out = filedialog.askdirectory()
                if out:
                    with zipfile.ZipFile(io.BytesIO(raw)) as z:
                        for m in z.namelist():
                            if not os.path.isabs(m) and ".." not in m.replace("\\","/").split("/"):
                                z.extract(m, out)
                    L(T("log_zip_extract", out=out))
            else:
                open(d,"wb").write(raw); L(f"OK: {len(raw)} B → {d}")
        except Exception as e: L(f"ERR: {e}"); messagebox.showerror(T("err_title"), str(e))

    bt = ttk.Frame(root); bt.pack(fill="x", padx=10, pady=5)
    for key, cmd in [("btn_encode_files",enc_files),("btn_encode_dir",enc_dir),
                     ("btn_encode_text",enc_text),("btn_decode",dec_),
                     ("btn_verify",ver_),("btn_selftest",st_)]:
        b = ttk.Button(bt, text=T(key), command=cmd); b.pack(side="left", padx=2)
        refs["buttons"][key] = b
    b = ttk.Button(bt, text=T("btn_exit"), command=root.destroy)
    b.pack(side="right", padx=2); refs["buttons"]["btn_exit"] = b

    gbt = ttk.Frame(root); gbt.pack(fill="x", padx=10, pady=2)
    refs["glass_lbl"] = ttk.Label(gbt, text=T("btn_glass_label"), font=("",9,"bold"))
    refs["glass_lbl"].pack(side="left")
    b = ttk.Button(gbt, text=T("btn_glass_enc"), command=glass_enc)
    b.pack(side="left", padx=2); refs["buttons"]["btn_glass_enc"] = b
    b = ttk.Button(gbt, text=T("btn_glass_dec"), command=glass_dec)
    b.pack(side="left", padx=2); refs["buttons"]["btn_glass_dec"] = b

    root.title(f"ULDS v{ulds.VERSION} — {T('sec_settings')}")
    root.mainloop()

if __name__ == "__main__":
    launch_gui()