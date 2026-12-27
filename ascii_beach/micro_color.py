"""Kalibrert 2px mikro-ASCII fargemotor i 100% ren svart-hvitt (#000000 / #ffffff) uten blinking.

Naar fonten zoomes ut til mikroskopisk stoerrelse (2 px), gir LCD/ClearType subpiksel-rendring
maalbare og stabile RGB-fargeforskyvninger per 7-bits ASCII-tegn. Denne modulen:
  1. Maaler den faktiske RGB-responsen til hvert synlige 7-bits ASCII-tegn (32..126) for
     den valgte monospace-fonten (ca. 7 ms via Windows GDI ctypes, kun standardbiblioteket;
     med forhaandskalibrert Consolas 2px-fallback paa andre plattformer).
  2. Beregner optimale 4-tegns, 2-tegns og 1-tegns ASCII-sekvenser over 32 lysstyrkenivaaer
     for alle 8 maalfarger (Noytral S/H, Roed, Oransje, Gul, Groenn, Cyan, Blaa, Lilla),
     slik at hvert materiale — eller hele skjermen — faar presise, jevne opplevde farger
     uten tilfeldige fargeartefakter.
  3. Pakker resultatene i 4 stk. 256-bytes LUT-tabeller som kan rendres over hele skjermen
     i < 1 ms via C-rask bytes.translate() i et 2x2 sjakkbrett-moenster (null blinking).
"""

import colorsys
import ctypes
from ctypes import wintypes
import math
import sys

from .math3d import clamp01
from .optical_color import GAP_CODE, NEWLINE_CODE

# 5 valgbare sekvensstrategier i Mikro-Farge 2px modus (sykles med [C]/[V])
MICRO_SEQUENCE_STYLES = (
    ("Balansert 4-sjakk",  "balanced4"),
    ("Maks Farge 4-sjakk", "vivid4"),
    ("Dyp Kontrast",       "contrast4"),
    ("2-tegn Par",         "pair2"),
    ("Enkelttegn 1-glyf",  "single1"),
)

# Materialspesifikk tonekurve i Mikro-Farge 2px modus: (scale, gamma, bias)
# Gir fyldige, godt lesbare farger for himmel, hav, sand, palmeblader, stammer og figur
MICRO_MAT_TONE = (
    (0.84, 0.90, 0.06),  # MAT_SKY: jevn azur-/koboltblaa himmel
    (1.00, 0.98, 0.01),  # MAT_OCEAN: turkis lagune med tydelige boelgetopper og solrefleksjon
    (0.98, 0.82, 0.08),  # MAT_SAND: varm solbelyst gyllen sand med skarpe palmeskygger
    (1.00, 0.72, 0.14),  # MAT_FRONDS: tydelige smaragdgroenne palmeblader
    (1.00, 0.72, 0.12),  # MAT_WOOD: varm brun/terrakotta trestamme, brygge og strandhytte
    (1.00, 0.76, 0.14),  # MAT_PLAYER: klar roed/korall 3D-figur
)

# Maalfarge-spesifikasjon for ClearType-loeseren:
#   color_idx -> (target_hue_deg or None, cap_lum, chroma_weight, max_orth_ratio)
_COLOR_SOLVER_SPECS = {
    0: (None,  72.0, 0.00, 0.00),  # Noytral (S/H) - strengt null fargestikk (R == G == B)
    1: (0.0,   66.0, 1.35, 0.28),  # Roed (Varm)
    2: (32.0,  74.0, 1.25, 0.30),  # Oransje (Tre/Bark)
    3: (60.0,  74.0, 1.25, 0.26),  # Gul (Sand/Sol)
    4: (120.0, 74.0, 1.40, 0.25),  # Groenn (Palme)
    5: (180.0, 74.0, 1.05, 0.25),  # Cyan (Lagune - jevn overgang opp til lyst boelgeskum)
    6: (224.0, 58.0, 1.45, 0.26),  # Blaa (Himmel - ren kobolt/azur uten lilla drift)
    7: (294.0, 62.0, 1.35, 0.28),  # Lilla
}

# Forhaandskalibrert Consolas 2px ClearType RGB-profil (fallback dersom GDI/ClearType ikke er tilgjengelig)
CONSOLAS_2PX_FALLBACK_PROFILE = {
    32: (0.0, 0.0, 0.0),      # ' '
    33: (19.3, 19.3, 38.7),   # '!'
    34: (0.0, 19.3, 19.3),    # '"'
    35: (48.0, 48.0, 34.0),   # '#'
    36: (67.3, 67.3, 53.3),   # '$'
    37: (67.3, 67.3, 67.3),   # '%'
    38: (67.3, 67.3, 67.3),   # '&'
    39: (0.0, 0.0, 19.3),     # "'"
    40: (19.3, 19.3, 19.3),   # '('
    42: (19.3, 38.7, 38.7),   # '*'
    43: (48.0, 34.0, 48.0),   # '+'
    44: (19.3, 19.3, 0.0),    # ','
    45: (19.3, 19.3, 19.3),   # '-'
    46: (0.0, 0.0, 19.3),     # '.'
    48: (48.0, 48.0, 48.0),   # '0'
    50: (34.0, 34.0, 19.3),   # '2'
    51: (34.0, 34.0, 34.0),   # '3'
    56: (34.0, 48.0, 48.0),   # '8'
    58: (0.0, 0.0, 19.3),     # ':'
    59: (38.7, 38.7, 19.3),   # ';'
    63: (38.7, 38.7, 38.7),   # '?'
    64: (99.3, 111.7, 99.3),  # '@'
    65: (60.7, 48.0, 48.0),   # 'A'
    77: (48.0, 48.0, 48.0),   # 'M'
    80: (48.0, 34.0, 34.0),   # 'P'
    81: (53.3, 53.3, 53.3),   # 'Q'
    88: (48.0, 34.0, 34.0),   # 'X'
    90: (19.3, 34.0, 19.3),   # 'Z'
    91: (58.0, 58.0, 58.0),   # '['
    99: (19.3, 34.0, 34.0),   # 'c'
    105: (19.3, 34.0, 19.3),  # 'i'
    123: (19.3, 58.0, 58.0),  # '{'
    124: (19.3, 38.7, 38.7),  # '|'
    125: (72.7, 58.0, 38.7),  # '}'
}


def measure_cleartype_profile(font_family, font_px=2):
    """Maaler faktisk ClearType RGB-respons for alle 7-bits ASCII-tegn (32..126) via Windows GDI.

    Returnerer (profile_dict, is_live_calibrated). Faller trygt tilbake til Consolas 2px-tabell
    paa ikke-Windows eller hvis ClearType er deaktivert i operativsystemet.
    """
    if sys.platform != "win32":
        return dict(CONSOLAS_2PX_FALLBACK_PROFILE), False

    try:
        gdi32 = ctypes.windll.gdi32

        class _BITMAPINFOHEADER(ctypes.Structure):
            _fields_ = [
                ("biSize", wintypes.DWORD),
                ("biWidth", wintypes.LONG),
                ("biHeight", wintypes.LONG),
                ("biPlanes", wintypes.WORD),
                ("biBitCount", wintypes.WORD),
                ("biCompression", wintypes.DWORD),
                ("biSizeImage", wintypes.DWORD),
                ("biXPelsPerMeter", wintypes.LONG),
                ("biYPelsPerMeter", wintypes.LONG),
                ("biClrUsed", wintypes.DWORD),
                ("biClrImportant", wintypes.DWORD),
            ]

        class _BITMAPINFO(ctypes.Structure):
            _fields_ = [("bmiHeader", _BITMAPINFOHEADER), ("bmiColors", wintypes.DWORD * 3)]

        w_px = 80
        h_px = max(4, font_px + 2)
        hdc = gdi32.CreateCompatibleDC(0)
        if not hdc:
            return dict(CONSOLAS_2PX_FALLBACK_PROFILE), False

        hbmp = 0
        hfont = 0
        old_bmp = 0
        old_font = 0
        try:
            bmi = _BITMAPINFO()
            bmi.bmiHeader.biSize = ctypes.sizeof(_BITMAPINFOHEADER)
            bmi.bmiHeader.biWidth = w_px
            bmi.bmiHeader.biHeight = -h_px
            bmi.bmiHeader.biPlanes = 1
            bmi.bmiHeader.biBitCount = 32
            bmi.bmiHeader.biCompression = 0
            bits = ctypes.c_void_p()
            hbmp = gdi32.CreateDIBSection(hdc, ctypes.byref(bmi), 0, ctypes.byref(bits), 0, 0)
            if not hbmp or not bits.value:
                return dict(CONSOLAS_2PX_FALLBACK_PROFILE), False
            old_bmp = gdi32.SelectObject(hdc, hbmp)
            # quality=0 (DEFAULT_QUALITY) matcher eksakt hva Tk bruker paa Windows
            hfont = gdi32.CreateFontW(-font_px, 0, 0, 0, 400, 0, 0, 0, 0, 0, 0, 0, 0, font_family)
            if not hfont:
                return dict(CONSOLAS_2PX_FALLBACK_PROFILE), False
            old_font = gdi32.SelectObject(hdc, hfont)
            gdi32.SetBkColor(hdc, 0x000000)
            gdi32.SetTextColor(hdc, 0xFFFFFF)
            gdi32.SetBkMode(hdc, 2)  # OPAQUE

            prof = {}
            max_chroma = 0.0
            row_count = font_px + 1
            x0, x1 = 8, 56
            sample_cnt = float(row_count * (x1 - x0))
            buf_size = w_px * h_px * 4

            for code in range(32, 127):
                s = chr(code) * 64
                gdi32.TextOutW(hdc, 0, 0, s, len(s))
                raw = ctypes.string_at(bits.value, buf_size)
                sr = sg = sb = 0
                for y in range(row_count):
                    base = y * w_px * 4
                    for x in range(x0, x1):
                        o = base + (x << 2)
                        sb += raw[o]
                        sg += raw[o + 1]
                        sr += raw[o + 2]
                r_m = sr / sample_cnt
                g_m = sg / sample_cnt
                b_m = sb / sample_cnt
                prof[code] = (r_m, g_m, b_m)
                ch = max(r_m, g_m, b_m) - min(r_m, g_m, b_m)
                if ch > max_chroma:
                    max_chroma = ch

            if max_chroma < 4.0:
                return dict(CONSOLAS_2PX_FALLBACK_PROFILE), False
            return prof, True
        finally:
            if old_font:
                gdi32.SelectObject(hdc, old_font)
            if hfont:
                gdi32.DeleteObject(hfont)
            if old_bmp:
                gdi32.SelectObject(hdc, old_bmp)
            if hbmp:
                gdi32.DeleteObject(hbmp)
            gdi32.DeleteDC(hdc)
    except Exception:
        return dict(CONSOLAS_2PX_FALLBACK_PROFILE), False


def _unit_chroma_dir(hdeg):
    tr, tg, tb = colorsys.hsv_to_rgb(hdeg / 360.0, 1.0, 1.0)
    tm = (tr + tg + tb) / 3.0
    dr, dg, db = tr - tm, tg - tm, tb - tm
    dl = math.sqrt(dr * dr + dg * dg + db * db) or 1.0
    return dr / dl, dg / dl, db / dl


def _deduplicate_glyphs(prof):
    """Finner unike RGB-glyfer og sorterer dem etter luminans (foretrekker lesbare ASCII-tegn)."""
    preferred_order = list(" .,:;'\"" "`!|{}*+#$@%[]()_-=~<>0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz/\\?&^")
    pref_rank = {ord(ch): i for i, ch in enumerate(preferred_order)}
    by_rgb = {}
    for code, (r, g, b) in prof.items():
        if code < 32 or code > 126:
            continue
        key = (round(r, 1), round(g, 1), round(b, 1))
        prev = by_rgb.get(key)
        if prev is None or pref_rank.get(code, 999) < pref_rank.get(prev, 999):
            by_rgb[key] = code

    unique = [(code, prof[code]) for code in by_rgb.values()]
    unique.sort(key=lambda u: (0.299 * u[1][0] + 0.587 * u[1][1] + 0.114 * u[1][2], pref_rank.get(u[0], 999)))
    return unique


def _solve_ramp_for_color(combos, gray_combos, cid, style_key):
    """Velger en glatt, monoton 32-nivaas sekvensrampe for maalfarge `cid` og stil `style_key`."""
    hdeg, cap_l, base_cw, max_orth_ratio = _COLOR_SOLVER_SPECS[cid]

    if hdeg is None:
        # Noytral S/H: strengt null fargestikk (kun rene graa tegn med R == G == B)
        pool = gray_combos
        max_l = max(cb[0] for cb in pool)
        eff_cap = min(max_l, cap_l)
        gamma_s = 1.18 if style_key == "contrast4" else 1.0
        ramp = []
        for q in range(32):
            if q == 0:
                ramp.append((32, 32, 32, 32))
                continue
            tl = ((q / 31.0) ** gamma_s) * eff_cap
            best = min(pool, key=lambda cb: abs(cb[0] - tl) + cb[8] * 0.04)
            ramp.append(best[9])
        return tuple(ramp)

    tr, tg, tb = _unit_chroma_dir(hdeg)

    # Juster vekt for fargemetning og lysstyrkespenn basert paa sekvensstrategi
    if style_key == "vivid4":
        cw = base_cw * 1.45
        lum_w = 1.25
        eff_cap_mult = 0.92
        gamma_s = 1.00
    elif style_key == "contrast4":
        cw = base_cw * 1.20
        lum_w = 1.45
        eff_cap_mult = 1.00
        gamma_s = 1.22
    else:  # balanced4, pair2, single1
        cw = base_cw * 0.92
        lum_w = 1.65
        eff_cap_mult = 1.02
        gamma_s = 1.00

    good = []
    for cb in combos:
        lum, r, g, b, cr, cg, cbv, c_norm, spread, seq = cb
        proj = cr * tr + cg * tg + cbv * tb
        orth_sq = max(0.0, c_norm * c_norm - proj * proj)
        orth = math.sqrt(orth_sq)
        if lum < 0.1 or (proj > 0.35 and orth <= proj * max_orth_ratio + 0.9):
            good.append((lum, proj, orth, spread, seq))

    if len(good) < 4:
        # Trygg fallback hvis noen stil/font har faa kromaticitets-kandidater
        good = []
        for cb in combos:
            lum, r, g, b, cr, cg, cbv, c_norm, spread, seq = cb
            proj = cr * tr + cg * tg + cbv * tb
            orth = math.sqrt(max(0.0, c_norm * c_norm - proj * proj))
            if lum < 0.1 or proj >= -0.5:
                good.append((lum, proj, orth, spread, seq))

    max_l = max(item[0] for item in good)
    eff_cap = min(max_l, cap_l * eff_cap_mult)
    ramp = []
    for q in range(32):
        if q == 0:
            ramp.append((32, 32, 32, 32))
            continue
        t = q / 31.0
        tl = (t ** gamma_s) * eff_cap
        # Paa de aller lyseste nivaaene (t > 0.78) i balansert modus lar vi lysstyrken veie litt tyngre
        # slik at boelgetopper, skum og solrefleksjoner bevarer detaljrikdom
        if style_key == "balanced4" and t > 0.75:
            local_cw = cw * (1.0 - 0.55 * ((t - 0.75) / 0.25))
            local_lw = lum_w * 1.25
        else:
            local_cw = cw
            local_lw = lum_w
        best = min(
            good,
            key=lambda item: abs(item[0] - tl) * local_lw + item[2] * 5.2 - item[1] * local_cw + item[3] * 0.045,
        )
        ramp.append(best[4])
    return tuple(ramp)


class MicroColorEngine:
    """Kalibrert ClearType-sekvensmotor for utzoomet 2px fullskjerms S/H ASCII-modus."""

    def __init__(self, font_family="Consolas", font_px=2):
        self.font_family = font_family
        self.font_px = font_px
        self.is_live_calibrated = False
        self.profile = {}
        # ramps[style_idx][color_idx] -> tuple av 32 stk. (c0, c1, c2, c3) ASCII-kode-4-tupler
        self.ramps = []
        self.calibrate(font_family, font_px)

    def calibrate(self, font_family, font_px=2):
        self.font_family = font_family
        self.font_px = font_px
        self.profile, self.is_live_calibrated = measure_cleartype_profile(font_family, font_px)

        unique = _deduplicate_glyphs(self.profile)
        n = len(unique)
        codes = [u[0] for u in unique]
        rgbs = [u[1] for u in unique]
        lums = [0.299 * r + 0.587 * g + 0.114 * b for (r, g, b) in rgbs]

        # Bygg kandidatsett for 4-tegn, 2-tegn og 1-tegn sekvenser + strengt graa (S == 0) glyfer
        combos4 = []
        gray4 = []
        combos2 = []
        gray2 = []
        combos1 = []
        gray1 = []

        # Enkelttegn (a, a, a, a)
        for i in range(n):
            r, g, b = rgbs[i]
            lum = lums[i]
            m = (r + g + b) / 3.0
            cr, cg, cb = r - m, g - m, b - m
            cn = math.sqrt(cr * cr + cg * cg + cb * cb)
            ci = codes[i]
            entry = (lum, r, g, b, cr, cg, cb, cn, 0.0, (ci, ci, ci, ci))
            combos1.append(entry)
            if cn < 0.35:
                gray1.append(entry)

        # 2-tegns par (a, b, a, b)
        for i in range(n):
            r0, g0, b0 = rgbs[i]
            l0 = lums[i]
            ci = codes[i]
            is_gray_i = (max(r0, g0, b0) - min(r0, g0, b0)) < 0.5
            for j in range(i, n):
                r1, g1, b1 = rgbs[j]
                r = (r0 + r1) * 0.5
                g = (g0 + g1) * 0.5
                b = (b0 + b1) * 0.5
                lum = (l0 + lums[j]) * 0.5
                m = (r + g + b) / 3.0
                cr, cg, cb = r - m, g - m, b - m
                cn = math.sqrt(cr * cr + cg * cg + cb * cb)
                cj = codes[j]
                entry = (lum, r, g, b, cr, cg, cb, cn, lums[j] - l0, (ci, cj, ci, cj))
                combos2.append(entry)
                if is_gray_i and (max(r1, g1, b1) - min(r1, g1, b1)) < 0.5:
                    gray2.append(entry)

        # 4-tegns sjakkbrett (c0, c3, c2, c1) -> balanserte 2x2-blokker uten diagonale striper
        is_pure_gray = [(max(r, g, b) - min(r, g, b)) < 0.5 for (r, g, b) in rgbs]
        for i in range(n):
            r0, g0, b0 = rgbs[i]
            l0 = lums[i]
            c0 = codes[i]
            gi = is_pure_gray[i]
            for j in range(i, n):
                r1 = r0 + rgbs[j][0]
                g1 = g0 + rgbs[j][1]
                b1 = b0 + rgbs[j][2]
                c1 = codes[j]
                gij = gi and is_pure_gray[j]
                for k in range(j, n):
                    r2 = r1 + rgbs[k][0]
                    g2 = g1 + rgbs[k][1]
                    b2 = b1 + rgbs[k][2]
                    c2 = codes[k]
                    gijk = gij and is_pure_gray[k]
                    for l in range(k, n):
                        r = (r2 + rgbs[l][0]) * 0.25
                        g = (g2 + rgbs[l][1]) * 0.25
                        b = (b2 + rgbs[l][2]) * 0.25
                        lum = 0.299 * r + 0.587 * g + 0.114 * b
                        m = (r + g + b) / 3.0
                        cr, cg, cb = r - m, g - m, b - m
                        cn = math.sqrt(cr * cr + cg * cg + cb * cb)
                        entry = (lum, r, g, b, cr, cg, cb, cn, lums[l] - l0, (c0, codes[l], c2, c1))
                        combos4.append(entry)
                        if gijk and is_pure_gray[l]:
                            gray4.append(entry)

        # Fallback hvis graapool er tom
        if not gray1:
            gray1 = combos1
        if not gray2:
            gray2 = combos2
        if not gray4:
            gray4 = combos4

        style_pools = {
            "balanced4": (combos4, gray4),
            "vivid4": (combos4, gray4),
            "contrast4": (combos4, gray4),
            "pair2": (combos2, gray2),
            "single1": (combos1, gray1),
        }

        self.ramps = []
        for _label, skey in MICRO_SEQUENCE_STYLES:
            pool, gpool = style_pools[skey]
            per_color = []
            for cid in range(8):
                per_color.append(_solve_ramp_for_color(pool, gpool, cid, skey))
            self.ramps.append(tuple(per_color))

    def build_phase_luts(self, styles, tone_strength):
        """Bygger 4 stk. 256-bytes LUT-tabeller (fase 0..3) for lynrask 2x2 sjakkbrett-translate."""
        luts = [bytearray([32] * 256) for _ in range(4)]
        for k in range(4):
            luts[k][GAP_CODE] = 32
            luts[k][NEWLINE_CODE] = 10

        sat_blend = clamp01(tone_strength)
        for m in range(6):
            st = styles[m]
            s_idx = st.micro_style_idx % len(self.ramps)
            color_ramp = self.ramps[s_idx][st.color_idx]
            gray_ramp = self.ramps[s_idx][0]
            sc, gm, bi = MICRO_MAT_TONE[m]
            ph = st.micro_col_phase & 3
            base = m << 5

            for q in range(32):
                base_l = (q / 31.0) * sc
                if base_l <= 0.0:
                    qi = 0
                else:
                    val = clamp01((base_l ** gm) + bi)
                    qi = int(val * 31.0 + 0.5)

                c_seq = color_ramp[qi]
                if sat_blend >= 0.99 or st.color_idx == 0:
                    seq = c_seq
                elif sat_blend <= 0.01:
                    seq = gray_ramp[qi]
                else:
                    # Bland gradvis mellom noytral graa og farget sekvens etter tone_strength (0..1)
                    g_seq = gray_ramp[qi]
                    n_col = int(sat_blend * 4.0 + 0.5)
                    if n_col <= 0:
                        seq = g_seq
                    elif n_col == 1:
                        seq = (c_seq[0], g_seq[1], g_seq[2], g_seq[3])
                    elif n_col == 2:
                        seq = (c_seq[0], g_seq[1], c_seq[2], g_seq[3])
                    elif n_col == 3:
                        seq = (c_seq[0], c_seq[1], c_seq[2], g_seq[3])
                    else:
                        seq = c_seq

                code_slot = base | q
                luts[0][code_slot] = seq[ph & 3]
                luts[1][code_slot] = seq[(1 + ph) & 3]
                luts[2][code_slot] = seq[(2 + ph) & 3]
                luts[3][code_slot] = seq[(3 + ph) & 3]

        return tuple(bytes(t) for t in luts)

    @staticmethod
    def translate_frame(packed_bytes, phase_luts):
        """Oversetter hele bufferen i 4 C-raske translate()-kall (2x2 sjakkbrett naar stride % 4 == 2)."""
        out = bytearray(len(packed_bytes))
        t0 = packed_bytes.translate(phase_luts[0])
        t1 = packed_bytes.translate(phase_luts[1])
        t2 = packed_bytes.translate(phase_luts[2])
        t3 = packed_bytes.translate(phase_luts[3])
        out[0::4] = t0[0::4]
        out[1::4] = t1[1::4]
        out[2::4] = t2[2::4]
        out[3::4] = t3[3::4]
        return bytes(out)

    def sample_sequence_text(self, style, q=18):
        """Returnerer 4-tegns sekvensen for midttone `q` (til visning i statuslinjen)."""
        s_idx = style.micro_style_idx % len(self.ramps)
        seq = self.ramps[s_idx][style.color_idx][max(0, min(31, q))]
        return "".join(chr(c) for c in seq)

    def render_micro_legend(self, width, style_idx=0):
        """Rendrer en flerlinjers 2px kalibrert S/H ASCII-fargeproeve for alle 8 maalfarger side om side."""
        s_idx = style_idx % len(self.ramps)
        w = max(240, min(width, 897))
        n_cols = 8
        seg_w = max(24, w // n_cols)
        lines = []
        # 6 rader med ekte 2x2 sjakkbrett-gradient per maalfarge (0:S/H .. 7:Lilla)
        for r in range(6):
            r_shift = (r & 1) * 2
            row_chars = []
            for cid in range(n_cols):
                ramp = self.ramps[s_idx][cid]
                inner = seg_w - 2
                for c in range(inner):
                    q = max(4, min(30, int(4 + 26 * (c / max(1, inner - 1)))))
                    seq = ramp[q]
                    row_chars.append(chr(seq[(c + r_shift) & 3]))
                row_chars.append("  ")
            lines.append("".join(row_chars))
        return "\n".join(lines)
