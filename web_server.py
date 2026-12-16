#!/usr/bin/env python3
"""ULDS Web Server — веб-интерфейс для ULDS v3.3."""
import os, sys, io, zipfile, tempfile, hashlib, zlib, struct
from flask import Flask, request, send_file, jsonify, Response
from PIL import Image
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import ulds
try:
    import ulds_glass
    HAS_GLASS = True
except ImportError:
    HAS_GLASS = False

app = Flask(__name__)
app.config['MAX_CONTENT_LENGTH'] = 512 * 1024 * 1024

PROJECT_FILES = ['ulds.py', 'ulds_gui.py', 'ulds_glass.py',
                 'make_ulds_docs.py', 'ULDS_Documentation.pdf']
GLASS_PROFILES = ['silica', 'accessible-40um', 'accessible-10um', 'accessible-4um']

def cfg_from_form(form):
    page = form.get('page', 'A4')
    if page in ulds.PAPER_SIZES: pw, ph = ulds.PAPER_SIZES[page]
    else: pw, ph = float(form.get('w_mm') or 210), float(form.get('h_mm') or 297)
    return ulds.Config(
        dpi=int(form.get('dpi', 600)), bits_per_cell=int(form.get('bits', 4)),
        cell_px=int(form.get('cell_px', 4)), ecc_mode=form.get('ecc', 'rs'),
        ecc_nsym=int(form.get('nsym', 16)), compression=form.get('compression', 'zlib'),
        outer_ecc=form.get('outer', 'crc'), color_mode=form.get('color', 'mono'),
        page_preset=page, page_w_mm=pw, page_h_mm=ph,
        media=form.get('media', 'paper'), archive_name=form.get('archive', 'ARCHIVE'))

def pack_files(files, pack):
    if not pack or len(files) == 1: return files[0].read()
    bio = io.BytesIO()
    with zipfile.ZipFile(bio, 'w', zipfile.ZIP_STORED) as z:
        for f in files: z.writestr(f.filename, f.read())
    return bio.getvalue()

def files_to_images(files, dpi):
    imgs = []
    for f in files:
        b = f.read()
        if f.filename.lower().endswith('.pdf'):
            from pdf2image import convert_from_bytes
            imgs.extend(convert_from_bytes(b, dpi=dpi, grayscale=False))
        else:
            imgs.append(Image.open(io.BytesIO(b)))
    return imgs

@app.route('/api/profiles')
def api_profiles():
    return jsonify({'version': ulds.VERSION, 'profiles': ulds.PROFILES,
                    'paper_sizes': ulds.PAPER_SIZES, 'media': ulds.MEDIA_CHOICES,
                    'glass_profiles': GLASS_PROFILES, 'has_glass': HAS_GLASS})

@app.route('/api/selftest', methods=['POST'])
def api_selftest():
    try:
        cfg = cfg_from_form(request.form); n = ulds.selftest(cfg, 4096)
        return jsonify({'ok': True, 'pages': n, 'config': cfg.summary()})
    except Exception as e: return jsonify({'ok': False, 'error': str(e)}), 400

@app.route('/api/encode', methods=['POST'])
def api_encode():
    try:
        cfg = cfg_from_form(request.form); files = request.files.getlist('files')
        if not files: return jsonify({'ok': False, 'error': 'no files'}), 400
        payload = pack_files(files, request.form.get('pack', 'true') == 'true')
        imgs = ulds.encode_archive(payload, cfg)
        fmt = request.form.get('format', 'pdf')
        name = (request.form.get('archive', 'ulds') or 'ulds').replace('/', '_')
        if fmt == 'pdf' or len(imgs) > 1:
            import img2pdf
            blobs = []
            for img in imgs:
                ibuf = io.BytesIO()
                img.save(ibuf, format='PNG', dpi=(cfg.dpi, cfg.dpi))
                blobs.append(ibuf.getvalue())
            # явный layout: страница в мм, по cfg.page_w_mm × page_h_mm
            layout = img2pdf.get_layout_fun(
                (img2pdf.mm_to_pt(cfg.page_w_mm), img2pdf.mm_to_pt(cfg.page_h_mm)))
            buf = io.BytesIO(img2pdf.convert(blobs, layout_fun=layout))
            return send_file(buf, mimetype='application/pdf', as_attachment=True,
                             download_name=name + '.pdf')
        buf = io.BytesIO()
        imgs[0].save(buf, format='PNG', dpi=(cfg.dpi, cfg.dpi)); buf.seek(0)
        return send_file(buf, mimetype='image/png', as_attachment=True,
                         download_name=name + '.png')
    except Exception as e: return jsonify({'ok': False, 'error': str(e)}), 400

@app.route('/api/decode', methods=['POST'])
def api_decode():
    try:
        cfg = cfg_from_form(request.form); files = request.files.getlist('files')
        if not files: return jsonify({'ok': False, 'error': 'no files'}), 400
        imgs = files_to_images(files, cfg.dpi)
        data, _ = ulds.decode_archive(imgs, cfg, verbose=True)
        kind, name, raw = ulds.unpack_data(data)
        return send_file(io.BytesIO(raw), mimetype='application/octet-stream',
                         as_attachment=True, download_name=name)
    except Exception as e: return jsonify({'ok': False, 'error': str(e)}), 400

@app.route('/api/verify', methods=['POST'])
def api_verify():
    try:
        cfg = cfg_from_form(request.form); files = request.files.getlist('files')
        if not files: return jsonify({'ok': False, 'error': 'no files'}), 400
        r = ulds.verify_images(files_to_images(files, cfg.dpi), cfg)
        return jsonify({'ok': True, 'report': r})
    except Exception as e: return jsonify({'ok': False, 'error': str(e)}), 400

@app.route('/api/glass/encode', methods=['POST'])
def api_glass_encode():
    if not HAS_GLASS: return jsonify({'ok': False, 'error': 'ulds_glass.py not found'}), 400
    try:
        cfg = cfg_from_form(request.form)
        gcfg = ulds_glass.get_profile(request.form.get('glass_profile', 'accessible-40um'))
        files = request.files.getlist('files')
        if not files: return jsonify({'ok': False, 'error': 'no files'}), 400
        payload = pack_files(files, request.form.get('pack', 'true') == 'true')
        aid = hashlib.sha256(cfg.archive_name.encode()).digest()[:8]
        torig = len(payload); per = ulds.detect_period(payload)
        body = struct.pack(">HI", per[0], per[1]) + payload[:per[0]] if per else payload
        comp = zlib.compress(body, 9) if cfg.compression == 'zlib' else body
        tcomp = len(comp); sha = hashlib.sha256(comp).digest(); flags = 0
        if cfg.compression == 'zlib': flags |= ulds.F_COMP
        if per: flags |= ulds.F_PERIODIC
        if cfg.outer_ecc in ('crc', 'repeat'): flags |= ulds.F_CRC
        if cfg.outer_ecc == 'repeat': flags |= ulds.F_REPEAT
        crc = zlib.crc32(comp) & 0xffffffff
        hdr = ulds.build_header(aid, 1, 1, 0, tcomp, torig, tcomp, crc, sha, flags)
        ecc = ulds.apply_ecc(hdr + comp, cfg)
        if cfg.outer_ecc == 'repeat': ecc = ecc + ecc
        layers = ulds_glass.encode_glass_3d(ecc, gcfg)
        with tempfile.NamedTemporaryFile(delete=False, suffix='.gcode', mode='w') as tf:
            tmp = tf.name
        ulds_glass.export_gcode(layers, gcfg, tmp)
        data = open(tmp, 'rb').read(); os.unlink(tmp)
        est = ulds_glass.estimate_capacity(gcfg)
        resp = send_file(io.BytesIO(data), mimetype='text/plain', as_attachment=True,
                         download_name=(cfg.archive_name or 'ulds') + '.gcode')
        resp.headers['X-Capacity-GB'] = str(est['raw_gb'])
        return resp
    except Exception as e: return jsonify({'ok': False, 'error': str(e)}), 400

@app.route('/api/glass/decode', methods=['POST'])
def api_glass_decode():
    if not HAS_GLASS: return jsonify({'ok': False, 'error': 'ulds_glass.py not found'}), 400
    try:
        cfg = cfg_from_form(request.form)
        gcfg = ulds_glass.get_profile(request.form.get('glass_profile', 'accessible-40um'))
        f = request.files.get('file')
        if not f: return jsonify({'ok': False, 'error': 'no file'}), 400
        b = f.read()
        if f.filename.endswith('.npy'): layers = np.load(io.BytesIO(b))
        else:
            with tempfile.NamedTemporaryFile(delete=False, suffix='.gcode', mode='wb') as tf:
                tf.write(b); tmp = tf.name
            layers = ulds_glass.parse_gcode(tmp, gcfg); os.unlink(tmp)
        enc = ulds_glass.decode_glass_3d(layers, gcfg)
        for tr in (False, True):
            buf = enc[:len(enc)//2] if tr else enc
            try:
                pl = ulds.remove_ecc(buf, cfg); h = ulds.parse_header(pl)
                if bool(h["flags"] & ulds.F_REPEAT) != tr: continue
                ch = pl[ulds.HDR_SIZE:ulds.HDR_SIZE + h["chunk_sz"]]
                if len(ch) != h["chunk_sz"]: continue
                if (h["flags"] & ulds.F_CRC) and (zlib.crc32(ch) & 0xffffffff) != h["crc"]: continue
                bo = zlib.decompress(ch) if (h["flags"] & ulds.F_COMP) else ch
                if h["flags"] & ulds.F_PERIODIC:
                    p, c = struct.unpack(">HI", bo[:6]); bo = bo[6:6+p] * c
                if len(bo) == h["total_orig"]:
                    kind, name, raw = ulds.unpack_data(bo)
                    return send_file(io.BytesIO(raw), mimetype='application/octet-stream',
                                     as_attachment=True, download_name=name)
            except Exception: continue
        return jsonify({'ok': False, 'error': 'decode failed'}), 400
    except Exception as e: return jsonify({'ok': False, 'error': str(e)}), 400

@app.route('/api/download/<path:filename>')
def api_download(filename):
    if filename not in PROJECT_FILES:
        return jsonify({'ok': False, 'error': 'not found'}), 404
    fp = os.path.join(HERE, filename)
    if not os.path.exists(fp):
        return jsonify({'ok': False, 'error': 'file missing on disk'}), 404
    return send_file(fp, as_attachment=True, download_name=filename)

@app.route('/api/download-all')
def api_download_all():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as z:
        for fn in PROJECT_FILES:
            fp = os.path.join(HERE, fn)
            if os.path.exists(fp): z.write(fp, fn)
    buf.seek(0)
    return send_file(buf, mimetype='application/zip', as_attachment=True,
                     download_name='ULDS_project.zip')

@app.route('/')
def index(): return Response(HTML, mimetype='text/html; charset=utf-8')

HTML = r"""<!DOCTYPE html>
<html lang="ru">
<head>
<meta charset="utf-8">
<title>ULDS Web</title>
<style>
* { box-sizing: border-box; }
body { font-family: Arial, sans-serif; margin: 0; background: #f5f5f5; color: #222; }
header { background: #1e293b; color: #fff; padding: 12px 20px; display: flex; align-items: center; gap: 20px; flex-wrap: wrap; }
header h1 { margin: 0; font-size: 20px; }
.langs { display: flex; gap: 4px; margin-left: auto; }
.langs button { padding: 4px 10px; border: 1px solid #475569; background: #334155; color: #fff; border-radius: 4px; cursor: pointer; }
.langs button.active { background: #3b82f6; }
main { max-width: 1100px; margin: 0 auto; padding: 16px; }
section { background: #fff; border-radius: 6px; padding: 16px; margin-bottom: 16px; box-shadow: 0 1px 3px rgba(0,0,0,0.08); }
h2 { margin-top: 0; font-size: 16px; }
.row { display: grid; grid-template-columns: 160px 220px 1fr; gap: 10px; align-items: center; margin-bottom: 6px; }
.row label { font-weight: 500; }
.row input, .row select { padding: 5px 8px; border: 1px solid #ccc; border-radius: 4px; font-size: 13px; }
.hint { color: #666; font-size: 12px; }
.actions { display: flex; gap: 8px; flex-wrap: wrap; margin-top: 10px; align-items: center; }
button { padding: 6px 14px; border: 1px solid #3b82f6; background: #3b82f6; color: #fff; border-radius: 4px; cursor: pointer; font-size: 13px; }
button:hover { background: #2563eb; }
textarea { width: 100%; min-height: 80px; padding: 6px; border: 1px solid #ccc; border-radius: 4px; font-family: monospace; font-size: 12px; }
#log { font-family: monospace; font-size: 12px; background: #f8f8f8; padding: 8px; border-radius: 4px; min-height: 60px; max-height: 220px; overflow: auto; white-space: pre-wrap; margin: 0; }
pre { background: #f8f8f8; padding: 8px; border-radius: 4px; overflow: auto; font-size: 12px; }
.dl-row { display: flex; gap: 8px; flex-wrap: wrap; }
.dl-row a { display: inline-block; padding: 5px 12px; background: #e0e7ff; color: #1e40af; text-decoration: none; border-radius: 4px; font-size: 13px; }
.dl-row a:hover { background: #c7d2fe; }
.dl-row a.primary { background: #3b82f6; color: #fff; }
.dl-row a.primary:hover { background: #2563eb; }
input[type=file] { font-size: 13px; }
.pack-row { margin: 8px 0; font-size: 13px; }
hr { border: none; border-top: 1px solid #eee; margin: 12px 0; }
</style>
</head>
<body>
<header>
  <h1>ULDS <span id="version">…</span></h1>
  <div class="langs">
    <button data-lang="ru">RU</button>
    <button data-lang="en">EN</button>
    <button data-lang="es">ES</button>
    <button data-lang="uk">UK</button>
  </div>
</header>

<main>
<section>
  <h2 data-i18n="sec_downloads">Скачать файлы проекта</h2>
  <div class="dl-row">
    <a href="/api/download/ulds.py" download>ulds.py</a>
    <a href="/api/download/ulds_gui.py" download>ulds_gui.py</a>
    <a href="/api/download/ulds_glass.py" download>ulds_glass.py</a>
    <a href="/api/download/make_ulds_docs.py" download>make_ulds_docs.py</a>
    <a href="/api/download/ULDS_Documentation.pdf" download>ULDS_Documentation.pdf</a>
    <a href="/api/download-all" class="primary" download data-i18n="btn_dl_all">Скачать всё (ZIP)</a>
  </div>
</section>

<section>
  <h2 data-i18n="sec_settings">Настройки</h2>
  <form id="settings">
    <div class="row"><label data-i18n="f_profile">Профиль</label>
      <select name="profile" id="f_profile"></select>
      <span class="hint" data-i18n="h_profile">…</span></div>
    <div class="row"><label data-i18n="f_page">Формат</label>
      <select name="page" id="f_page"></select>
      <span class="hint" data-i18n="h_page">…</span></div>
    <div class="row"><label data-i18n="f_dpi">DPI</label>
      <input name="dpi" id="f_dpi" value="600" type="number">
      <span class="hint" data-i18n="h_dpi">…</span></div>
    <div class="row"><label data-i18n="f_color">color_mode</label>
      <select name="color" id="f_color"><option value="mono">mono</option><option value="rgb">rgb</option></select>
      <span class="hint" data-i18n="h_color">…</span></div>
    <div class="row"><label data-i18n="f_bits">bits_per_cell</label>
      <select name="bits" id="f_bits"><option value="1">1</option><option value="2">2</option><option value="4" selected>4</option><option value="8">8</option></select>
      <span class="hint" data-i18n="h_bits">…</span></div>
    <div class="row"><label data-i18n="f_cell_px">cell_px</label>
      <input name="cell_px" id="f_cell_px" value="4" type="number">
      <span class="hint" data-i18n="h_cell_px">…</span></div>
    <div class="row"><label data-i18n="f_ecc">ECC</label>
      <select name="ecc" id="f_ecc"><option value="rs" selected>rs</option><option value="repetition">repetition</option><option value="none">none</option></select>
      <span class="hint" data-i18n="h_ecc">…</span></div>
    <div class="row"><label data-i18n="f_nsym">ECC nsym</label>
      <input name="nsym" id="f_nsym" value="16" type="number">
      <span class="hint" data-i18n="h_nsym">…</span></div>
    <div class="row"><label data-i18n="f_comp">Compression</label>
      <select name="compression" id="f_comp"><option value="zlib" selected>zlib</option><option value="none">none</option></select>
      <span class="hint" data-i18n="h_comp">…</span></div>
    <div class="row"><label data-i18n="f_outer">Outer ECC</label>
      <select name="outer" id="f_outer"><option value="crc" selected>crc</option><option value="repeat">repeat</option><option value="none">none</option></select>
      <span class="hint" data-i18n="h_outer">…</span></div>
    <div class="row"><label data-i18n="f_media">media</label>
      <select name="media" id="f_media"></select>
      <span class="hint" data-i18n="h_media">…</span></div>
    <div class="row"><label data-i18n="f_archive">Archive name</label>
      <input name="archive" id="f_archive" value="ARCHIVE">
      <span class="hint" data-i18n="h_archive">…</span></div>
    <div class="row"><label data-i18n="f_glass_profile">glass_profile</label>
      <select name="glass_profile" id="f_glass_profile"></select>
      <span class="hint" data-i18n="h_glass_profile">…</span></div>
  </form>
  <div class="actions"><button id="btn_selftest" data-i18n="btn_selftest">Selftest</button></div>
</section>

<section>
  <h2 data-i18n="sec_encode">Кодировать</h2>
  <input type="file" id="enc_files" multiple>
  <div class="pack-row"><label><input type="checkbox" id="enc_pack" checked> <span data-i18n="pack_label">Упаковать</span></label></div>
  <div class="actions">
    <select id="enc_format" style="padding:5px"><option value="pdf">PDF</option><option value="png">PNG (1 стр.)</option></select>
    <button id="btn_encode" data-i18n="btn_encode">Кодировать</button>
  </div>
  <hr>
  <textarea id="enc_text" data-i18n-placeholder="text_placeholder">Hello, ULDS!</textarea>
  <div class="actions"><button id="btn_enc_text" data-i18n="btn_enc_text">Кодировать текст</button></div>
</section>

<section>
  <h2 data-i18n="sec_decode">Декодировать</h2>
  <input type="file" id="dec_files" multiple>
  <div class="actions"><button id="btn_decode" data-i18n="btn_decode">Декодировать</button></div>
</section>

<section>
  <h2 data-i18n="sec_verify">Verify</h2>
  <input type="file" id="ver_files" multiple>
  <div class="actions"><button id="btn_verify" data-i18n="btn_verify">Проверить</button></div>
  <pre id="ver_result" style="display:none"></pre>
</section>

<section>
  <h2 data-i18n="sec_glass">Стекло 3D</h2>
  <input type="file" id="gl_files" multiple>
  <div class="actions"><button id="btn_glass_enc" data-i18n="btn_glass_enc">→ G-code</button></div>
  <hr>
  <input type="file" id="gl_dec_file" accept=".gcode,.nc,.npy">
  <div class="actions"><button id="btn_glass_dec" data-i18n="btn_glass_dec">← Декодировать</button></div>
</section>

<section>
  <h2 data-i18n="sec_log">Журнал</h2>
  <pre id="log"></pre>
</section>
</main>

<script>
const I18N = {
ru: {
  sec_downloads: 'Скачать файлы проекта', btn_dl_all: 'Скачать всё (ZIP)',
  sec_settings: 'Настройки', sec_encode: 'Кодировать', sec_decode: 'Декодировать',
  sec_verify: 'Verify', sec_glass: 'Стекло 3D', sec_log: 'Журнал',
  f_profile: 'Профиль', f_page: 'Формат', f_dpi: 'DPI', f_color: 'color_mode',
  f_bits: 'bits_per_cell', f_cell_px: 'cell_px', f_ecc: 'ECC', f_nsym: 'ECC nsym',
  f_comp: 'Compression', f_outer: 'Outer ECC', f_media: 'media', f_archive: 'Archive name',
  f_glass_profile: 'glass_profile',
  h_profile: 'Пресет параметров оборудования. Автозаполняет DPI/color/bits/cell_px/media/glass_profile. Выберите ближайший — потом правьте вручную.',
  h_page: 'Размер листа/заготовки: A3, A4, A5, Letter, Legal или Custom (W×H в мм).',
  h_dpi: 'Разрешение печати и скана. 600 — офисный лазерник; 2400/4800 — струйник; 1000+ — гравировка.',
  h_color: 'mono — только яркость (1 канал). rgb — 3 канала (×3 ёмкости). Нужен цветной принтер и сканер.',
  h_bits: 'Бит на ячейку (в rgb — на каждый канал): 1 → 2 уровня, 2 → 4, 4 → 16, 8 → 256.',
  h_cell_px: 'Размер ячейки в пикселях. 4 = усреднение 4×4 (устойчиво к шуму). 1-2 — компактнее, но капризнее.',
  h_ecc: 'Внутренняя коррекция ошибок: rs (Рид-Соломон, рекомендуется), repetition (×3), none.',
  h_nsym: 'Байт чётности RS на блок 255 Б: 16 ≈ 6% избытка, 32 ≈ 14%, 4-8 — слабее.',
  h_comp: 'Сжатие перед записью: zlib (текст/код 3-5×), none (для уже сжатых jpg/mp4/zip).',
  h_outer: 'Внешняя защита: crc (CRC32, дёшево), repeat (дубль потока ×2), none.',
  h_media: 'Носитель: paper / plastic / metal / wood / glass. Влияет на подсказки и подпись по краям. Для стекла: каждая пластина = одна страница архива.',
  h_archive: 'Имя архива: печатается по краям листа и входит в ID для сборки страниц.',
  h_glass_profile: 'Профиль стекла 3D. Синхронизируется с «Профиль» выше. Кнопки — в строке «Стекло 3D».',
  btn_selftest: 'Selftest', btn_encode: 'Кодировать', btn_decode: 'Декодировать',
  btn_verify: 'Проверить', btn_enc_text: 'Кодировать текст',
  btn_glass_enc: '→ G-code', btn_glass_dec: '← Декодировать',
  pack_label: 'Упаковать (сохранить имя)', text_placeholder: 'Введите текст для кодирования...',
  log_ready: 'Готов. Выбери файл и нажми кнопку.', log_ok: 'OK', log_err: 'Ошибка',
  log_no_file: 'Файл не выбран', log_selftest: 'Selftest',
},
en: {
  sec_downloads: 'Download project files', btn_dl_all: 'Download all (ZIP)',
  sec_settings: 'Settings', sec_encode: 'Encode', sec_decode: 'Decode',
  sec_verify: 'Verify', sec_glass: 'Glass 3D', sec_log: 'Log',
  f_profile: 'Profile', f_page: 'Format', f_dpi: 'DPI', f_color: 'color_mode',
  f_bits: 'bits_per_cell', f_cell_px: 'cell_px', f_ecc: 'ECC', f_nsym: 'ECC nsym',
  f_comp: 'Compression', f_outer: 'Outer ECC', f_media: 'media', f_archive: 'Archive name',
  f_glass_profile: 'glass_profile',
  h_profile: 'Device parameter preset. Auto-fills DPI/color/bits/cell_px/media/glass_profile. Pick the closest, then edit manually.',
  h_page: 'Sheet/blank size: A3, A4, A5, Letter, Legal or Custom (W×H in mm).',
  h_dpi: 'Print/scan resolution. 600 — office laser; 2400/4800 — inkjet; 1000+ — engraving.',
  h_color: 'mono — luminance only (1 channel). rgb — 3 channels (×3 capacity). Needs color printer and scanner.',
  h_bits: 'Bits per cell (in rgb — per channel): 1 → 2 levels, 2 → 4, 4 → 16, 8 → 256.',
  h_cell_px: 'Cell size in pixels. 4 = 4×4 averaging (noise-resistant). 1-2 — denser but fragile.',
  h_ecc: 'Inner error correction: rs (Reed–Solomon, recommended), repetition (×3), none.',
  h_nsym: 'RS parity bytes per 255 B block: 16 ≈ 6% overhead, 32 ≈ 14%, 4-8 — weaker.',
  h_comp: 'Pre-write compression: zlib (text/code 3-5×), none (for already compressed jpg/mp4/zip).',
  h_outer: 'Outer protection: crc (CRC32, cheap), repeat (stream duplicated ×2), none.',
  h_media: 'Media: paper / plastic / metal / wood / glass. Affects hints and margin caption. For glass: each plate = one archive page.',
  h_archive: 'Archive name: printed on margins and part of the page-assembly ID.',
  h_glass_profile: 'Glass 3D profile. Synced with the Profile above. Buttons — in the Glass 3D row.',
  btn_selftest: 'Selftest', btn_encode: 'Encode', btn_decode: 'Decode',
  btn_verify: 'Verify', btn_enc_text: 'Encode text',
  btn_glass_enc: '→ G-code', btn_glass_dec: '← Decode',
  pack_label: 'Pack (preserve filename)', text_placeholder: 'Enter text to encode...',
  log_ready: 'Ready. Choose file and press button.', log_ok: 'OK', log_err: 'Error',
  log_no_file: 'No file chosen', log_selftest: 'Selftest',
},
es: {
  sec_downloads: 'Descargar archivos del proyecto', btn_dl_all: 'Descargar todo (ZIP)',
  sec_settings: 'Configuración', sec_encode: 'Codificar', sec_decode: 'Decodificar',
  sec_verify: 'Verificar', sec_glass: 'Vidrio 3D', sec_log: 'Registro',
  f_profile: 'Perfil', f_page: 'Formato', f_dpi: 'DPI', f_color: 'color_mode',
  f_bits: 'bits_per_cell', f_cell_px: 'cell_px', f_ecc: 'ECC', f_nsym: 'ECC nsym',
  f_comp: 'Compresión', f_outer: 'Outer ECC', f_media: 'media', f_archive: 'Nombre archivo',
  f_glass_profile: 'glass_profile',
  h_profile: 'Preset de parámetros del equipo. Rellena DPI/color/bits/cell_px/media/glass_profile. Elija el más cercano y ajuste manualmente.',
  h_page: 'Tamaño de hoja/pieza: A3, A4, A5, Letter, Legal o Custom (W×H en mm).',
  h_dpi: 'Resolución de impresión/escaneo. 600 — láser de oficina; 2400/4800 — inyección de tinta; 1000+ — grabado.',
  h_color: 'mono — solo luminancia (1 canal). rgb — 3 canales (×3 capacidad). Necesita impresora y escáner a color.',
  h_bits: 'Bits por celda (en rgb — por canal): 1 → 2 niveles, 2 → 4, 4 → 16, 8 → 256.',
  h_cell_px: 'Tamaño de celda en píxeles. 4 = promedio 4×4 (resistente al ruido). 1-2 — más denso pero frágil.',
  h_ecc: 'Corrección interna: rs (Reed–Solomon, recomendado), repetition (×3), none.',
  h_nsym: 'Bytes de paridad RS por bloque de 255 B: 16 ≈ 6% de redundancia, 32 ≈ 14%, 4-8 — más débil.',
  h_comp: 'Compresión antes de escribir: zlib (texto/código 3-5×), none (ya comprimidos jpg/mp4/zip).',
  h_outer: 'Protección externa: crc (CRC32, económico), repeat (duplica el flujo ×2), none.',
  h_media: 'Medio: paper / plastic / metal / wood / glass. Influye en las pistas y en el pie de márgenes. Para vidrio: cada placa = una página del archivo.',
  h_archive: 'Nombre del archivo: se imprime en los márgenes y forma parte del ID de ensamblaje.',
  h_glass_profile: 'Perfil de vidrio 3D. Se sincroniza con «Perfil» arriba. Botones — en la fila «Vidrio 3D».',
  btn_selftest: 'Autotest', btn_encode: 'Codificar', btn_decode: 'Decodificar',
  btn_verify: 'Verificar', btn_enc_text: 'Codificar texto',
  btn_glass_enc: '→ G-code', btn_glass_dec: '← Decodificar',
  pack_label: 'Empaquetar (conservar nombre)', text_placeholder: 'Ingrese texto para codificar...',
  log_ready: 'Listo. Elija archivo y pulse botón.', log_ok: 'OK', log_err: 'Error',
  log_no_file: 'Sin archivo', log_selftest: 'Autotest',
},
uk: {
  sec_downloads: 'Завантажити файли проєкту', btn_dl_all: 'Завантажити все (ZIP)',
  sec_settings: 'Налаштування', sec_encode: 'Кодувати', sec_decode: 'Декодувати',
  sec_verify: 'Перевірити', sec_glass: 'Скло 3D', sec_log: 'Журнал',
  f_profile: 'Профіль', f_page: 'Формат', f_dpi: 'DPI', f_color: 'color_mode',
  f_bits: 'bits_per_cell', f_cell_px: 'cell_px', f_ecc: 'ECC', f_nsym: 'ECC nsym',
  f_comp: 'Стиснення', f_outer: 'Outer ECC', f_media: 'media', f_archive: 'Назва архіву',
  f_glass_profile: 'glass_profile',
  h_profile: 'Пресет параметрів обладнання. Автозаповнює DPI/color/bits/cell_px/media/glass_profile. Виберіть найближчий — потім правте вручну.',
  h_page: 'Розмір листа/заготовки: A3, A4, A5, Letter, Legal або Custom (W×H у мм).',
  h_dpi: 'Роздільна здатність друку й сканування. 600 — офісний лазерник; 2400/4800 — струминний; 1000+ — гравіювання.',
  h_color: 'mono — лише яскравість (1 канал). rgb — 3 канали (×3 ємності). Потрібен кольоровий принтер і сканер.',
  h_bits: 'Біт на ячейку (в rgb — на кожен канал): 1 → 2 рівні, 2 → 4, 4 → 16, 8 → 256.',
  h_cell_px: 'Розмір ячейки в пікселях. 4 = усереднення 4×4 (стійко до шуму). 1-2 — компактніше, але капризніше.',
  h_ecc: 'Внутрішня корекція помилок: rs (Рід-Соломон, рекомендовано), repetition (×3), none.',
  h_nsym: 'Байт парності RS на блок 255 Б: 16 ≈ 6% надлишку, 32 ≈ 14%, 4-8 — слабше.',
  h_comp: 'Стиснення перед записом: zlib (текст/код 3-5×), none (для вже стиснених jpg/mp4/zip).',
  h_outer: 'Зовнішній захист: crc (CRC32, дешево), repeat (дублює потік ×2), none.',
  h_media: 'Носій: paper / plastic / metal / wood / glass. Впливає на підказки та підпис по краях. Для скла: кожна пластина = одна сторінка архіву.',
  h_archive: 'Назва архіву: друкується по краях і входить в ID для складання сторінок.',
  h_glass_profile: 'Профіль скла 3D. Синхронізується з «Профіль» вище. Кнопки — в рядку «Скло 3D».',
  btn_selftest: 'Автотест', btn_encode: 'Кодувати', btn_decode: 'Декодувати',
  btn_verify: 'Перевірити', btn_enc_text: 'Кодувати текст',
  btn_glass_enc: '→ G-code', btn_glass_dec: '← Декодувати',
  pack_label: 'Пакувати (зберегти ім\'я)', text_placeholder: 'Введіть текст для кодування...',
  log_ready: 'Готово. Виберіть файл і натисніть кнопку.', log_ok: 'OK', log_err: 'Помилка',
  log_no_file: 'Файл не вибрано', log_selftest: 'Автотест',
},
};

let LANG = localStorage.getItem('ulds_lang') || 'ru';
let PROFILES = {}, PAPER_SIZES = {};

function T(k) { return (I18N[LANG] && I18N[LANG][k]) || I18N.en[k] || k; }

function setLang(lang) {
  LANG = lang; localStorage.setItem('ulds_lang', lang);
  document.documentElement.lang = lang;
  document.querySelectorAll('[data-i18n]').forEach(el => {
    const t = T(el.dataset.i18n); if (t) el.textContent = t;
  });
  document.querySelectorAll('[data-i18n-placeholder]').forEach(el => {
    const t = T(el.dataset.i18nPlaceholder); if (t) el.placeholder = t;
  });
  document.querySelectorAll('.langs button').forEach(b =>
    b.classList.toggle('active', b.dataset.lang === lang));
  log(T('log_ready'));
}

function log(msg, type) {
  const el = document.getElementById('log');
  const ts = new Date().toLocaleTimeString();
  const prefix = type === 'ok' ? '✓ ' : type === 'err' ? '✗ ' : '';
  el.textContent += `[${ts}] ${prefix}${msg}\n`;
  el.scrollTop = el.scrollHeight;
}

function applyProfile(name) {
  const pr = PROFILES[name]; if (!pr) return;
  document.getElementById('f_dpi').value = pr.dpi;
  document.getElementById('f_color').value = pr.color;
  document.getElementById('f_bits').value = pr.bits;
  document.getElementById('f_cell_px').value = pr.cell_px;
  document.getElementById('f_media').value = pr.media || 'paper';
  if (pr.glass_profile) document.getElementById('f_glass_profile').value = pr.glass_profile;
}

async function loadProfiles() {
  const r = await fetch('/api/profiles'); const d = await r.json();
  PROFILES = d.profiles; PAPER_SIZES = d.paper_sizes;
  document.getElementById('version').textContent = 'v' + d.version;
  const sel = document.getElementById('f_profile'); sel.innerHTML = '';
  Object.keys(PROFILES).forEach(n => {
    const o = document.createElement('option'); o.value = n; o.textContent = n; sel.appendChild(o);
  });
  const ps = document.getElementById('f_page'); ps.innerHTML = '';
  Object.keys(PAPER_SIZES).forEach(n => {
    const o = document.createElement('option'); o.value = n; o.textContent = n;
    if (n === 'A4') o.selected = true; ps.appendChild(o);
  });
  const ms = document.getElementById('f_media'); ms.innerHTML = '';
  (d.media || ['paper','plastic','metal','wood','glass']).forEach(m => {
    const o = document.createElement('option'); o.value = m; o.textContent = m; ms.appendChild(o);
  });
  const gs = document.getElementById('f_glass_profile'); gs.innerHTML = '';
  (d.glass_profiles || []).forEach(g => {
    const o = document.createElement('option'); o.value = g; o.textContent = g; gs.appendChild(o);
  });
}

function buildFormData(extra) {
  const fd = new FormData(document.getElementById('settings'));
  if (extra) for (const [k, v] of Object.entries(extra)) fd.append(k, v);
  return fd;
}

async function postForm(url, fd) {
  const r = await fetch(url, { method: 'POST', body: fd });
  if (!r.ok) {
    let msg = r.statusText || ('HTTP ' + r.status);
    try { const j = await r.json(); msg = j.error || msg; } catch {}
    throw new Error(msg);
  }
  return r;
}

function downloadBlob(blob, filename) {
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url; a.download = filename; document.body.appendChild(a);
  a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 5000);
}

function nameFromCD(r, def) {
  const cd = r.headers.get('Content-Disposition') || '';
  const m = cd.match(/filename\*?=(?:UTF-8'')?"?([^";]+)"?/i);
  return m ? decodeURIComponent(m[1]) : def;
}

async function doSelftest() {
  try {
    log(T('log_selftest') + '...');
    const r = await postForm('/api/selftest', buildFormData());
    const d = await r.json();
    log(`${T('log_selftest')}: ${d.pages} pages, ${d.config}`, 'ok');
  } catch (e) { log(T('log_err') + ': ' + e.message, 'err'); }
}

async function doEncode() {
  const files = document.getElementById('enc_files').files;
  if (!files.length) { log(T('log_no_file'), 'err'); return; }
  try {
    log('Encoding ' + files.length + ' file(s)...');
    const fd = buildFormData();
    for (const f of files) fd.append('files', f);
    fd.append('pack', document.getElementById('enc_pack').checked ? 'true' : 'false');
    fd.append('format', document.getElementById('enc_format').value);
    const r = await postForm('/api/encode', fd);
    const fname = nameFromCD(r, 'ulds.pdf');
    downloadBlob(await r.blob(), fname);
    log(T('log_ok') + ': ' + fname, 'ok');
  } catch (e) { log(T('log_err') + ': ' + e.message, 'err'); }
}

async function doEncodeText() {
  const text = document.getElementById('enc_text').value;
  if (!text) { log(T('log_no_file'), 'err'); return; }
  try {
    const blob = new Blob([text], { type: 'text/plain' });
    const file = new File([blob], 'text.txt');
    const fd = buildFormData();
    fd.append('files', file); fd.append('pack', 'true');
    fd.append('format', document.getElementById('enc_format').value);
    const r = await postForm('/api/encode', fd);
    const fname = nameFromCD(r, 'ulds.pdf');
    downloadBlob(await r.blob(), fname);
    log(T('log_ok') + ': ' + fname, 'ok');
  } catch (e) { log(T('log_err') + ': ' + e.message, 'err'); }
}

async function doDecode() {
  const files = document.getElementById('dec_files').files;
  if (!files.length) { log(T('log_no_file'), 'err'); return; }
  try {
    log('Decoding ' + files.length + ' file(s)...');
    const fd = buildFormData();
    for (const f of files) fd.append('files', f);
    const r = await postForm('/api/decode', fd);
    const fname = nameFromCD(r, 'restored.bin');
    downloadBlob(await r.blob(), fname);
    log(T('log_ok') + ': ' + fname, 'ok');
  } catch (e) { log(T('log_err') + ': ' + e.message, 'err'); }
}

async function doVerify() {
  const files = document.getElementById('ver_files').files;
  if (!files.length) { log(T('log_no_file'), 'err'); return; }
  try {
    const fd = buildFormData();
    for (const f of files) fd.append('files', f);
    const r = await postForm('/api/verify', fd);
    const d = await r.json();
    const el = document.getElementById('ver_result');
    el.style.display = 'block';
    el.textContent = JSON.stringify(d.report, null, 2);
    log(d.report.summary, 'ok');
  } catch (e) { log(T('log_err') + ': ' + e.message, 'err'); }
}

async function doGlassEnc() {
  const files = document.getElementById('gl_files').files;
  if (!files.length) { log(T('log_no_file'), 'err'); return; }
  try {
    log('Encoding to G-code...');
    const fd = buildFormData();
    for (const f of files) fd.append('files', f);
    fd.append('pack', 'true');
    const r = await postForm('/api/glass/encode', fd);
    const fname = nameFromCD(r, 'ulds.gcode');
    const cap = r.headers.get('X-Capacity-GB');
    downloadBlob(await r.blob(), fname);
    log(T('log_ok') + ': ' + fname + (cap ? ` (capacity ${cap} GB)` : ''), 'ok');
  } catch (e) { log(T('log_err') + ': ' + e.message, 'err'); }
}

async function doGlassDec() {
  const f = document.getElementById('gl_dec_file').files[0];
  if (!f) { log(T('log_no_file'), 'err'); return; }
  try {
    log('Decoding glass...');
    const fd = buildFormData(); fd.append('file', f);
    const r = await postForm('/api/glass/decode', fd);
    const fname = nameFromCD(r, 'restored.bin');
    downloadBlob(await r.blob(), fname);
    log(T('log_ok') + ': ' + fname, 'ok');
  } catch (e) { log(T('log_err') + ': ' + e.message, 'err'); }
}

document.addEventListener('DOMContentLoaded', async () => {
  await loadProfiles();
  document.querySelectorAll('.langs button').forEach(b =>
    b.addEventListener('click', () => setLang(b.dataset.lang)));
  document.getElementById('f_profile').addEventListener('change', e => applyProfile(e.target.value));
  document.getElementById('btn_selftest').addEventListener('click', doSelftest);
  document.getElementById('btn_encode').addEventListener('click', doEncode);
  document.getElementById('btn_enc_text').addEventListener('click', doEncodeText);
  document.getElementById('btn_decode').addEventListener('click', doDecode);
  document.getElementById('btn_verify').addEventListener('click', doVerify);
  document.getElementById('btn_glass_enc').addEventListener('click', doGlassEnc);
  document.getElementById('btn_glass_dec').addEventListener('click', doGlassDec);
  setLang(LANG);
});
</script>
</body>
</html>
"""

if __name__ == '__main__':
    port = int(os.environ.get('PORT', 5000))
    print(f"ULDS Web Server: http://localhost:{port}")
    app.run(host='0.0.0.0', port=port, debug=False)
