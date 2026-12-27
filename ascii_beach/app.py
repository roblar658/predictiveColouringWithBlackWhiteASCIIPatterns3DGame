"""Rent svart-hvitt Tkinter-vindu i moerk modus (#000000 / #ffffff) — helt uten blinking.

Stoetter to moduser (byttes med [F]):
  1. Normal modus (3 px, fri zoom 2-16 px): Statisk tegnavstand og tegnfamilier.
  2. Mikro-Farge 2px modus: Zoomer ut til mikroskopisk 2 px skrift, skalerer opp ASCII-rutenettet
     slik at hele skjermen beholder eksakt samme fulle stoerrelse og utsnitt, og manipulerer
     kalibrerte 4-tegns / 2-tegns S/H ASCII-sekvenser for presise, jevne opplevde farger.
"""

import os
import threading
import time
import tkinter as tk
import tkinter.font as tkfont

from .beach_scene import CAMERA_ZONES, BeachScene, pick_camera_zone
from .character import composite_player_into_frame, project_point_to_grid
from .micro_color import MICRO_SEQUENCE_STYLES, MicroColorEngine
from .optical_color import COLOR_PRESETS, GLYPH_FAMILIES, MATERIAL_NAMES, StaticDarkPalette
from .physics import BeachPlayer
from .renderer import bake_beach_zone, load_cached_beach, upscale_framebuffer


class AsciiBeachDarkApp:
    """Interaktiv 3D ASCII-strand i 100% moerk modus (#000000 / #ffffff), null blinking, zoombar."""

    BG = "#000000"
    FG = "#ffffff"
    MICRO_FONT_PX = 2

    def __init__(
        self,
        rows=126,
        font_px=3,
        use_cache=True,
        use_multiprocessing=True,
        img_aspect=1.78,
        start_micro=False,
    ):
        self.normal_rows = rows
        self.rows = rows
        self.default_font_px = font_px
        self.font_px = font_px
        self.saved_normal_font_px = font_px
        self.use_multiprocessing = use_multiprocessing
        self.img_aspect = img_aspect
        self.start_micro = start_micro

        project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        self.cache_dir = os.path.join(project_root, ".cache") if use_cache else None

        self.scene = BeachScene()
        self.player = BeachPlayer(self.scene.get_walkable_boxes())
        self.palette = StaticDarkPalette()
        self.palette.micro_style_count = len(MICRO_SEQUENCE_STYLES)

        # Mikro-Farge 2px modus (zoomer ut til 2px, beholder full skjermstoerrelse + kalibrerte S/H-sekvenser)
        self.micro_mode = False
        self.micro_engine = None
        self.micro_phase_luts = None
        self.micro_luts_ver = -1

        # Valgt materiale for farge-/tegnavstand-/tegntype-manipulasjon (0..5, eller None = ALLE)
        self.selected_mat = 1  # Starter paa "Hav"

        # 4 kameraomrader langs stranden (separate cacher for normal og mikro-2px)
        self.zone_idx = 0
        self.zone_cache_normal = {}
        self.zone_cache_micro = {}
        self.world = None
        self.normal_cols = 0
        self.micro_rows = 0
        self.micro_cols = 0
        self.grid_cols = 0

        # Asynkron baking + soemloes HD-oppgradering av mikro-forhaandsvisning
        self.loading = False
        self.load_token = 0
        self.load_progress = (0, rows, False)
        self.load_error = None
        self.pending_world = None
        self.load_t0 = 0.0
        self.prebake_started_normal = False
        self.prebake_started_micro = False
        self.hd_upgrade_token = 0
        self.hd_upgrade_progress = None  # (zone_idx, done, total) mens HD 2px bakes i bakgrunn
        self.pending_hd_world = None
        self.status_hint = ""
        self.status_hint_until = 0.0

        # Retningslaas ved automatisk kamerabytte
        self.latched_cam_basis = None
        self.latched_move_vec = None

        # Statisk render-buffer (kun oppdatering ved endring eller rundt spilleren -> 0% blinking!)
        self.show_legend = False
        self.cached_base_bytes = None
        self.cached_base_ver = -1
        self.cached_base_zone = -1
        self.cached_base_world = None
        self.cached_base_micro = False
        self.prev_dirty_span = None
        self.keys_down = set()
        self.release_timers = {}
        self.last_frame_t = time.perf_counter()
        self.fps_ema = 30.0
        self.closed = False

        self._build_ui()
        self._bind_events()

    def _build_ui(self):
        self.root = tk.Tk()
        self.root.title("3D ASCII-Strand med Palmer (Moerk Modus, Svart-Hvitt, Null Blinking)")
        self.root.configure(bg=self.BG)

        families = set(tkfont.families(self.root))
        chosen_family = "Courier"
        for cand in ("Consolas", "DejaVu Sans Mono", "Liberation Mono", "Menlo", "Courier New"):
            if cand in families:
                chosen_family = cand
                break
        self.chosen_family = chosen_family

        self.mono_font = tkfont.Font(root=self.root, family=chosen_family, size=-self.font_px)
        self.micro_legend_font = tkfont.Font(root=self.root, family=chosen_family, size=-self.MICRO_FONT_PX)
        self.ui_font = tkfont.Font(root=self.root, family=chosen_family, size=8)
        self.ui_bold = tkfont.Font(root=self.root, family=chosen_family, size=9, weight="bold")
        self.cal_font = tkfont.Font(root=self.root, family=chosen_family, size=8, weight="bold")

        # 1. Topplinje (moerk modus #000000 / #ffffff)
        self.top_bar = tk.Frame(self.root, bg=self.BG, padx=6, pady=3)
        self.top_bar.pack(fill="x")
        self.status_var = tk.StringVar(value="Starter 3D ASCII-strand i moerk modus...")
        self.status_lbl = tk.Label(
            self.top_bar,
            textvariable=self.status_var,
            font=self.ui_bold,
            bg=self.BG,
            fg=self.FG,
            anchor="w",
        )
        self.status_lbl.pack(side="left", fill="x", expand=True)

        # 2. Kontrollrad for fargemanipulasjon via tegnavstand, tegntype og Mikro-Farge 2px modus
        self.ctrl_bar = tk.Frame(self.root, bg=self.BG, padx=6, pady=2)
        self.ctrl_bar.pack(fill="x")
        self.ctrl_buttons = []

        def add_btn(label, cmd):
            b = tk.Button(
                self.ctrl_bar,
                text=label,
                command=cmd,
                font=self.ui_font,
                bg=self.BG,
                fg=self.FG,
                activebackground=self.FG,
                activeforeground=self.BG,
                highlightbackground=self.FG,
                relief="solid",
                bd=1,
                padx=3,
                pady=0,
                cursor="hand2",
                takefocus=0,
            )
            b.pack(side="left", padx=2)
            self.ctrl_buttons.append(b)
            return b

        self.mode_btn = add_btn("[F] Mikro-2px: AV", self._toggle_micro_mode)
        self.mat_btn = add_btn("[Tab] Mat: Hav", self._cycle_material)
        self.col_btn = add_btn("[0-7] Farge: Cyan", lambda: self._step_color(1))
        add_btn("[-Z]", lambda: self._change_spacing(-1))
        self.sp_btn = add_btn("Avst:3", lambda: self._change_spacing(1))
        add_btn("[+X]", lambda: self._change_spacing(1))
        self.glyph_btn = add_btn("[C/V] Tegn: Boelge/Hav", lambda: self._change_glyph(1))
        self.row_btn = add_btn("[L] Rad:1", self._toggle_row_skip)
        add_btn("[K] Forsk", self._toggle_stagger)
        add_btn("[T] Oversikt", self._toggle_legend)
        add_btn("[-Zoom]", lambda: self._set_zoom(-1))
        add_btn("[+Zoom]", lambda: self._set_zoom(1))

        # 3. Hovedlerret i ren 7-bits ASCII paa rent sort bakgrunn
        self.frame = tk.Frame(self.root, bg=self.BG)
        self.frame.pack(fill="both", expand=True)

        self.text = tk.Text(
            self.frame,
            font=self.mono_font,
            bg=self.BG,
            fg=self.FG,
            insertbackground=self.FG,
            selectbackground=self.FG,
            selectforeground=self.BG,
            wrap="none",
            padx=4,
            pady=4,
            spacing1=0,
            spacing2=0,
            spacing3=0,
            borderwidth=0,
            highlightthickness=0,
            cursor="arrow",
        )
        self.vscroll = tk.Scrollbar(self.frame, orient="vertical", command=self.text.yview)
        self.hscroll = tk.Scrollbar(self.frame, orient="horizontal", command=self.text.xview)
        self.text.configure(yscrollcommand=self.vscroll.set, xscrollcommand=self.hscroll.set)
        self.text.grid(row=0, column=0, sticky="nsew")
        self.frame.grid_rowconfigure(0, weight=1)
        self.frame.grid_columnconfigure(0, weight=1)

        # 4. Valgfri statisk oversiktsstripe (normal modus: moenstre; mikro-2px: ekte 2px fargeproever)
        self.legend_frame = tk.Frame(self.root, bg=self.BG, relief="solid", bd=1, padx=4, pady=2)
        self.legend_hdr = tk.Label(
            self.legend_frame,
            text="",
            font=self.cal_font,
            bg=self.BG,
            fg=self.FG,
            justify="left",
            anchor="center",
        )
        self.legend_lbl = tk.Label(
            self.legend_frame,
            text="",
            font=self.cal_font,
            bg=self.BG,
            fg=self.FG,
            justify="left",
            anchor="center",
        )
        self.legend_lbl.pack(fill="x")

        # 5. Bunnlinje med hurtigtaster
        self.bottom_bar = tk.Frame(self.root, bg=self.BG, padx=6, pady=2)
        self.bottom_bar.pack(fill="x")
        self.help_var = tk.StringVar(
            value=(
                "[F] Mikro-Farge 2px  |  [WASD/Piler] Gaa  [Space] Hopp  [Shift] Lop  [Q/E] Kamera  [+/-] Zoom  |  "
                "[Tab] Mat  [0-7] Farge  [Z/X] Avst  [C/V] Sekv/Tegn  [U/J] Styrke  [T] Oversikt  [P] Standard"
            )
        )
        self.help_lbl = tk.Label(
            self.bottom_bar,
            textvariable=self.help_var,
            font=self.ui_font,
            bg=self.BG,
            fg=self.FG,
            anchor="w",
        )
        self.help_lbl.pack(side="left", fill="x", expand=True)

        self._init_grid_dimensions()
        self._refresh_control_labels()

    def _init_grid_dimensions(self):
        """Beregner eksakte rutenett for normal modus og utzoomet 2px modus med lik skjermstoerrelse."""
        ref_px = self.default_font_px if not self.start_micro else max(3, self.default_font_px)
        ref_font = tkfont.Font(root=self.root, family=self.chosen_family, size=-ref_px)
        norm_cw = max(1.0, ref_font.measure("M" * 120) / 120.0)
        norm_lh = max(1.0, float(ref_font.metrics("linespace")))
        char_aspect = max(1.3, min(2.6, norm_lh / norm_cw))
        self.normal_cols = max(120, round(self.normal_rows * self.img_aspect * char_aspect))
        self.grid_cols = self.normal_cols

        # Maal eksakt mikro-2px celle og skaler rutenettet saa pikselstoerrelsen paa skjermen blir HELT LIK
        target_w = self.normal_cols * norm_cw
        target_h = self.normal_rows * norm_lh
        micro_cw = max(1.0, self.micro_legend_font.measure("M" * 120) / 120.0)
        micro_lh = max(1.0, float(self.micro_legend_font.metrics("linespace")))

        self.micro_rows = max(80, min(260, round(target_h / micro_lh)))
        raw_micro_cols = max(240, round(target_w / micro_cw))
        # Juster til micro_cols % 4 == 1 -> stride % 4 == 2 -> perfekt 2x2 sjakkbrett i 4 translate()-kall!
        self.micro_cols = raw_micro_cols - ((raw_micro_cols - 1) % 4)

    def _active_cache(self):
        return self.zone_cache_micro if self.micro_mode else self.zone_cache_normal

    def _active_dims(self):
        if self.micro_mode:
            return self.micro_rows, self.micro_cols
        return self.normal_rows, self.normal_cols

    def _ensure_micro_engine(self):
        if self.micro_engine is None:
            self.micro_engine = MicroColorEngine(self.chosen_family, self.MICRO_FONT_PX)
            self.micro_luts_ver = -1

    def _get_micro_phase_luts(self):
        self._ensure_micro_engine()
        if self.micro_phase_luts is None or self.micro_luts_ver != self.palette.version:
            self.micro_phase_luts = self.micro_engine.build_phase_luts(
                self.palette.styles,
                self.palette.micro_tone_strength,
            )
            self.micro_luts_ver = self.palette.version
        return self.micro_phase_luts

    def _set_hint(self, text, duration=2.8):
        self.status_hint = text
        self.status_hint_until = time.perf_counter() + duration

    def _refresh_legend_widget(self):
        if not self.show_legend:
            return
        if self.micro_mode:
            self._ensure_micro_engine()
            ref_st = self.palette.styles[0 if self.selected_mat is None else self.selected_mat]
            hdr = "  0:Noytral    1:Roed     2:Oransje     3:Gul     4:Groenn     5:Cyan      6:Blaa      7:Lilla  "
            self.legend_hdr.configure(text=hdr)
            if not self.legend_hdr.winfo_ismapped():
                self.legend_hdr.pack(fill="x", before=self.legend_lbl)
            self.legend_lbl.configure(
                font=self.micro_legend_font,
                text=self.micro_engine.render_micro_legend(self.micro_cols, ref_st.micro_style_idx),
            )
        else:
            if self.legend_hdr.winfo_ismapped():
                self.legend_hdr.pack_forget()
            self.legend_lbl.configure(
                font=self.cal_font,
                text=self.palette.render_pattern_legend(112),
            )

    def _refresh_control_labels(self):
        if self.selected_mat is None:
            st = self.palette.styles[0]
            mat_name = "ALLE"
        else:
            st = self.palette.styles[self.selected_mat]
            mat_name = MATERIAL_NAMES[self.selected_mat]
        col_name = COLOR_PRESETS[st.color_idx][0].split(" ")[0]

        if self.micro_mode:
            self.mode_btn.configure(text="[F] Mikro-2px: PA", bg=self.FG, fg=self.BG)
            sp = st.micro_spacing
            stag = st.micro_stagger
            rskip = st.micro_row_skip
            s_name = MICRO_SEQUENCE_STYLES[st.micro_style_idx % len(MICRO_SEQUENCE_STYLES)][0]
            self.glyph_btn.configure(text=f"[C/V] Sekv: {s_name}")
        else:
            self.mode_btn.configure(text="[F] Mikro-2px: AV", bg=self.BG, fg=self.FG)
            sp = st.spacing
            stag = st.stagger
            rskip = st.row_skip
            gl_name = GLYPH_FAMILIES[st.glyph_idx][0]
            self.glyph_btn.configure(text=f"[C/V] Tegn: {gl_name}")

        self.mat_btn.configure(text=f"[Tab] Mat: {mat_name}")
        self.col_btn.configure(text=f"[0-7] Farge: {col_name}")
        self.sp_btn.configure(text=f"Avst:{sp}{'*' if stag else ''}")
        self.row_btn.configure(text=f"[L] Rad:{rskip}")
        self._refresh_legend_widget()

    def _measure_current_cell(self):
        char_w = max(1.0, self.mono_font.measure("M" * 120) / 120.0)
        line_h = max(1.0, float(self.mono_font.metrics("linespace")))
        return char_w, line_h

    def _resize_window(self, cols, rows, char_w, line_h):
        extra_h = 112 + (54 if self.show_legend else 0)
        req_w = int(cols * char_w) + 20
        req_h = int(rows * (line_h + self.palette.v_spacing_px)) + extra_h
        max_w = int(self.root.winfo_screenwidth() * 0.95)
        max_h = int(self.root.winfo_screenheight() * 0.92)
        if req_h > max_h:
            self.vscroll.grid(row=0, column=1, sticky="ns")
        else:
            self.vscroll.grid_forget()
        if req_w > max_w:
            self.hscroll.grid(row=1, column=0, sticky="ew")
        else:
            self.hscroll.grid_forget()
        self.root.geometry(f"{min(req_w, max_w)}x{min(req_h, max_h)}")

    def _bind_events(self):
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)
        self.root.bind("<KeyPress>", self._on_key_press)
        self.root.bind("<KeyRelease>", self._on_key_release)
        self.root.bind("<FocusOut>", self._on_focus_out)
        self.root.bind("<Control-MouseWheel>", self._on_ctrl_wheel)
        self.root.bind("<Control-Button-4>", lambda _e: self._set_zoom(1))
        self.root.bind("<Control-Button-5>", lambda _e: self._set_zoom(-1))

    def _on_ctrl_wheel(self, event):
        if event.delta > 0:
            self._set_zoom(1)
        elif event.delta < 0:
            self._set_zoom(-1)

    @staticmethod
    def _norm_key(keysym):
        k = keysym.lower()
        if k in ("shift_l", "shift_r"):
            return "shift"
        return k

    def _invalidate_static_frame(self):
        self.cached_base_ver = -1

    def _toggle_micro_mode(self):
        """Bytter mellom Normal modus og kalibrert utzoomet 2px Mikro-Farge modus med lik skjermstoerrelse."""
        target_micro = not self.micro_mode
        self._apply_mode(target_micro)

    def _apply_mode(self, enable_micro):
        enable_micro = bool(enable_micro)
        if enable_micro:
            if not self.micro_mode:
                self.saved_normal_font_px = self.font_px
            self._ensure_micro_engine()
            self.micro_mode = True
            self.palette.set_micro_mode(True)
            self.font_px = self.MICRO_FONT_PX
            self.rows = self.micro_rows
            self.grid_cols = self.micro_cols
        else:
            self.micro_mode = False
            self.palette.set_micro_mode(False)
            self.font_px = self.saved_normal_font_px
            self.rows = self.normal_rows
            self.grid_cols = self.normal_cols
            self.hd_upgrade_token += 1
            self.hd_upgrade_progress = None
            self.pending_hd_world = None

        self.mono_font.configure(size=-self.font_px)
        self.text.configure(width=self.grid_cols, height=self.rows)
        char_w, line_h = self._measure_current_cell()
        self._resize_window(self.grid_cols, self.rows, char_w, line_h)
        self._invalidate_static_frame()
        self.prev_dirty_span = None
        self._refresh_control_labels()

        # Hent eller start baking for aktivt kameraomraade i valgt modus
        self.load_token += 1
        self.loading = False
        self.pending_world = None
        self.load_error = None

        cache = self._active_cache()
        cached = cache.get(self.zone_idx)
        if cached is not None:
            self.world = cached
            if self.micro_mode and cached.is_preview:
                self._start_hd_upgrade(self.zone_idx)
            elif self.micro_mode:
                self._start_background_prebake(micro=True)
            return

        # Sjekk disk-cache direkte for oeyeblikkelig lasting (~15 ms)
        disk_fb = load_cached_beach(self.cache_dir, self.rows, self.grid_cols, self.img_aspect, self.zone_idx)
        if disk_fb is not None:
            cache[self.zone_idx] = disk_fb
            self.world = disk_fb
            self._start_background_prebake(micro=self.micro_mode)
            return

        # I Mikro-Farge modus: vis oeyeblikkelig oppskalering fra normal-buffer mens ekte HD bakes i bakgrunn!
        if self.micro_mode:
            norm_fb = self.zone_cache_normal.get(self.zone_idx)
            if norm_fb is not None:
                preview_fb = upscale_framebuffer(norm_fb, self.micro_rows, self.micro_cols)
                self.zone_cache_micro[self.zone_idx] = preview_fb
                self.world = preview_fb
                self._start_hd_upgrade(self.zone_idx)
                return

        self._start_bake(self.zone_idx)

    def _start_hd_upgrade(self, zone_idx):
        """Raytracer skarp 897x168 HD-buffer i bakgrunn og oppgraderer forhaandsvisningen soemloest."""
        self.hd_upgrade_token += 1
        token = self.hd_upgrade_token
        rows = self.micro_rows
        cols = self.micro_cols
        img_aspect = self.img_aspect
        cache_dir = self.cache_dir
        use_mp = self.use_multiprocessing
        self.hd_upgrade_progress = (zone_idx, 0, rows)
        self.pending_hd_world = None

        def progress_cb(done, total, from_cache=False):
            if token == self.hd_upgrade_token:
                self.hd_upgrade_progress = (zone_idx, done, total)

        def worker():
            try:
                fb = bake_beach_zone(
                    rows=rows,
                    cols=cols,
                    img_aspect=img_aspect,
                    zone_idx=zone_idx,
                    cache_dir=cache_dir,
                    use_multiprocessing=use_mp,
                    progress_cb=progress_cb,
                )
                if not self.closed and token == self.hd_upgrade_token:
                    self.zone_cache_micro[zone_idx] = fb
                    self.pending_hd_world = fb
                    self.hd_upgrade_progress = None
            except Exception:
                if token == self.hd_upgrade_token:
                    self.hd_upgrade_progress = None

        threading.Thread(target=worker, daemon=True).start()

    def _cycle_material(self):
        if self.selected_mat is None:
            self.selected_mat = 0
        elif self.selected_mat >= 5:
            self.selected_mat = None
        else:
            self.selected_mat += 1
        self._refresh_control_labels()

    def _set_target_color(self, color_idx):
        if self.selected_mat is None:
            self.palette.set_all_colors(color_idx)
        else:
            self.palette.set_material_color(self.selected_mat, color_idx)
        self._invalidate_static_frame()
        self._refresh_control_labels()

    def _step_color(self, delta):
        ref = 0 if self.selected_mat is None else self.selected_mat
        nxt = (self.palette.styles[ref].color_idx + delta) % len(COLOR_PRESETS)
        self._set_target_color(nxt)

    def _change_spacing(self, delta):
        self.palette.adjust_spacing(self.selected_mat, delta)
        self._invalidate_static_frame()
        self._refresh_control_labels()

    def _change_v_spacing(self, delta):
        self.palette.v_spacing_px = max(0, min(4, self.palette.v_spacing_px + delta))
        self.text.configure(spacing2=self.palette.v_spacing_px)
        self._refresh_control_labels()
        if self.world is not None:
            char_w, line_h = self._measure_current_cell()
            self._resize_window(self.world.cols, self.world.rows, char_w, line_h)

    def _change_glyph(self, delta):
        self.palette.cycle_glyph(self.selected_mat, delta)
        self._invalidate_static_frame()
        self._refresh_control_labels()

    def _toggle_stagger(self):
        self.palette.toggle_stagger(self.selected_mat)
        self._invalidate_static_frame()
        self._refresh_control_labels()

    def _toggle_row_skip(self):
        self.palette.toggle_row_skip(self.selected_mat)
        self._invalidate_static_frame()
        self._refresh_control_labels()

    def _toggle_legend(self):
        self.show_legend = not self.show_legend
        if self.show_legend:
            self._refresh_legend_widget()
            self.legend_frame.pack(fill="x", before=self.bottom_bar, padx=6, pady=2)
        else:
            self.legend_frame.pack_forget()
        if self.world is not None:
            char_w, line_h = self._measure_current_cell()
            self._resize_window(self.world.cols, self.world.rows, char_w, line_h)

    def _set_zoom(self, delta):
        if self.micro_mode:
            self._set_hint("Mikro-Farge er laast til 2px (trykk [F] for fri zoom 2-16px)")
            return
        if delta == 0:
            self.font_px = self.default_font_px
        else:
            self.font_px = max(2, min(16, self.font_px + delta))
        self.saved_normal_font_px = self.font_px
        self.mono_font.configure(size=-self.font_px)
        if self.world is not None:
            char_w, line_h = self._measure_current_cell()
            self._resize_window(self.world.cols, self.world.rows, char_w, line_h)

    def _on_key_press(self, event):
        k = self._norm_key(event.keysym)
        pending = self.release_timers.pop(k, None)
        if pending is not None:
            try:
                self.root.after_cancel(pending)
            except Exception:
                pass

        is_fresh = k not in self.keys_down
        self.keys_down.add(k)

        if k == "space" and is_fresh:
            self.player.request_jump()
        elif k == "escape":
            self._on_close()
        elif is_fresh:
            if k == "tab":
                self._cycle_material()
                return "break"
            elif k == "f":
                self._toggle_micro_mode()
            elif k in ("0", "1", "2", "3", "4", "5", "6", "7"):
                self._set_target_color(int(k))
            elif k in ("z", "bracketleft"):
                self._change_spacing(-1)
            elif k in ("x", "bracketright"):
                self._change_spacing(1)
            elif k in ("n", "semicolon"):
                self._change_v_spacing(-1)
            elif k in ("m", "apostrophe"):
                self._change_v_spacing(1)
            elif k == "k":
                self._toggle_stagger()
            elif k == "l":
                self._toggle_row_skip()
            elif k == "comma":
                self.palette.adjust_col_phase(self.selected_mat, -1)
                self._invalidate_static_frame()
                self._refresh_control_labels()
            elif k == "period":
                self.palette.adjust_col_phase(self.selected_mat, 1)
                self._invalidate_static_frame()
                self._refresh_control_labels()
            elif k == "c":
                self._change_glyph(-1)
            elif k == "v":
                self._change_glyph(1)
            elif k == "u":
                self.palette.adjust_strength(0.10)
                self._invalidate_static_frame()
                self._refresh_control_labels()
            elif k == "j":
                self.palette.adjust_strength(-0.10)
                self._invalidate_static_frame()
                self._refresh_control_labels()
            elif k == "t":
                self._toggle_legend()
            elif k == "p":
                self.palette.reset_beach_defaults()
                self.text.configure(spacing2=0)
                self._invalidate_static_frame()
                self._refresh_control_labels()
            elif k == "q":
                self._switch_to_zone((self.zone_idx - 1) % len(CAMERA_ZONES))
            elif k == "e":
                self._switch_to_zone((self.zone_idx + 1) % len(CAMERA_ZONES))
            elif k in ("plus", "equal", "kp_add"):
                self._set_zoom(1)
            elif k in ("minus", "kp_subtract"):
                self._set_zoom(-1)
            elif k == "home":
                self._set_zoom(0)
            elif k == "r":
                self.player.reset()
                self.latched_cam_basis = None
                self.latched_move_vec = None
                self._switch_to_zone(0)

    def _on_key_release(self, event):
        k = self._norm_key(event.keysym)
        old = self.release_timers.pop(k, None)
        if old is not None:
            try:
                self.root.after_cancel(old)
            except Exception:
                pass

        def _finish_release(key=k):
            self.release_timers.pop(key, None)
            self.keys_down.discard(key)

        self.release_timers[k] = self.root.after(28, _finish_release)

    def _on_focus_out(self, _event):
        for tid in list(self.release_timers.values()):
            try:
                self.root.after_cancel(tid)
            except Exception:
                pass
        self.release_timers.clear()
        self.keys_down.clear()

    def _start_background_prebake(self, micro=False):
        if micro:
            if self.prebake_started_micro:
                return
            self.prebake_started_micro = True
            rows, cols = self.micro_rows, self.micro_cols
            target_cache = self.zone_cache_micro
        else:
            if self.prebake_started_normal:
                return
            self.prebake_started_normal = True
            rows, cols = self.normal_rows, self.normal_cols
            target_cache = self.zone_cache_normal

        img_aspect = self.img_aspect
        cache_dir = self.cache_dir
        use_mp = self.use_multiprocessing
        cpu_cnt = os.cpu_count() or 1
        bg_workers = max(1, min(4, cpu_cnt - 1))

        def prebake_worker():
            for z in range(len(CAMERA_ZONES)):
                if self.closed:
                    return
                existing = target_cache.get(z)
                if existing is not None and not existing.is_preview:
                    continue
                try:
                    fb = bake_beach_zone(
                        rows=rows,
                        cols=cols,
                        img_aspect=img_aspect,
                        zone_idx=z,
                        cache_dir=cache_dir,
                        use_multiprocessing=use_mp,
                        max_workers=bg_workers,
                    )
                    if not self.closed:
                        target_cache[z] = fb
                except Exception:
                    pass

        threading.Thread(target=prebake_worker, daemon=True).start()

    def _switch_to_zone(self, new_zone):
        if new_zone == self.zone_idx and self.world is not None and not self.loading:
            return
        if self.world is not None:
            self.latched_cam_basis = (self.world.cam["right"], self.world.cam["fwd"])

        self.zone_idx = new_zone
        cache = self._active_cache()
        cached = cache.get(new_zone)
        if cached is not None:
            self.loading = False
            self.world = cached
            self._invalidate_static_frame()
            self.prev_dirty_span = None
            if self.micro_mode and cached.is_preview:
                self._start_hd_upgrade(new_zone)
            return

        rows, cols = self._active_dims()
        disk_fb = load_cached_beach(self.cache_dir, rows, cols, self.img_aspect, new_zone)
        if disk_fb is not None:
            cache[new_zone] = disk_fb
            self.loading = False
            self.world = disk_fb
            self._invalidate_static_frame()
            self.prev_dirty_span = None
            return

        if self.micro_mode:
            norm_fb = self.zone_cache_normal.get(new_zone)
            if norm_fb is not None:
                preview_fb = upscale_framebuffer(norm_fb, self.micro_rows, self.micro_cols)
                self.zone_cache_micro[new_zone] = preview_fb
                self.loading = False
                self.world = preview_fb
                self._invalidate_static_frame()
                self.prev_dirty_span = None
                self._start_hd_upgrade(new_zone)
                return

        self._start_bake(new_zone)

    def _start_bake(self, zone_idx):
        self.load_token += 1
        token = self.load_token
        self.hd_upgrade_token += 1
        self.hd_upgrade_progress = None
        self.pending_hd_world = None
        bake_micro = self.micro_mode
        rows, cols = self._active_dims()
        self.rows = rows
        self.grid_cols = cols
        self.loading = True
        self.pending_world = None
        self.load_error = None
        self.load_t0 = time.perf_counter()

        char_w, line_h = self._measure_current_cell()
        self._resize_window(cols, rows, char_w, line_h)

        self.load_progress = (0, rows, False)
        self.text.configure(state="normal", width=cols, height=rows)
        self.text.delete("1.0", "end")
        zname = CAMERA_ZONES[zone_idx][0]
        mode_tag = "MIKRO-2PX" if bake_micro else "3D-strand"
        self.status_var.set(f"Raytracer {mode_tag} ({zname}, {cols}x{rows} ASCII)... 0%")
        self.text.configure(state="disabled")

        img_aspect = self.img_aspect
        cache_dir = self.cache_dir
        use_mp = self.use_multiprocessing

        def progress_cb(done, total, from_cache=False):
            if token == self.load_token:
                self.load_progress = (done, total, from_cache)

        def worker():
            try:
                fb = bake_beach_zone(
                    rows=rows,
                    cols=cols,
                    img_aspect=img_aspect,
                    zone_idx=zone_idx,
                    cache_dir=cache_dir,
                    use_multiprocessing=use_mp,
                    progress_cb=progress_cb,
                )
                if token == self.load_token:
                    self.pending_world = (bake_micro, fb)
            except Exception as exc:
                if token == self.load_token:
                    self.load_error = str(exc)

        threading.Thread(target=worker, daemon=True).start()

    def _tick(self):
        if self.closed or not self.root.winfo_exists():
            return

        now = time.perf_counter()
        dt = now - self.last_frame_t
        self.last_frame_t = now
        if dt > 1e-4:
            inst_fps = min(60.0, 1.0 / dt)
            self.fps_ema = self.fps_ema * 0.85 + inst_fps * 0.15

        # Sjekk om bakgrunns-HD-oppgradering for Mikro-Farge 2px er ferdig
        if self.pending_hd_world is not None:
            hd_fb = self.pending_hd_world
            self.pending_hd_world = None
            if self.micro_mode and hd_fb.zone_idx == self.zone_idx:
                self.world = hd_fb
                self._invalidate_static_frame()
                self.prev_dirty_span = None
                self._start_background_prebake(micro=True)

        if self.loading:
            if self.load_error is not None:
                self.loading = False
                self.status_var.set(f"Feil ved rendring: {self.load_error}")
            elif self.pending_world is not None:
                bake_micro, fb = self.pending_world
                self.pending_world = None
                if bake_micro == self.micro_mode:
                    self._active_cache()[fb.zone_idx] = fb
                    self.world = fb
                    self._invalidate_static_frame()
                    self.prev_dirty_span = None
                    self.loading = False
                    self._start_background_prebake(micro=bake_micro)
            else:
                done, total, _ = self.load_progress
                pct = int(100 * done / max(1, total))
                elapsed = now - self.load_t0
                zname = CAMERA_ZONES[self.zone_idx][0]
                self.status_var.set(f"Raytracer 3D-strand ({zname}): {pct}% ({elapsed:.1f}s) — lagres i .cache")
            self.root.after(26, self._tick)
            return

        if self.world is not None:
            move_right = (1.0 if ("d" in self.keys_down or "right" in self.keys_down) else 0.0) - (
                1.0 if ("a" in self.keys_down or "left" in self.keys_down) else 0.0
            )
            move_fwd = (1.0 if ("w" in self.keys_down or "up" in self.keys_down) else 0.0) - (
                1.0 if ("s" in self.keys_down or "down" in self.keys_down) else 0.0
            )
            sprint = "shift" in self.keys_down
            jump_held = "space" in self.keys_down

            cur_vec = (move_right, move_fwd)
            if self.latched_cam_basis is not None:
                if cur_vec == (0.0, 0.0) or (self.latched_move_vec is not None and cur_vec != self.latched_move_vec):
                    self.latched_cam_basis = None
                    self.latched_move_vec = None
                elif self.latched_move_vec is None:
                    self.latched_move_vec = cur_vec

            if self.latched_cam_basis is not None:
                cam_right, cam_fwd = self.latched_cam_basis
            else:
                cam_right, cam_fwd = self.world.cam["right"], self.world.cam["fwd"]

            self.player.step(dt, move_right, move_fwd, sprint, jump_held, cam_right, cam_fwd)

            # Automatisk kamerabytte ved skjermkanten
            pr_p = project_point_to_grid(
                self.player.x, self.player.y + 1.1, self.player.z,
                self.world.cam, self.world.rows, self.world.cols, self.world.img_aspect,
            )
            pcol = pr_p[0] if pr_p is not None else None
            nxt_zone = pick_camera_zone(self.zone_idx, self.player.x, self.player.z, pcol, self.world.cols)
            if nxt_zone != self.zone_idx:
                self._switch_to_zone(nxt_zone)
                if self.loading:
                    self.root.after(24, self._tick)
                    return

            phase_luts = self._get_micro_phase_luts() if self.micro_mode else None

            # Statisk C-rask bakgrunnsbuffer — regenereres KUN ved endret palett/avstand/kamera/modus (NULL blinking!)
            need_full = (
                self.cached_base_bytes is None
                or self.cached_base_ver != self.palette.version
                or self.cached_base_zone != self.world.zone_idx
                or self.cached_base_world is not self.world
                or self.cached_base_micro != self.micro_mode
            )
            if need_full:
                packed = self.world.ensure_packed(self.palette)
                if self.micro_mode:
                    self.cached_base_bytes = self.micro_engine.translate_frame(packed, phase_luts)
                else:
                    self.cached_base_bytes = packed.translate(self.palette.get_lut())
                self.cached_base_ver = self.palette.version
                self.cached_base_zone = self.world.zone_idx
                self.cached_base_world = self.world
                self.cached_base_micro = self.micro_mode

            frame_bytes = bytearray(self.cached_base_bytes)

            # Tegn 3D-strandfiguren direkte inn i frame_bytes med Z-buffer
            span = composite_player_into_frame(
                player=self.player,
                cam=self.world.cam,
                rows=self.world.rows,
                cols=self.world.cols,
                img_aspect=self.world.img_aspect,
                world_lum=self.world.lum,
                world_z=self.world.zbuf,
                frame_bytes=frame_bytes,
                palette=self.palette,
                phase_luts=phase_luts,
            )

            if need_full:
                self.text.configure(state="normal")
                self.text.replace("1.0", "end", frame_bytes[:-1].decode("ascii"))
                self.text.configure(state="disabled")
                self.prev_dirty_span = span
            else:
                # Oppdater KUN radene rundt figuren -> 100% stabilt bilde uten noen blinking!
                stride = self.world.cols + 1
                if span is not None and self.prev_dirty_span is not None:
                    u0 = min(span[0], self.prev_dirty_span[0])
                    u1 = max(span[1], self.prev_dirty_span[1])
                elif span is not None:
                    u0, u1 = span
                elif self.prev_dirty_span is not None:
                    u0, u1 = self.prev_dirty_span
                else:
                    u0, u1 = None, None

                if u0 is not None:
                    slice_bytes = frame_bytes[u0 * stride : (u1 + 1) * stride - 1]
                    self.text.configure(state="normal")
                    self.text.replace(f"{u0 + 1}.0", f"{u1 + 1}.end", slice_bytes.decode("ascii"))
                    self.text.configure(state="disabled")
                self.prev_dirty_span = span

            st = self.palette.styles[0 if self.selected_mat is None else self.selected_mat]
            mat_lbl = "ALLE" if self.selected_mat is None else MATERIAL_NAMES[self.selected_mat]
            col_lbl = COLOR_PRESETS[st.color_idx][0]
            zname = CAMERA_ZONES[self.zone_idx][0]
            cache_cnt = sum(1 for fb in self._active_cache().values() if not fb.is_preview)

            if now < self.status_hint_until and self.status_hint:
                self.status_var.set(self.status_hint)
            elif self.micro_mode:
                cal_tag = "GDI-Kalibrert" if self.micro_engine.is_live_calibrated else "Consolas-2px"
                seq_txt = self.micro_engine.sample_sequence_text(st)
                hd_txt = ""
                if self.hd_upgrade_progress is not None and self.hd_upgrade_progress[0] == self.zone_idx:
                    _, d_hd, t_hd = self.hd_upgrade_progress
                    hd_txt = f" | HD:{int(100 * d_hd / max(1, t_hd))}%"
                elif self.world.is_preview:
                    hd_txt = " | Forhaandsvisning"
                self.status_var.set(
                    f"MIKRO-FARGE 2PX ({cal_tag}) | {zname} ({cache_cnt}/4) | {self.world.cols}x{self.world.rows} (2px){hd_txt} | "
                    f"Mat:{mat_lbl} -> {col_lbl} (Sekv:'{seq_txt}' Styrke:{int(self.palette.micro_tone_strength*100)}%) | {self.fps_ema:.0f} FPS"
                )
            else:
                gl_lbl = GLYPH_FAMILIES[st.glyph_idx][0]
                self.status_var.set(
                    f"3D STRAND (MOERK MODUS) | {zname} ({cache_cnt}/4) | {self.world.cols}x{self.world.rows} ({self.font_px}px) | "
                    f"Mat:{mat_lbl} -> {col_lbl} (Avst:{st.spacing} Rad:{st.row_skip} Tegn:{gl_lbl}) | {self.fps_ema:.0f} FPS"
                )

        self.root.after(24, self._tick)

    def _on_close(self):
        self.closed = True
        for tid in list(self.release_timers.values()):
            try:
                self.root.after_cancel(tid)
            except Exception:
                pass
        self.release_timers.clear()
        self.root.destroy()

    def run(self):
        if self.start_micro:
            self.root.after(15, lambda: self._apply_mode(True))
        else:
            self.root.after(15, lambda: self._start_bake(0))
        self.root.after(40, self._tick)
        self.root.mainloop()
