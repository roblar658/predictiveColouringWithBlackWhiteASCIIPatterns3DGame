"""Statisk svart-hvitt fargemotor i moerk modus (#000000 bakgrunn, #ffffff tegn) — helt uten blinking.

Opplevde fargetoner og materialkontraster manipuleres utelukkende gjennom:
  - Avstand mellom tegn (horisontal spalteavstand 1..6, kolonnefase, radforskyvning, vertikal linjeavstand)
  - Type tegn (8 rene 7-bits ASCII tegnfamilier med ulik strekretning og tetthet)
  - Statisk romfrekvens- og kontrastkurve per materiale

ALT er 100% rent svart (#000000) og hvitt (#ffffff) med null blinking.
"""

from .math3d import clamp01

# Material-ID-er i 3D-strandscenen (passer i 3 bit -> pakket byte = (mat << 5) | lum5)
MAT_SKY = 0
MAT_OCEAN = 1
MAT_SAND = 2
MAT_FRONDS = 3
MAT_WOOD = 4
MAT_PLAYER = 5

MATERIAL_NAMES = (
    "Himmel",
    "Hav",
    "Sand",
    "Palmeblader",
    "Stammer/Tre",
    "Figur",
)

# 8 rene 7-bits ASCII tegnfamilier ("type tegn") fra morkest/spinklest til lysest/tettest
GLYPH_FAMILIES = (
    ("Full 70-tegn", " .'`^\",:;Il!i><~+_-?][}{1)(|\\/tfjrxnuvczXYUJCLQ0OZmwqpdbkhao*#MW&8%B@$"),
    ("Horisontal",   " .'`-_~=+*#=%@@"),
    ("Vertikal",     " .,:;!i|Il1[]H#"),
    ("Diagonal",     " .,:;/\\vYxXzNW#"),
    ("Punkt/Sand",   " .'`^,:;oO0*8#@"),
    ("Boelge/Hav",   " .~-_=<>~+*%&#@"),
    ("Blokk/Tett",   " .:+*#%8&BWM@@@"),
    ("Gitter",       " .:-+|=x#HMNW@$"),
)

# 8 statiske maalfarger ("onsket farge") helt uten blinking:
#   (navn, default_spacing, default_stagger, default_row_skip, default_glyph_idx, gamma, bias)
#
# Paa moerk bakgrunn (#000000) kombinerer hver maalfarge en distinkt statisk
# tegnavstand, strekretning (tegntype), radforskyvning og kontrastkurve:
#   - Roed / Varm  : Tett horisontal skravering (spacing 1, horisontale tegn, dyp kontrast)
#   - Oransje      : Middels tett blokk/bark-moenster (spacing 2, rett gitter)
#   - Gul (Sol)    : Lys punkt-stippling med forskyvning (spacing 2, stagger, hoy lysstyrke)
#   - Groenn       : Diagonal bladskravering med forskyvning (spacing 2, diagonal, balansert)
#   - Cyan (Lagune): Luftige boelgelinjer (spacing 3, stagger, boelgetegn)
#   - Blaa (Hav)   : Brede vertikale spalter (spacing 3, vertikale tegn, dempet rolig tone)
#   - Lilla        : Kryssgitter med radskifte (spacing 2, gittertegn, lavere gamma)
COLOR_PRESETS = (
    ("Noytral (S/H)",  1, 0, 1, 0, 1.00,  0.00),
    ("Roed (Varm)",    1, 0, 1, 1, 0.85,  0.06),
    ("Oransje",        2, 0, 1, 6, 0.92,  0.04),
    ("Gul (Sol)",      2, 1, 1, 4, 0.78,  0.14),
    ("Groenn (Palme)", 2, 1, 1, 3, 0.95,  0.02),
    ("Cyan (Lagune)",  3, 1, 1, 5, 0.90,  0.05),
    ("Blaa (Hav)",     3, 0, 1, 2, 1.15, -0.08),
    ("Lilla",          2, 1, 2, 7, 1.05, -0.03),
)

# Standard moerk-modus oppsett for 3D-stranden (alt i statisk svart-hvitt)
DEFAULT_MATERIAL_COLORS = {
    MAT_SKY: 6,     # Blaa (vertikale tegn, spacing 3, dempet rolig nattehimmel/skumring)
    MAT_OCEAN: 5,   # Cyan (boelgetegn, spacing 3, forskyvet)
    MAT_SAND: 3,    # Gul (punkt/sand-tegn, spacing 2, varm lys sand)
    MAT_FRONDS: 4,  # Groenn (diagonale bladtegn, spacing 2, forskyvet)
    MAT_WOOD: 2,    # Oransje (tette blokk-/barktegn, spacing 2)
    MAT_PLAYER: 1,  # Roed (horisontale tegn, spacing 1 — skarp lesbar silhuett)
}

# Materialspesifikk grunnskalering for balansert og behagelig moerk modus (unngaar blendende hvit himmel)
DARK_MODE_MAT_SCALE = (
    0.46,  # MAT_SKY: dempet, rolig himmel med synlige skyer og solglod
    0.88,  # MAT_OCEAN: dype boelgedaler og skarpe refleksjoner/skum
    0.86,  # MAT_SAND: lys, skulpturell sandstrand
    0.96,  # MAT_FRONDS: skarpe palmeblader
    0.92,  # MAT_WOOD: tydelige stammer, brygge og strandhytte
    1.00,  # MAT_PLAYER: klar og synlig 3D-figur
)

# Pakkede byte-koder i skjermbufferen:
#   0..191 : (mat << 5) | lum5  (aktivt ASCII-tegn for materiale mat in 0..5, lum5 in 0..31)
#   192    : mellomrom (' ') for tegnavstand/gap
#   255    : linjeskift ('\n')
GAP_CODE = 192
NEWLINE_CODE = 255


class MaterialStyle:
    """Statisk konfigurasjon av maalfarge, tegnavstand og tegntype for ett 3D-materiale."""

    __slots__ = (
        "mat_id",
        "color_idx",
        "spacing",
        "stagger",
        "row_skip",
        "col_phase",
        "glyph_idx",
        "micro_spacing",
        "micro_stagger",
        "micro_row_skip",
        "micro_col_phase",
        "micro_style_idx",
    )

    def __init__(self, mat_id, color_idx):
        self.mat_id = mat_id
        self.col_phase = 0
        self.micro_spacing = 1
        self.micro_stagger = 0
        self.micro_row_skip = 1
        self.micro_col_phase = 0
        self.micro_style_idx = 0
        self.apply_color_preset(color_idx)

    def apply_color_preset(self, color_idx):
        self.color_idx = color_idx % len(COLOR_PRESETS)
        _, def_sp, def_st, def_rs, def_gl, _, _ = COLOR_PRESETS[self.color_idx]
        self.spacing = def_sp
        self.stagger = def_st
        self.row_skip = def_rs
        self.glyph_idx = def_gl
        self.col_phase = 0

    def reset_micro_defaults(self):
        self.micro_spacing = 1
        self.micro_stagger = 0
        self.micro_row_skip = 1
        self.micro_col_phase = 0
        self.micro_style_idx = 0


class StaticDarkPalette:
    """Bygger statiske 256-bytes C-translate-tabeller for normal modus og Mikro-Farge 2px modus."""

    def __init__(self):
        self.styles = [
            MaterialStyle(m, DEFAULT_MATERIAL_COLORS[m])
            for m in range(6)
        ]
        self.micro_mode = False
        self.tone_strength = 0.70        # Styrke paa kontrast-/lysstyrkepreg i normal modus (0.0..1.0)
        self.micro_tone_strength = 1.00  # Fargemetning i Mikro-Farge 2px modus (0.0 = S/H .. 1.0 = maks farge)
        self.v_spacing_px = 0            # Vertikal linjeavstand i piksler (0..4)
        self.micro_style_count = 5       # Antall sekvensstrategier i Mikro-Farge modus
        self.version = 1
        self.spacing_version = 1
        self._lut = bytes([32] * 256)
        self.rebuild_lut()

    def set_micro_mode(self, enabled):
        enabled = bool(enabled)
        if self.micro_mode != enabled:
            self.micro_mode = enabled
            self.spacing_version += 1
            self.version += 1

    def set_material_color(self, mat_id, color_idx):
        self.styles[mat_id].apply_color_preset(color_idx)
        self.spacing_version += 1
        self.rebuild_lut()

    def set_all_colors(self, color_idx):
        for st in self.styles:
            st.apply_color_preset(color_idx)
        self.spacing_version += 1
        self.rebuild_lut()

    def reset_beach_defaults(self):
        for m in range(6):
            self.styles[m].apply_color_preset(DEFAULT_MATERIAL_COLORS[m])
            self.styles[m].reset_micro_defaults()
        self.tone_strength = 0.70
        self.micro_tone_strength = 1.00
        self.v_spacing_px = 0
        self.spacing_version += 1
        self.rebuild_lut()

    def adjust_spacing(self, mat_id, delta):
        targets = self.styles if mat_id is None else (self.styles[mat_id],)
        if self.micro_mode:
            for st in targets:
                st.micro_spacing = max(1, min(6, st.micro_spacing + delta))
        else:
            for st in targets:
                st.spacing = max(1, min(6, st.spacing + delta))
        self.spacing_version += 1
        self.rebuild_lut()

    def adjust_col_phase(self, mat_id, delta):
        targets = self.styles if mat_id is None else (self.styles[mat_id],)
        if self.micro_mode:
            for st in targets:
                st.micro_col_phase = (st.micro_col_phase + delta) % 4
        else:
            for st in targets:
                st.col_phase = (st.col_phase + delta) % max(1, st.spacing)
        self.spacing_version += 1
        self.rebuild_lut()

    def toggle_stagger(self, mat_id):
        targets = self.styles if mat_id is None else (self.styles[mat_id],)
        if self.micro_mode:
            for st in targets:
                st.micro_stagger = 1 - st.micro_stagger
        else:
            for st in targets:
                st.stagger = 1 - st.stagger
        self.spacing_version += 1
        self.rebuild_lut()

    def toggle_row_skip(self, mat_id):
        targets = self.styles if mat_id is None else (self.styles[mat_id],)
        if self.micro_mode:
            for st in targets:
                st.micro_row_skip = 2 if st.micro_row_skip == 1 else 1
        else:
            for st in targets:
                st.row_skip = 2 if st.row_skip == 1 else 1
        self.spacing_version += 1
        self.rebuild_lut()

    def cycle_glyph(self, mat_id, delta):
        targets = self.styles if mat_id is None else (self.styles[mat_id],)
        if self.micro_mode:
            n = max(1, self.micro_style_count)
            for st in targets:
                st.micro_style_idx = (st.micro_style_idx + delta) % n
        else:
            n = len(GLYPH_FAMILIES)
            for st in targets:
                st.glyph_idx = (st.glyph_idx + delta) % n
        self.rebuild_lut()

    def adjust_strength(self, delta):
        if self.micro_mode:
            self.micro_tone_strength = max(0.0, min(1.0, round(self.micro_tone_strength + delta, 2)))
            self.version += 1
        else:
            self.tone_strength = max(0.0, min(1.0, round(self.tone_strength + delta, 2)))
            self.rebuild_lut()

    def rebuild_lut(self):
        """Bygger statisk 256-bytes LUT (0 = sort bakgrunn ' ', 31 = lysest hvitt tegn)."""
        tbl = bytearray([32] * 256)
        tbl[GAP_CODE] = 32       # Rent sort mellomrom (' ') mellom tegn
        tbl[NEWLINE_CODE] = 10   # '\n'

        s = self.tone_strength
        for m in range(6):
            st = self.styles[m]
            _, _, _, _, _, gamma, bias = COLOR_PRESETS[st.color_idx]
            ramp = GLYPH_FAMILIES[st.glyph_idx][1]
            rmax = len(ramp) - 1
            mat_scale = DARK_MODE_MAT_SCALE[m]

            eff_gamma = 1.0 + (gamma - 1.0) * s
            eff_bias = bias * s

            for q in range(32):
                base_l = (q / 31.0) * mat_scale
                curved = (base_l ** eff_gamma) if base_l > 0.0 else 0.0
                l_val = clamp01(curved + eff_bias)
                ci = int(l_val * rmax + 0.5)
                tbl[(m << 5) | q] = ord(ramp[ci])

        self._lut = bytes(tbl)
        self.version += 1

    def get_lut(self):
        return self._lut

    def pack_spaced_buffer(self, lum_bytes, mat_bytes, rows, cols):
        """Pakker lysstyrke + material + tegnavstand (horisontal spalte, fase, forskyvning og radskifte)."""
        out = bytearray((cols + 1) * rows)
        if self.micro_mode:
            spacings = [st.micro_spacing for st in self.styles]
            staggers = [st.micro_stagger for st in self.styles]
            row_skips = [st.micro_row_skip for st in self.styles]
            col_phases = [st.micro_col_phase for st in self.styles]
        else:
            spacings = [st.spacing for st in self.styles]
            staggers = [st.stagger for st in self.styles]
            row_skips = [st.row_skip for st in self.styles]
            col_phases = [st.col_phase for st in self.styles]

        dense_all = all(sp == 1 for sp in spacings) and all(rs == 1 for rs in row_skips)
        dst = 0
        src = 0
        if dense_all:
            for _r in range(rows):
                for _c in range(cols):
                    out[dst] = (mat_bytes[src] << 5) | (lum_bytes[src] >> 3)
                    src += 1
                    dst += 1
                out[dst] = NEWLINE_CODE
                dst += 1
            return bytes(out)

        for r in range(rows):
            r_par = r & 1
            for c in range(cols):
                m = mat_bytes[src]
                if row_skips[m] > 1 and r_par == 1:
                    out[dst] = GAP_CODE
                else:
                    sp = spacings[m]
                    if sp > 1 and ((c + col_phases[m] + r_par * staggers[m]) % sp) != 0:
                        out[dst] = GAP_CODE
                    else:
                        out[dst] = (m << 5) | (lum_bytes[src] >> 3)
                src += 1
                dst += 1
            out[dst] = NEWLINE_CODE
            dst += 1
        return bytes(out)

    def render_pattern_legend(self, width):
        """Statisk svart-hvitt ASCII-oversikt over alle 7 maalfarge-moenstrene (avstand + tegntype, null blinking)."""
        w = max(63, min(width, 168))
        n_cols = 7
        seg_w = max(9, w // n_cols)
        header = []
        row1 = []
        row2 = []

        for i in range(1, 8):
            name, sp, stag, rskip, gidx, gamma, bias = COLOR_PRESETS[i]
            short = f"{i}:{name.split(' ')[0][:seg_w - 4]}"
            header.append(short.center(seg_w - 1) + "|")
            ramp = GLYPH_FAMILIES[gidx][1]
            rmax = len(ramp) - 1
            # Vis en liten horisontal lysstyrkegradient med maalfargens eksakte avstand og tegntype
            r1_chars = []
            r2_chars = []
            inner = seg_w - 1
            for c in range(inner):
                t = 0.28 + 0.68 * (c / max(1, inner - 1))
                l_val = clamp01((t ** gamma) + bias * self.tone_strength)
                ch = ramp[int(l_val * rmax + 0.5)]
                r1_chars.append(ch if (c % sp == 0) else " ")
                if rskip > 1:
                    r2_chars.append(" ")
                else:
                    r2_chars.append(ch if ((c + stag) % sp == 0) else " ")
            row1.append("".join(r1_chars) + "|")
            row2.append("".join(r2_chars) + "|")

        return "\n".join(["".join(header), "".join(row1), "".join(row2)])
