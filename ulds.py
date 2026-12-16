#!/usr/bin/env python3
"""ULDS v4.2 — Universal Long Data Sheet (paper / plastic / metal / wood / glass 3D)"""
import argparse, sys, os, zlib, struct, hashlib, zipfile, io
from dataclasses import dataclass
import numpy as np
from PIL import Image, ImageDraw, ImageFont
try: import reedsolo; HAS_RS = True
except ImportError: HAS_RS = False
try:
    import ulds_glass
    HAS_GLASS = True
except ImportError:
    HAS_GLASS = False

VERSION = "4.2"; MAGIC = b"ULDS"
HDR_FMT = ">4sBBH8sIIQIQII16s"; HDR_SIZE = struct.calcsize(HDR_FMT)
F_COMP, F_REPEAT, F_CRC, F_PERIODIC = 0x01, 0x02, 0x04, 0x08
CMAGIC = b"UFILE1\x00"

PAPER_SIZES = {"A3": (297.0, 420.0), "A4": (210.0, 297.0), "A5": (148.0, 210.0),
               "Letter": (215.9, 279.4), "Legal": (215.9, 355.6)}
MEDIA_CHOICES = ["paper", "plastic", "metal", "wood", "glass"]
PROFILES = {
    "Laser 600 (лазерник)":               dict(dpi=600,  color="mono", bits=4, cell_px=4, media="paper"),
    "Inkjet 2400 color":                  dict(dpi=2400, color="rgb",  bits=2, cell_px=4, media="paper"),
    "Inkjet 4800 color":                  dict(dpi=4800, color="rgb",  bits=2, cell_px=4, media="paper"),
    "Engraver metal 1000":                dict(dpi=1000, color="mono", bits=4, cell_px=4, media="metal"),
    "Engraver wood 600":                  dict(dpi=600,  color="mono", bits=2, cell_px=6, media="wood"),
    "Glass single-layer 1200":            dict(dpi=1200, color="mono", bits=4, cell_px=4, media="glass"),
    "Glass 3D Silica (301 слоёв, ~4.8 ТБ)": dict(dpi=1200, color="mono", bits=1, cell_px=1, media="glass", glass_profile="silica"),
    "Glass 3D 40µm (50 слоёв, ~47 МБ)":     dict(dpi=1200, color="mono", bits=1, cell_px=1, media="glass", glass_profile="accessible-40um"),
    "Glass 3D 10µm (200 слоёв, ~3 ГБ)":     dict(dpi=1200, color="mono", bits=1, cell_px=1, media="glass", glass_profile="accessible-10um"),
    "Glass 3D 4µm (500 слоёв, ~47 ГБ)":     dict(dpi=1200, color="mono", bits=1, cell_px=1, media="glass", glass_profile="accessible-4um"),
}

@dataclass
class Config:
    dpi: int = 600; margin_mm: float = 15.0; fiducial_mm: float = 5.0
    bits_per_cell: int = 4; cell_px: int = 4
    ecc_mode: str = "rs"; ecc_nsym: int = 16
    compression: str = "zlib"; outer_ecc: str = "crc"
    color_mode: str = "mono"
    page_preset: str = "A4"; page_w_mm: float = 210.0; page_h_mm: float = 297.0
    media: str = "paper"; printer: str = "laser"
    archive_name: str = "ARCHIVE"
    def mm_to_px(self, mm): return round(mm/25.4*self.dpi)
    def page_size_px(self): return (self.mm_to_px(self.page_w_mm), self.mm_to_px(self.page_h_mm))
    def data_area_px(self):
        w,h = self.page_size_px(); m = self.mm_to_px(self.margin_mm)
        return (m,m,w-m,h-m)
    def grid_size(self):
        x0,y0,x1,y1 = self.data_area_px()
        return ((x1-x0)//self.cell_px, (y1-y0)//self.cell_px)
    @property
    def levels(self): return 1 << self.bits_per_cell
    @property
    def channels(self): return 3 if self.color_mode == "rgb" else 1
    def summary(self):
        return (f"{self.page_preset} {self.page_w_mm:.1f}x{self.page_h_mm:.1f}mm "
                f"dpi={self.dpi} bits={self.bits_per_cell} cell={self.cell_px} "
                f"color={self.color_mode} media={self.media} ecc={self.ecc_mode} "
                f"comp={self.compression} outer={self.outer_ecc}")

def _rs_enc(d, nsym):
    if not HAS_RS: raise RuntimeError("pip install reedsolo")
    k = 255-nsym; r = reedsolo.RSCodec(nsym)
    pad = (k - len(d)%k) % k; p = d + bytes(pad); o = bytearray()
    for i in range(0, len(p), k): o.extend(r.encode(p[i:i+k]))
    return bytes(o)

def _rs_dec(d, nsym):
    if not HAS_RS: raise RuntimeError("pip install reedsolo")
    bs = 255; r = reedsolo.RSCodec(nsym); n = (len(d)//bs)*bs; d = d[:n]
    o = bytearray(); ok = 0
    for i in range(0, n, bs):
        try:
            dec, _, _ = r.decode(d[i:i+bs]); o.extend(dec); ok += 1
        except Exception:
            break
    if ok == 0: raise ValueError("RS: ни один блок не декодирован")
    return bytes(o)

def apply_ecc(d, cfg):
    if cfg.ecc_mode == "none": return d
    if cfg.ecc_mode == "repetition":
        o = bytearray()
        for b in d: o.extend([b,b,b])
        return bytes(o)
    if cfg.ecc_mode == "rs": return _rs_enc(d, cfg.ecc_nsym)
    raise ValueError(cfg.ecc_mode)

def remove_ecc(e, cfg):
    if cfg.ecc_mode == "none": return e
    if cfg.ecc_mode == "repetition":
        n = (len(e)//3)*3; e = e[:n]; o = bytearray()
        for i in range(0, n, 3):
            a,b,c = e[i],e[i+1],e[i+2]
            o.append(a if (a==b or a==c) else b)
        return bytes(o)
    if cfg.ecc_mode == "rs": return _rs_dec(e, cfg.ecc_nsym)
    raise ValueError(cfg.ecc_mode)

def bytes_to_cells(d, cfg):
    bits = np.unpackbits(np.frombuffer(d, np.uint8))
    ch = cfg.channels; bpc = cfg.bits_per_cell; total = ch * bpc
    nc = (len(bits) + total - 1) // total
    pad = nc * total - len(bits)
    if pad: bits = np.concatenate([bits, np.zeros(pad, np.uint8)])
    b2 = bits.reshape(nc, total)
    w = (1 << np.arange(bpc-1, -1, -1, dtype=np.uint32)).astype(np.uint32)
    out = np.zeros((nc, ch), np.uint8)
    for i in range(ch):
        out[:, i] = (b2[:, i*bpc:(i+1)*bpc].astype(np.uint32) * w).sum(1).astype(np.uint8)
    return out.reshape(-1) if ch == 1 else out

def cells_to_bytes(v, cfg):
    ch = cfg.channels; bpc = cfg.bits_per_cell
    v = np.asarray(v)
    if ch == 1: v = v.reshape(-1, 1)
    n = v.shape[0]
    b2 = np.zeros((n, ch * bpc), np.uint8)
    for i in range(bpc):
        for c in range(ch):
            b2[:, c*bpc + (bpc-1-i)] = ((v[:, c] >> i) & 1).astype(np.uint8)
    nb = (n * ch * bpc) // 8
    return np.packbits(b2.flatten()[:nb*8]).tobytes()

def build_header(aid, page, total, off, csz, torig, tcomp, crc, sha, flags):
    return struct.pack(HDR_FMT, MAGIC, 3, 3, flags, aid, page, total,
                       off, csz, torig, tcomp, crc, sha[:16])

def parse_header(buf):
    if len(buf) < HDR_SIZE: raise ValueError("hdr short")
    f = struct.unpack(HDR_FMT, buf[:HDR_SIZE])
    if f[0] != MAGIC: raise ValueError(f"bad magic {f[0]!r}")
    return dict(ver=(f[1],f[2]), flags=f[3], archive_id=f[4], page=f[5], total=f[6],
                chunk_off=f[7], chunk_sz=f[8], total_orig=f[9], total_comp=f[10],
                crc=f[11], comp_sha=f[12])

def _calc_page_payload_capacity(cfg):
    cols, rows = cfg.grid_size()
    if rows < 2 or cols < 2: return 0
    enc = ((rows-1)*cols*cfg.channels*cfg.bits_per_cell)//8
    inner = enc//2 if cfg.outer_ecc == "repeat" else enc
    if cfg.ecc_mode == "none": payload = inner
    elif cfg.ecc_mode == "repetition": payload = inner//3
    elif cfg.ecc_mode == "rs":
        k = 255-cfg.ecc_nsym; payload = (inner//255)*k
    else: raise ValueError(cfg.ecc_mode)
    return max(0, payload - HDR_SIZE - 8)

def _font(sz):
    for n in ("arial.ttf","DejaVuSans.ttf","/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"):
        try: return ImageFont.truetype(n, sz)
        except: pass
    return ImageFont.load_default()

def render_page(grid, cols, rows, cfg):
    pw, ph = cfg.page_size_px(); m = cfg.mm_to_px(cfg.margin_mm); f = cfg.mm_to_px(cfg.fiducial_mm)
    cp = cfg.cell_px; ml = cfg.levels - 1; ch = cfg.channels
    arr = np.full((ph, pw, 3), 255, np.uint8) if ch == 3 else np.full((ph, pw), 255, np.uint8)
    for fx, fy in [(m-f,m-f),(pw-m,m-f),(m-f,ph-m),(pw-m,ph-m)]:
        arr[fy:fy+f, fx:fx+f] = 0
    if ch == 3:
        g3 = np.round(grid.reshape(rows, cols, 3) * (255.0/ml)).astype(np.uint8) if ml>0 else np.full((rows,cols,3),255,np.uint8)
        arr[m:m+rows*cp, m:m+cols*cp] = np.kron(g3, np.ones((cp, cp, 1), np.uint8))
        img = Image.fromarray(arr, "RGB")
    else:
        g2 = grid.reshape(rows, cols)
        gray = np.round(g2*(255.0/ml)).astype(np.uint8) if ml>0 else np.full_like(g2,255)
        arr[m:m+rows*cp, m:m+cols*cp] = np.kron(gray, np.ones((cp, cp), np.uint8))
        img = Image.fromarray(arr, "L")
    d = ImageDraw.Draw(img)
    fm = _font(int(cfg.mm_to_px(2.5))); fs = _font(int(cfg.mm_to_px(1.8)))
    for y in (int(cfg.mm_to_px(2.5)), ph - int(cfg.mm_to_px(2.5))):
        for cx in (pw//4, 3*pw//4):
            d.text((cx, y), cfg.archive_name, fill=0, font=fm, anchor="mm")
    d.text((pw//2, ph - int(cfg.mm_to_px(1.0))),
           f"ULDS {VERSION} | {cfg.summary()}", fill=0, font=fs, anchor="mm")
    return img

def detect_period(data):
    n = len(data)
    if n < 16: return None
    for p in range(1, min(n//2, 4096) + 1):
        if n % p: continue
        if data[:p] != data[p:2*p]: continue
        if data[:p] * (n//p) == data: return p, n//p
    return None

def encode_chunk_to_image(aid, page, total, off, chunk, torig, tcomp, sha, per_flag, cfg):
    flags = 0
    if cfg.compression == "zlib": flags |= F_COMP
    if cfg.outer_ecc == "repeat": flags |= F_REPEAT
    if cfg.outer_ecc in ("crc", "repeat"): flags |= F_CRC
    if per_flag: flags |= F_PERIODIC
    crc = zlib.crc32(chunk) & 0xffffffff
    hdr = build_header(aid, page, total, off, len(chunk), torig, tcomp, crc, sha, flags)
    ecc = apply_ecc(hdr + chunk, cfg)
    if cfg.outer_ecc == "repeat": ecc = ecc + ecc
    cells = bytes_to_cells(ecc, cfg)
    cols, rows = cfg.grid_size(); dr = rows - 1; nc = len(cells)
    if nc > dr * cols: raise ValueError(f"too full {nc}>{dr*cols}")
    full = np.full((rows*cols, cfg.channels), cfg.levels - 1, np.uint8)
    cal = np.arange(cols, dtype=np.uint8) % cfg.levels
    full[:cols, :] = cal[:, None]
    if cfg.channels == 3: full[cols:cols+nc] = cells
    else: full[cols:cols+nc, 0] = cells
    return render_page(full.reshape(-1) if cfg.channels == 1 else full, cols, rows, cfg)

def encode_archive(data, cfg):
    aid = hashlib.sha256(cfg.archive_name.encode()).digest()[:8]
    torig = len(data); per = detect_period(data)
    body = struct.pack(">HI", per[0], per[1]) + data[:per[0]] if per else data
    comp = zlib.compress(body, 9) if cfg.compression == "zlib" else body
    tcomp = len(comp); sha = hashlib.sha256(comp).digest()
    cap = _calc_page_payload_capacity(cfg)
    if cap <= 0: raise ValueError("пустая ёмкость")
    chunks = []; off = 0
    while off < tcomp or not chunks:
        size = min(cap, max(1, tcomp - off))
        while True:
            try:
                encode_chunk_to_image(aid, 1, 1, off, comp[off:off+size], torig, tcomp, sha, bool(per), cfg); break
            except ValueError:
                if size <= 1: raise
                size = max(1, int(size * 0.9))
        chunks.append((off, comp[off:off+size])); off += size
    tot = len(chunks)
    return [encode_chunk_to_image(aid, i, tot, o, c, torig, tcomp, sha, bool(per), cfg)
            for i, (o, c) in enumerate(chunks, 1)]

def _find_fids(arr, cfg):
    if arr.ndim == 3: arr = arr.mean(axis=2)
    ph, pw = arr.shape
    m = cfg.mm_to_px(cfg.margin_mm); f = cfg.mm_to_px(cfg.fiducial_mm)
    tol = cfg.mm_to_px(2)
    s, e = max(0, m-f-tol), m+tol
    def c(r, ox, oy, use_x, use_y):
        bl = r < 128
        if not bl.any(): return None
        ys, xs = np.where(bl)
        cx = (float(xs.min()) + f/2) if use_x == 'min' else (float(xs.max()) - f/2 + 1)
        cy = (float(ys.min()) + f/2) if use_y == 'min' else (float(ys.max()) - f/2 + 1)
        return (ox + cx, oy + cy)
    tl = c(arr[s:e, s:e], s, s, 'min', 'min')
    tr = c(arr[s:e, pw-e:pw-s], pw-e, s, 'max', 'min')
    bl = c(arr[ph-e:ph-s, s:e], s, ph-e, 'min', 'max')
    br = c(arr[ph-e:ph-s, pw-e:pw-s], pw-e, ph-e, 'max', 'max')
    return [tl, tr, bl, br]

def _warp(img, cfg):
    target = "RGB" if cfg.color_mode == "rgb" else "L"
    im2 = img.convert(target); arr = np.array(im2)
    fids = _find_fids(arr if arr.ndim == 2 else arr.mean(axis=2), cfg)
    if any(f is None for f in fids): raise ValueError("fiducials not found")
    pw, ph = cfg.page_size_px(); m = cfg.mm_to_px(cfg.margin_mm); f = cfg.mm_to_px(cfg.fiducial_mm)
    canon = [(m-f/2,m-f/2),(pw-m+f/2,m-f/2),(m-f/2,ph-m+f/2),(pw-m+f/2,ph-m+f/2)]
    M, B = [], []
    for (x, y), (u, v) in zip(canon, fids):
        M.append([x,y,1,0,0,0,-x*u,-y*u]); B.append(u)
        M.append([0,0,0,x,y,1,-x*v,-y*v]); B.append(v)
    co = np.linalg.solve(np.array(M, float), np.array(B, float))
    return np.array(im2.transform((pw, ph), Image.PERSPECTIVE, tuple(co), Image.BILINEAR))

def sample_cells(arr, cfg):
    cols, rows = cfg.grid_size(); x0, y0, _, _ = cfg.data_area_px()
    cp = cfg.cell_px; lv = cfg.levels; ch = cfg.channels
    def smp(r, c):
        cy, cx = y0 + r*cp, x0 + c*cp
        block = arr[cy:cy+cp, cx:cx+cp]
        return block.mean(axis=(0, 1)) if ch == 3 else float(block.mean())
    cal = {}
    for c in range(cols): cal.setdefault(c % lv, []).append(smp(0, c))
    curves = []
    for k in range(ch):
        pairs = []
        for lv_, vals in cal.items():
            mean = float(np.mean([v[k] for v in vals])) if ch == 3 else float(np.mean(vals))
            pairs.append((lv_, mean))
        pairs.sort(key=lambda kv: kv[1])
        g = np.array([v for _, v in pairs]); L = np.array([k_ for k_, _ in pairs])
        curves.append((g, L))
    def look(v):
        if ch == 3:
            return [int(curves[k][1][np.argmin(np.abs(curves[k][0] - v[k]))]) for k in range(3)]
        g, L = curves[0]; return int(L[np.argmin(np.abs(g - v))])
    dr = rows - 1; out = np.empty((dr*cols, ch), np.uint8)
    for r in range(dr):
        for c in range(cols):
            v = smp(r+1, c)
            out[r*cols+c] = look(v) if ch == 3 else [look(v)]
    return out

def decode_page(img, cfg):
    warr = _warp(img, cfg)
    cells = sample_cells(warr, cfg)
    enc = cells_to_bytes(cells, cfg)
    print("DBG enc[:8]:", enc[:8].hex(), "cells min/max/mean:",
          int(cells.min()), int(cells.max()), round(float(cells.mean()), 2))
    for try_rep in (False, True):
        buf = enc[:len(enc)//2] if try_rep else enc
        try:
            pl = remove_ecc(buf, cfg)
            print("DBG try_rep", try_rep, "pl[:8] hex:", pl[:8].hex(), "len:", len(pl))
            hdr = parse_header(pl)
            print("DBG hdr flags:", hdr["flags"], "chunk_sz:", hdr["chunk_sz"], "crc:", hdr["crc"])
            if bool(hdr["flags"] & F_REPEAT) != try_rep:
                print("DBG F_REPEAT mismatch"); continue
            chunk = pl[HDR_SIZE:HDR_SIZE+hdr["chunk_sz"]]
            if len(chunk) != hdr["chunk_sz"]:
                print("DBG chunk size mismatch:", len(chunk), hdr["chunk_sz"]); continue
            if (hdr["flags"] & F_CRC) and (zlib.crc32(chunk) & 0xffffffff) != hdr["crc"]:
                print("DBG crc mismatch"); continue
            return [(hdr, chunk)]
        except Exception as e:
            print("DBG err try_rep", try_rep, type(e).__name__, e); continue
    return []

def decode_archive(images, cfg, verbose=False):
    pages = {}; diag = []
    for i, img in enumerate(images):
        try:
            c = decode_page(img, cfg)
            if not c: diag.append((i, "fail")); continue
            hdr, chunk = c[0]; pages[hdr["page"]] = (hdr, chunk)
            diag.append((i, f"p{hdr['page']}"))
        except Exception as e: diag.append((i, f"err:{e}"))
    if not pages: raise ValueError(f"ни одна страница не декодирована ({diag[:2]})")
    h0 = next(iter(pages.values()))[0]; exp = h0["total"]
    miss = [p for p in range(1, exp+1) if p not in pages]
    if miss: raise ValueError(f"нет страниц: {miss}")
    comp = b"".join(pages[p][1] for p in range(1, exp+1))
    if hashlib.sha256(comp).digest()[:16] != h0["comp_sha"] and verbose: print("WARN: sha mismatch")
    body = zlib.decompress(comp) if (h0["flags"] & F_COMP) else comp
    if h0["flags"] & F_PERIODIC:
        p, cnt = struct.unpack(">HI", body[:6]); body = body[6:6+p] * cnt
    if len(body) != h0["total_orig"]: raise ValueError(f"size {len(body)} vs {h0['total_orig']}")
    return body, diag

def verify_images(images, cfg):
    rep = {"pages": [], "ok": False, "summary": ""}
    for i, img in enumerate(images):
        try:
            c = decode_page(img, cfg)
            rep["pages"].append({"idx": i, "ok": bool(c), "page_num": c[0][0]["page"] if c else None})
        except Exception as e: rep["pages"].append({"idx": i, "ok": False, "err": str(e)})
    ok = sum(1 for p in rep["pages"] if p.get("ok"))
    rep["ok"] = ok == len(images) and ok > 0
    rep["summary"] = f"{ok}/{len(images)} страниц OK"
    return rep

def selftest(cfg, size=4096):
    data = os.urandom(size); imgs = encode_archive(data, cfg)
    out, _ = decode_archive(imgs, cfg); assert out == data
    return len(imgs)

def pack_one(path, data):
    nb = os.path.basename(path).encode("utf-8")
    return CMAGIC + struct.pack(">I", len(nb)) + nb + data

def pack_paths(paths):
    if len(paths) == 1 and os.path.isfile(paths[0]):
        return pack_one(paths[0], open(paths[0], "rb").read())
    bio = io.BytesIO()
    with zipfile.ZipFile(bio, "w", zipfile.ZIP_STORED) as z:
        for p in paths:
            if os.path.isdir(p):
                base = os.path.dirname(p.rstrip("/\\"))
                for root, _, files in os.walk(p):
                    for fn in files:
                        fp = os.path.join(root, fn)
                        z.write(fp, os.path.relpath(fp, base))
            else: z.write(p, os.path.basename(p))
    return bio.getvalue()

def unpack_data(data):
    if data.startswith(CMAGIC) and len(data) >= 11:
        n = struct.unpack(">I", data[7:11])[0]
        name = data[11:11+n].decode("utf-8", "replace")
        return "single", name, data[11+n:]
    if data[:4] == b"PK\x03\x04": return "zip", "archive.zip", data
    return "raw", "restored.bin", data

# ===== GLASS 3D =====
def _glass_cfg(name):
    return ulds_glass.get_profile(name)

def encode_to_glass(data, cfg, gcfg, gcode_path):
    if not HAS_GLASS: raise RuntimeError("ulds_glass.py не найден")
    aid = hashlib.sha256(cfg.archive_name.encode()).digest()[:8]
    torig = len(data); per = detect_period(data)
    body = struct.pack(">HI", per[0], per[1]) + data[:per[0]] if per else data
    comp = zlib.compress(body, 9) if cfg.compression == "zlib" else body
    tcomp = len(comp); sha = hashlib.sha256(comp).digest(); flags = 0
    if cfg.compression == "zlib": flags |= F_COMP
    if per: flags |= F_PERIODIC
    if cfg.outer_ecc in ("crc", "repeat"): flags |= F_CRC
    if cfg.outer_ecc == "repeat": flags |= F_REPEAT
    crc = zlib.crc32(comp) & 0xffffffff
    hdr = build_header(aid, 1, 1, 0, tcomp, torig, tcomp, crc, sha, flags)
    ecc = apply_ecc(hdr + comp, cfg)
    if cfg.outer_ecc == "repeat": ecc = ecc + ecc
    layers = ulds_glass.encode_glass_3d(ecc, gcfg)
    ulds_glass.export_gcode(layers, gcfg, gcode_path)
    est = ulds_glass.estimate_capacity(gcfg)
    return {"layers": layers.shape, "capacity_gb": est["raw_gb"], "payload": len(ecc)}

def decode_from_glass(gcode_path, cfg, gcfg, npy_path=None):
    if not HAS_GLASS: raise RuntimeError("ulds_glass.py не найден")
    layers = np.load(npy_path) if npy_path else ulds_glass.parse_gcode(gcode_path, gcfg)
    enc = ulds_glass.decode_glass_3d(layers, gcfg)
    order = (cfg.outer_ecc == "repeat", cfg.outer_ecc != "repeat")
    for tr in order:
        buf = enc[:len(enc) // 2] if tr else enc
        try:
            pl = remove_ecc(buf, cfg); h = parse_header(pl)
            if bool(h["flags"] & F_REPEAT) != tr: continue
            ch = pl[HDR_SIZE:HDR_SIZE + h["chunk_sz"]]
            if len(ch) != h["chunk_sz"]: continue
            if (h["flags"] & F_CRC) and (zlib.crc32(ch) & 0xffffffff) != h["crc"]: continue
            b = zlib.decompress(ch) if (h["flags"] & F_COMP) else ch
            if h["flags"] & F_PERIODIC:
                p, c = struct.unpack(">HI", b[:6]); b = b[6:6+p] * c
            if len(b) == h["total_orig"]: return b
        except Exception: continue
    raise ValueError("не удалось декодировать стекло (проверьте профиль/ECC)")

def cmd_glass_encode(a):
    c = _cfg(a); g = _glass_cfg(a.glass_profile)
    data = open(a.input, "rb").read()
    info = encode_to_glass(data, c, g, a.output)
    print(f"OK: {len(data)} B -> {info['layers']} -> {a.output}")
    print(f"Ёмкость пластины: {info['capacity_gb']:.4f} ГБ, payload={info['payload']} B")

def cmd_glass_decode(a):
    c = _cfg(a); g = _glass_cfg(a.glass_profile)
    npy = a.input if a.input.endswith(".npy") else None
    data = decode_from_glass(None if npy else a.input, c, g, npy_path=npy)
    kind, name, raw = unpack_data(data)
    open(a.output, "wb").write(raw)
    print(f"OK: {len(raw)} B ({kind}: {name}) -> {a.output}")

def save_pdf(imgs, path, dpi):
    imgs[0].save(path, "PDF", save_all=True, append_images=imgs[1:], resolution=dpi)

def load_pdf(path, dpi):
    try: from pdf2image import convert_from_path
    except ImportError: raise RuntimeError("pip install pdf2image")
    return convert_from_path(path, dpi=dpi, grayscale=False)

def _cfg(a):
    if a.page in PAPER_SIZES: pw, ph = PAPER_SIZES[a.page]
    else: pw, ph = (a.w_mm or 210.0), (a.h_mm or 297.0)
    return Config(dpi=a.dpi, bits_per_cell=a.bits, cell_px=a.cell_px,
                  ecc_mode=a.ecc, ecc_nsym=a.nsym, compression=a.compression,
                  outer_ecc=a.outer, color_mode=a.color,
                  page_preset=a.page, page_w_mm=pw, page_h_mm=ph,
                  media=a.media, archive_name=a.archive)

def _common(p):
    p.add_argument("--dpi", type=int, default=600)
    p.add_argument("--bits", type=int, default=4, choices=[1,2,4,8])
    p.add_argument("--cell-px", type=int, default=4)
    p.add_argument("--color", default="mono", choices=["mono","rgb"])
    p.add_argument("--ecc", default="rs", choices=["none","repetition","rs"])
    p.add_argument("--nsym", type=int, default=16)
    p.add_argument("--compression", default="zlib", choices=["none","zlib"])
    p.add_argument("--outer", default="crc", choices=["none","crc","repeat"])
    p.add_argument("--page", default="A4", choices=list(PAPER_SIZES.keys()) + ["Custom"])
    p.add_argument("--w-mm", type=float, default=None)
    p.add_argument("--h-mm", type=float, default=None)
    p.add_argument("--media", default="paper", choices=MEDIA_CHOICES)
    p.add_argument("--archive", default="ARCHIVE")

def _save(imgs, dst, dpi):
    if dst.lower().endswith(".pdf"): save_pdf(imgs, dst, dpi)
    elif len(imgs) == 1: imgs[0].save(dst, dpi=(dpi, dpi))
    else:
        b, e = os.path.splitext(dst)
        for i, im in enumerate(imgs, 1): im.save(f"{b}_{i:03d}{e}", dpi=(dpi, dpi))

def cmd_encode(a):
    cfg = _cfg(a); data = open(a.input, "rb").read()
    imgs = encode_archive(data, cfg); _save(imgs, a.output, cfg.dpi)
    print(f"OK: {len(data)} B -> {len(imgs)} стр. -> {a.output}")

def cmd_decode(a):
    cfg = _cfg(a)
    imgs = load_pdf(a.input[0], cfg.dpi) if len(a.input) == 1 and a.input[0].lower().endswith(".pdf") \
           else [Image.open(p) for p in a.input]
    data, _ = decode_archive(imgs, cfg, verbose=True)
    kind, name, raw = unpack_data(data)
    out = a.output
    if out is None or os.path.isdir(out):
        os.makedirs(out or ".", exist_ok=True); out = os.path.join(out or ".", name)
    if kind == "zip" and a.extract:
        os.makedirs(out, exist_ok=True)
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            for m in z.namelist():
                if os.path.isabs(m) or ".." in m.replace("\\","/").split("/"): continue
                z.extract(m, out)
        print(f"OK: ZIP -> {out}")
    else:
        open(out, "wb").write(raw); print(f"OK: {len(raw)} B ({kind}: {name}) -> {out}")

def cmd_verify(a):
    cfg = _cfg(a)
    imgs = load_pdf(a.input[0], cfg.dpi) if len(a.input) == 1 and a.input[0].lower().endswith(".pdf") \
           else [Image.open(p) for p in a.input]
    r = verify_images(imgs, cfg)
    for p in r["pages"]: print(p)
    print(r["summary"])

def cmd_selftest(a):
    cfg = _cfg(a); n = selftest(cfg, a.size); print(f"OK: {a.size} B, {n} стр.")

def main_cli():
    p = argparse.ArgumentParser(); sub = p.add_subparsers(dest="cmd", required=True)
    e = sub.add_parser("encode"); e.add_argument("input"); e.add_argument("output"); _common(e); e.set_defaults(func=cmd_encode)
    d = sub.add_parser("decode"); d.add_argument("input", nargs="+")
    d.add_argument("output", nargs="?"); d.add_argument("--extract", action="store_true"); _common(d); d.set_defaults(func=cmd_decode)
    v = sub.add_parser("verify"); v.add_argument("input", nargs="+"); _common(v); v.set_defaults(func=cmd_verify)
    s = sub.add_parser("selftest"); s.add_argument("--size", type=int, default=4096); _common(s); s.set_defaults(func=cmd_selftest)

    def _gc(pp):
        _common(pp)
        pp.add_argument("--glass-profile", default="accessible-40um",
                        choices=["silica", "accessible-40um", "accessible-10um",
                                 "accessible-4um", "accessible"])
    ge = sub.add_parser("glass-encode"); ge.add_argument("input"); ge.add_argument("output")
    _gc(ge); ge.set_defaults(func=cmd_glass_encode)
    gd = sub.add_parser("glass-decode"); gd.add_argument("input"); gd.add_argument("output")
    _gc(gd); gd.set_defaults(func=cmd_glass_decode)

    a = p.parse_args(); a.func(a)


if __name__ == "__main__":
    if len(sys.argv) == 1 or sys.argv[1] == "gui":
        try:
            from ulds_gui import launch_gui
        except ImportError as e:
            print("GUI недоступен:", e)
            print("Положите ulds_gui.py рядом с ulds.py или используйте CLI.")
            sys.exit(1)
        launch_gui()
    else:
        main_cli()
