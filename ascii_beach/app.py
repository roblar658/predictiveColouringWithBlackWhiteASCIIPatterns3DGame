"""Rent svart-hvitt Tkinter-vindu i moerk modus (#000000 / #ffffff) — helt uten blinking.

Opplevde fargetoner og teksturer paa himmel, hav, sand, palmeblader, stammer og figur
manipuleres kun ved hjelp av avstand mellom tegn, forskyvning og type ASCII-tegn.
"""

import os
import threading
import time
import tkinter as tk
import tkinter.font as tkfont

from .beach_scene import CAMERA_ZONES, BeachScene, pick_camera_zone
from .character import composite_player_into_frame, project_point_to_grid
from .optical_color import COLOR_PRESETS, GLYPH_FAMILIES, MATERIAL_NAMES, StaticDarkPalette
from .physics import BeachPlayer
from .renderer import bake_beach_zone


class AsciiBeachDarkApp:
    """Interaktiv 3D ASCII-strand i 100% moerk modus (#000000 / #ffffff), null blinking, zoombar."""

    BG = "#000000"
    FG = "#ffffff"

    def __init__(
        self,
        rows=126,
        font_px=3,
        use_cache=True,
        use_multiprocessing=True,
        img_aspect=1.78,
    ):
        self.rows = rows
        self.default_font_px = font_px
        self.font_px = font_px
        self.use_multiprocessing = use_multiprocessing
        self.img_aspect = img_aspect

        project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        self.cache_dir = os.path.join(project_root, ".cache") if use_cache else None

        self.scene = BeachScene()
        self.player = BeachPlayer(self.scene.get_walkable_boxes())
        self.palette = StaticDarkPalette()

        # Valgt materiale for farge-/tegnavstand-/tegntype-manipulasjon (0..5, eller None = ALLE)
        self.selected_mat = 1  # Starter paa "Hav"

        # 4 kameraomrader langs stranden
        self.zone_idx = 0
        self.zone_cache = {}
        self.world = None
        self.grid_cols = 0

        # Asynkron baking
        self.loading = False
        self.load_token = 0
        self.load_progress = (0, rows, False)
        self.load_error = None
        self.pending_world = None
        self.load_t0 = 0.0
        self.prebake_started = False

        # Retningslaas ved automatisk kamerabytte
        self.latched_cam_basis = None
        self.latched_move_vec = None

        # Statisk render-buffer (kun oppdatering ved endring eller rundt spilleren -> 0% blinking!)
        self.show_legend = False
        self.cached_base_bytes = None
        self.cached_base_ver = -1
        self.cached_base_zone = -1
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

        self.mono_font = tkfont.Font(root=self.root, family=chosen_family, size=-self.font_px)
        self.ui_font = tkfont.Font(root=self.root, family=chosen_family, size=9)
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

        # 2. Kontrollrad for fargemanipulasjon via tegnavstand og tegntype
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
                padx=4,
                pady=0,
                cursor="hand2",
                takefocus=0,
            )
            b.pack(side="left", padx=2)
            self.ctrl_buttons.append(b)
            return b

        self.mat_btn = add_btn("[Tab] Mat: Hav", self._cycle_material)
        self.col_btn = add_btn("[0-7] Farge: Cyan", lambda: self._step_color(1))
        add_btn("[-Avst Z]", lambda: self._change_spacing(-1))
        self.sp_btn = add_btn("Avst:3", lambda: self._change_spacing(1))
        add_btn("[+Avst X]", lambda: self._change_spacing(1))
        self.glyph_btn = add_btn("[C/V] Tegn: Boelge/Hav", lambda: self._change_glyph(1))
        self.row_btn = add_btn("[L] Rad:1", self._toggle_row_skip)
        add_btn("[K] Forskyv", self._toggle_stagger)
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

        # 4. Valgfri statisk oversiktsstripe over alle 7 farge-moenstre (toggles med [T])
        self.legend_lbl = tk.Label(
            self.root,
            text="",
            font=self.cal_font,
            bg=self.BG,
            fg=self.FG,
            justify="left",
            anchor="center",
            padx=4,
            pady=3,
            relief="solid",
            bd=1,
        )

        # 5. Bunnlinje med hurtigtaster
        self.bottom_bar = tk.Frame(self.root, bg=self.BG, padx=6, pady=2)
        self.bottom_bar.pack(fill="x")
        self.help_var = tk.StringVar(
            value=(
                "[WASD/Piler] Gaa  [Space] Hopp  [Shift] Lop  [Q/E] Kamera  [+/-] Zoom  |  "
                "[Tab] Materiale  [0-7] Onsket farge  [Z/X] Tegnavstand  [N/M] Linjeavst  "
                "[C/V] Tegntype  [K] Forskyv  [L] Radtetthet  [U/J] Kontrast  [T] Oversikt  [P] Standard"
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

        self._refresh_control_labels()

    def _refresh_control_labels(self):
        if self.selected_mat is None:
            st = self.palette.styles[0]
            mat_name = "ALLE"
        else:
            st = self.palette.styles[self.selected_mat]
            mat_name = MATERIAL_NAMES[self.selected_mat]
        col_name = COLOR_PRESETS[st.color_idx][0].split(" ")[0]
        gl_name = GLYPH_FAMILIES[st.glyph_idx][0]

        self.mat_btn.configure(text=f"[Tab] Mat: {mat_name}")
        self.col_btn.configure(text=f"[0-7] Farge: {col_name}")
        self.sp_btn.configure(text=f"Avst:{st.spacing}{'*' if st.stagger else ''}")
        self.glyph_btn.configure(text=f"[C/V] Tegn: {gl_name}")
        self.row_btn.configure(text=f"[L] Rad:{st.row_skip}")
        if self.show_legend:
            self.legend_lbl.configure(text=self.palette.render_pattern_legend(112))

    def _measure_grid(self):
        char_w = max(1.0, self.mono_font.measure("M" * 120) / 120.0)
        line_h = max(1.0, float(self.mono_font.metrics("linespace")))
        char_aspect = max(1.3, min(2.6, line_h / char_w))
        cols = max(120, round(self.rows * self.img_aspect * char_aspect))
        return cols, char_w, line_h

    def _resize_window(self, cols, char_w, line_h):
        extra_h = 115 + (52 if self.show_legend else 0)
        req_w = int(cols * char_w) + 20
        req_h = int(self.rows * (line_h + self.palette.v_spacing_px)) + extra_h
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
            self.legend_lbl.configure(text=self.palette.render_pattern_legend(112))
            self.legend_lbl.pack(fill="x", before=self.bottom_bar, padx=6, pady=2)
        else:
            self.legend_lbl.pack_forget()
        if self.world is not None:
            char_w = max(1.0, self.mono_font.measure("M" * 120) / 120.0)
            line_h = max(1.0, float(self.mono_font.metrics("linespace")))
            self._resize_window(self.world.cols, char_w, line_h)

    def _set_zoom(self, delta):
        if delta == 0:
            self.font_px = self.default_font_px
        else:
            self.font_px = max(2, min(16, self.font_px + delta))
        self.mono_font.configure(size=-self.font_px)
        if self.world is not None:
            char_w = max(1.0, self.mono_font.measure("M" * 120) / 120.0)
            line_h = max(1.0, float(self.mono_font.metrics("linespace")))
            self._resize_window(self.world.cols, char_w, line_h)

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

    def _start_background_prebake(self, cols):
        if self.prebake_started:
            return
        self.prebake_started = True
        rows = self.rows
        img_aspect = self.img_aspect
        cache_dir = self.cache_dir
        use_mp = self.use_multiprocessing
        cpu_cnt = os.cpu_count() or 1
        bg_workers = max(1, min(4, cpu_cnt - 1))

        def prebake_worker():
            for z in range(len(CAMERA_ZONES)):
                if self.closed:
                    return
                if z in self.zone_cache:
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
                        self.zone_cache[z] = fb
                except Exception:
                    pass

        threading.Thread(target=prebake_worker, daemon=True).start()

    def _switch_to_zone(self, new_zone):
        if new_zone == self.zone_idx and self.world is not None and not self.loading:
            return
        if self.world is not None:
            self.latched_cam_basis = (self.world.cam["right"], self.world.cam["fwd"])

        self.zone_idx = new_zone
        cached = self.zone_cache.get(new_zone)
        if cached is not None:
            self.loading = False
            self.world = cached
            self._invalidate_static_frame()
            self.prev_dirty_span = None
            return
        self._start_bake(new_zone)

    def _start_bake(self, zone_idx):
        self.load_token += 1
        token = self.load_token
        self.loading = True
        self.pending_world = None
        self.load_error = None
        self.load_t0 = time.perf_counter()

        if self.grid_cols <= 0:
            cols, char_w, line_h = self._measure_grid()
            self.grid_cols = cols
            self._resize_window(cols, char_w, line_h)
        else:
            cols = self.grid_cols

        self.load_progress = (0, self.rows, False)
        self.text.configure(state="normal", width=cols, height=self.rows)
        self.text.delete("1.0", "end")
        zname = CAMERA_ZONES[zone_idx][0]
        self.status_var.set(f"Raytracer 3D-strand ({zname}, {cols}x{self.rows} ASCII)... 0%")
        self.text.configure(state="disabled")

        rows = self.rows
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
                    self.pending_world = fb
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

        if self.loading:
            if self.load_error is not None:
                self.loading = False
                self.status_var.set(f"Feil ved rendring: {self.load_error}")
            elif self.pending_world is not None:
                fb = self.pending_world
                self.pending_world = None
                self.zone_cache[fb.zone_idx] = fb
                self.world = fb
                self._invalidate_static_frame()
                self.prev_dirty_span = None
                self.loading = False
                self._start_background_prebake(fb.cols)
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

            # Statisk C-rask bakgrunnsbuffer — regenereres KUN ved endret palett/avstand/kamera (NULL blinking!)
            need_full = (
                self.cached_base_bytes is None
                or self.cached_base_ver != self.palette.version
                or self.cached_base_zone != self.world.zone_idx
            )
            if need_full:
                packed = self.world.ensure_packed(self.palette)
                self.cached_base_bytes = packed.translate(self.palette.get_lut())
                self.cached_base_ver = self.palette.version
                self.cached_base_zone = self.world.zone_idx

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
            gl_lbl = GLYPH_FAMILIES[st.glyph_idx][0]
            zname = CAMERA_ZONES[self.zone_idx][0]
            self.status_var.set(
                f"3D STRAND (MOERK MODUS) | {zname} ({len(self.zone_cache)}/4) | {self.world.cols}x{self.world.rows} ({self.font_px}px) | "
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
        self.root.after(15, lambda: self._start_bake(0))
        self.root.after(40, self._tick)
        self.root.mainloop()
