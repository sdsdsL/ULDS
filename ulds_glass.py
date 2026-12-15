#!/usr/bin/env python3
"""ulds_glass.py — подключаемый модуль ULDS для объёмной записи в стекло."""
from dataclasses import dataclass
import numpy as np

@dataclass
class GlassConfig:
    name: str
    media: str = "fused_silica"
    glass_w_mm: float = 120.0
    glass_h_mm: float = 120.0
    glass_t_mm: float = 2.0
    layers: int = 301
    layer_spacing_um: float = 6.0
    voxel_pitch_um: float = 6.0
    voxel_size_um: float = 0.5
    bits_per_voxel: int = 3
    margin_mm: float = 5.0
    laser_power_s: int = 80
    pulse_ms: int = 1

def silica_config() -> GlassConfig:
    return GlassConfig(name="SILICA_COMPAT", media="fused_silica",
                       layers=301, layer_spacing_um=6.0,
                       voxel_pitch_um=6.0, voxel_size_um=0.5, bits_per_voxel=3)

def accessible_config(layer_spacing_um=40.0, layers=50, bits_per_voxel=1):
    return GlassConfig(name=f"ACCESSIBLE_{int(layer_spacing_um)}um", media="borosilicate",
                       layers=layers, layer_spacing_um=layer_spacing_um,
                       voxel_pitch_um=layer_spacing_um,
                       voxel_size_um=layer_spacing_um / 2.0,
                       bits_per_voxel=bits_per_voxel)

GLASS_PROFILES = {
    "silica":          silica_config,
    "accessible-40um": lambda: accessible_config(40.0, 50),
    "accessible-10um": lambda: accessible_config(10.0, 200),
    "accessible-4um":  lambda: accessible_config(4.0, 500),
}

def get_profile(name):
    aliases = {"accessible": "accessible-40um"}
    name = aliases.get(name, name)
    if name in GLASS_PROFILES: return GLASS_PROFILES[name]()
    raise ValueError(f"неизвестный профиль стекла: {name}")

def _grid_shape(cfg: GlassConfig):
    uw = cfg.glass_w_mm - 2 * cfg.margin_mm
    uh = cfg.glass_h_mm - 2 * cfg.margin_mm
    cols = int(uw * 1000 / cfg.voxel_pitch_um)
    rows = int(uh * 1000 / cfg.voxel_pitch_um)
    return rows, cols

def estimate_capacity(cfg: GlassConfig) -> dict:
    r, c = _grid_shape(cfg)
    n = cfg.layers * r * c
    return {"voxels": n, "raw_gb": n * cfg.bits_per_voxel / 8 / 1e9,
            "grid": f"{cfg.layers}x{r}x{c}"}

def encode_glass_3d(data: bytes, cfg: GlassConfig) -> np.ndarray:
    bits = np.unpackbits(np.frombuffer(data, np.uint8))
    bpc = cfg.bits_per_voxel
    n_vox = (len(bits) + bpc - 1) // bpc
    pad = n_vox * bpc - len(bits)
    if pad: bits = np.concatenate([bits, np.zeros(pad, np.uint8)])
    v = bits.reshape(n_vox, bpc)
    w = (1 << np.arange(bpc - 1, -1, -1, dtype=np.uint32)).astype(np.uint32)
    levels = (v.astype(np.uint32) * w).sum(1).astype(np.uint8)
    r, c = _grid_shape(cfg)
    if n_vox > cfg.layers * r * c:
        raise ValueError(f"не помещается: {n_vox} > {cfg.layers * r * c}")
    arr = np.zeros((cfg.layers, r, c), np.uint8)
    arr.reshape(-1)[:n_vox] = levels
    return arr

def decode_glass_3d(layers: np.ndarray, cfg: GlassConfig) -> bytes:
    flat = layers.reshape(-1)
    bpc = cfg.bits_per_voxel
    b2 = np.zeros((len(flat), bpc), np.uint8)
    for i in range(bpc):
        b2[:, bpc - 1 - i] = ((flat.astype(np.uint32) >> i) & 1).astype(np.uint8)
    bf = b2.flatten()
    return np.packbits(bf[:(len(bf) // 8) * 8]).tobytes()

def export_gcode(layers: np.ndarray, cfg: GlassConfig, path: str):
    L, _, _ = layers.shape
    ml = (1 << cfg.bits_per_voxel) - 1
    with open(path, "w", encoding="ascii") as f:
        f.write("; ULDS glass 3D\n")
        f.write(f"; profile={cfg.name} layers={L} bpc={cfg.bits_per_voxel} "
                f"spacing={cfg.layer_spacing_um}um pitch={cfg.voxel_pitch_um}um "
                f"power_max={cfg.laser_power_s}\nG21\nG90\n")
        for li in range(L):
            z = cfg.layer_spacing_um * li / 1000.0
            f.write(f"; layer {li} z={z:.6f}\nG0 Z{z:.6f}\n")
            for r, c in np.argwhere(layers[li] > 0):
                lv = int(layers[li, r, c])
                x = cfg.margin_mm + c * cfg.voxel_pitch_um / 1000.0
                y = cfg.margin_mm + r * cfg.voxel_pitch_um / 1000.0
                pw = int(round(lv * cfg.laser_power_s / ml)) if ml > 0 else cfg.laser_power_s
                f.write(f"G0 X{x:.6f} Y{y:.6f}\nM3 S{pw}\nG4 P{cfg.pulse_ms}\nM5\n")
        f.write("M5\nG0 X0 Y0\n")

def parse_gcode(path: str, cfg: GlassConfig) -> np.ndarray:
    r_n, c_n = _grid_shape(cfg)
    layers = np.zeros((cfg.layers, r_n, c_n), np.uint8)
    ml = (1 << cfg.bits_per_voxel) - 1
    cz = cx = cy = 0.0; pw = None
    with open(path, "r", encoding="ascii") as f:
        for line in f:
            s = line.split(";")[0].strip()
            if not s: continue
            p = s.split(); cmd = p[0]
            if cmd == "G0":
                for q in p[1:]:
                    if q.startswith("Z"): cz = float(q[1:])
                    elif q.startswith("X"): cx = float(q[1:])
                    elif q.startswith("Y"): cy = float(q[1:])
            elif cmd == "M3":
                for q in p[1:]:
                    if q.startswith("S"): pw = int(q[1:])
            elif cmd == "M5" and pw is not None:
                li = int(round(cz * 1000.0 / cfg.layer_spacing_um))
                ri = int(round((cy - cfg.margin_mm) * 1000.0 / cfg.voxel_pitch_um))
                ci = int(round((cx - cfg.margin_mm) * 1000.0 / cfg.voxel_pitch_um))
                if 0 <= li < cfg.layers and 0 <= ri < r_n and 0 <= ci < c_n:
                    lv = int(round(pw * ml / cfg.laser_power_s)) if cfg.laser_power_s > 0 else 0
                    layers[li, ri, ci] = max(0, min(ml, lv))
                pw = None
    return layers

if __name__ == "__main__":
    for gcfg in (silica_config(), accessible_config()):
        e = estimate_capacity(gcfg)
        print(f"{gcfg.name}: {e['grid']} = {e['raw_gb']:.4f} GB")
        data = b"ULDS glass roundtrip test " * 12
        layers = encode_glass_3d(data, gcfg)
        back = decode_glass_3d(layers, gcfg)[:len(data)]
        print(f"  3D roundtrip: {'OK' if back == data else 'FAIL'}")