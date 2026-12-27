"""Multikjerne 3D-raytracing av strandscenen med luminans, material-ID, Z-buffer og zlib disk-cache."""

from array import array
from concurrent.futures import ProcessPoolExecutor
import math
import os
import struct
import zlib

from .beach_scene import BeachScene, build_camera

CACHE_MAGIC = b"AWBC"
CACHE_VERSION = 1

_WORKER_SCENE = None


def _get_worker_scene():
    global _WORKER_SCENE
    if _WORKER_SCENE is None:
        _WORKER_SCENE = BeachScene()
    return _WORKER_SCENE


def render_row_band(args):
    r0, r1, rows, cols, img_aspect, cam = args
    scene = _get_worker_scene()

    ox, oy, oz = cam["origin"]
    fx, fy, fz = cam["fwd"]
    rx, ry, rz = cam["right"]
    ux, uy, uz = cam["up"]
    tan_y = cam["tan_y"]

    inv_rows = 2.0 / rows
    inv_cols = 2.0 / cols
    sx_scale = img_aspect * tan_y
    sqrt = math.sqrt

    count = (r1 - r0) * cols
    lum_bytes = bytearray(count)
    mat_bytes = bytearray(count)
    z_vals = array("f", [0.0]) * count

    pos = 0
    for r in range(r0, r1):
        ndc_y = (1.0 - (r + 0.5) * inv_rows) * tan_y
        bdx = fx + ndc_y * ux
        bdy = fy + ndc_y * uy
        bdz = fz + ndc_y * uz
        for c in range(cols):
            ndc_x = ((c + 0.5) * inv_cols - 1.0) * sx_scale
            dx = bdx + ndc_x * rx
            dy = bdy + ndc_x * ry
            dz = bdz + ndc_x * rz
            inv = 1.0 / sqrt(dx * dx + dy * dy + dz * dz)
            lum, depth, mat_id = scene.trace_ray_full(ox, oy, oz, dx * inv, dy * inv, dz * inv)
            li = int(lum * 255.0 + 0.5)
            if li < 0:
                li = 0
            elif li > 255:
                li = 255
            lum_bytes[pos] = li
            mat_bytes[pos] = mat_id
            z_vals[pos] = depth
            pos += 1

    return r0, r1, bytes(lum_bytes), bytes(mat_bytes), z_vals.tobytes()


class BeachFrameBuffer:
    """Lagrer 3D luminans, material-ID, Z-buffer og ferdigpakket spacing-buffer for lynrask translate()."""

    def __init__(self, rows, cols, img_aspect, zone_idx, cam, lum_bytes, mat_bytes, z_array, is_preview=False):
        self.rows = rows
        self.cols = cols
        self.img_aspect = img_aspect
        self.zone_idx = zone_idx
        self.cam = cam
        self.lum = lum_bytes
        self.mat = mat_bytes
        self.zbuf = z_array
        self.is_preview = is_preview
        self.packed_spaced = None
        self.packed_spacing_version = -1

    def ensure_packed(self, palette):
        if self.packed_spaced is None or self.packed_spacing_version != palette.spacing_version:
            self.packed_spaced = palette.pack_spaced_buffer(self.lum, self.mat, self.rows, self.cols)
            self.packed_spacing_version = palette.spacing_version
        return self.packed_spaced


def upscale_framebuffer(fb, new_rows, new_cols):
    """Lynrask oppskalering av en ferdig 3D-buffer til (new_rows, new_cols) for oeyeblikkelig forhaandsvisning."""
    src_rows = fb.rows
    src_cols = fb.cols
    src_lum = fb.lum
    src_mat = fb.mat
    src_z = fb.zbuf

    n = new_rows * new_cols
    dst_lum = bytearray(n)
    dst_mat = bytearray(n)
    dst_z = array("f", [0.0]) * n

    col_map = [min(src_cols - 1, (c * src_cols) // new_cols) for c in range(new_cols)]
    dst = 0
    for r in range(new_rows):
        sr = min(src_rows - 1, (r * src_rows) // new_rows)
        s_off = sr * src_cols
        for sc in col_map:
            idx = s_off + sc
            dst_lum[dst] = src_lum[idx]
            dst_mat[dst] = src_mat[idx]
            dst_z[dst] = src_z[idx]
            dst += 1

    return BeachFrameBuffer(
        new_rows,
        new_cols,
        fb.img_aspect,
        fb.zone_idx,
        fb.cam,
        dst_lum,
        dst_mat,
        dst_z,
        is_preview=True,
    )


def _cache_path(cache_dir, rows, cols, img_aspect, zone_idx):
    ak = int(round(img_aspect * 1000))
    return os.path.join(cache_dir, f"beach_v{CACHE_VERSION}_z{zone_idx}_{cols}x{rows}_a{ak}.bin")


def load_cached_beach(cache_dir, rows, cols, img_aspect, zone_idx):
    if not cache_dir:
        return None
    path = _cache_path(cache_dir, rows, cols, img_aspect, zone_idx)
    if not os.path.isfile(path):
        return None
    try:
        with open(path, "rb") as f:
            raw = f.read()
        if len(raw) < 16 or raw[:4] != CACHE_MAGIC:
            return None
        ver, c_rows, c_cols = struct.unpack("<III", raw[4:16])
        if ver != CACHE_VERSION or c_rows != rows or c_cols != cols:
            return None
        payload = zlib.decompress(raw[16:])
        n = rows * cols
        if len(payload) != 2 * n + 4 * n:
            return None
        lum = bytearray(payload[:n])
        mat = bytearray(payload[n : 2 * n])
        zbuf = array("f")
        zbuf.frombytes(payload[2 * n :])
        cam = build_camera(zone_idx)
        return BeachFrameBuffer(rows, cols, img_aspect, zone_idx, cam, lum, mat, zbuf)
    except Exception:
        return None


def save_cached_beach(cache_dir, fb):
    if not cache_dir:
        return
    try:
        os.makedirs(cache_dir, exist_ok=True)
        path = _cache_path(cache_dir, fb.rows, fb.cols, fb.img_aspect, fb.zone_idx)
        header = CACHE_MAGIC + struct.pack("<III", CACHE_VERSION, fb.rows, fb.cols)
        payload = zlib.compress(bytes(fb.lum) + bytes(fb.mat) + fb.zbuf.tobytes(), level=5)
        tmp = path + ".tmp"
        with open(tmp, "wb") as f:
            f.write(header)
            f.write(payload)
        os.replace(tmp, path)
    except Exception:
        pass


def bake_beach_zone(
    rows,
    cols,
    img_aspect,
    zone_idx=0,
    cache_dir=None,
    use_multiprocessing=True,
    max_workers=None,
    progress_cb=None,
):
    cached = load_cached_beach(cache_dir, rows, cols, img_aspect, zone_idx)
    if cached is not None:
        if progress_cb is not None:
            progress_cb(rows, rows, from_cache=True)
        return cached

    cam = build_camera(zone_idx)
    n = rows * cols
    lum = bytearray(n)
    mat = bytearray(n)
    zbuf = array("f", [0.0]) * n

    band_h = max(4, min(12, rows // 14))
    tasks = []
    for r0 in range(0, rows, band_h):
        r1 = min(rows, r0 + band_h)
        tasks.append((r0, r1, rows, cols, img_aspect, cam))

    done_rows = 0
    cpu_cnt = os.cpu_count() or 1
    ran_parallel = False

    if use_multiprocessing and cpu_cnt >= 2 and len(tasks) >= 4:
        workers = min(cpu_cnt, len(tasks), max_workers or 10)
        if workers >= 2:
            try:
                with ProcessPoolExecutor(max_workers=workers) as pool:
                    for r0, r1, lum_c, mat_c, z_c in pool.map(render_row_band, tasks):
                        s0 = r0 * cols
                        s1 = r1 * cols
                        lum[s0:s1] = lum_c
                        mat[s0:s1] = mat_c
                        zp = array("f")
                        zp.frombytes(z_c)
                        zbuf[s0:s1] = zp
                        done_rows += (r1 - r0)
                        if progress_cb is not None:
                            progress_cb(done_rows, rows, from_cache=False)
                ran_parallel = True
            except Exception:
                ran_parallel = False

    if not ran_parallel:
        done_rows = 0
        for task in tasks:
            r0, r1, lum_c, mat_c, z_c = render_row_band(task)
            s0 = r0 * cols
            s1 = r1 * cols
            lum[s0:s1] = lum_c
            mat[s0:s1] = mat_c
            zp = array("f")
            zp.frombytes(z_c)
            zbuf[s0:s1] = zp
            done_rows += (r1 - r0)
            if progress_cb is not None:
                progress_cb(done_rows, rows, from_cache=False)

    fb = BeachFrameBuffer(rows, cols, img_aspect, zone_idx, cam, lum, mat, zbuf)
    save_cached_beach(cache_dir, fb)
    return fb
