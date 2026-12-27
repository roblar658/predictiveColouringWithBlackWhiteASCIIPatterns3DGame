"""Artikulert 3D ASCII-strandfigur med solhatt, gangsyklus, hopp og eksakt 3D Z-buffer."""

import math
from .beach_scene import SUN_DIR
from .math3d import clamp01
from .optical_color import MAT_PLAYER


def project_point_to_grid(px, py, pz, cam, rows, cols, img_aspect):
    ox, oy, oz = cam["origin"]
    fx, fy, fz = cam["fwd"]
    rx, ry, rz = cam["right"]
    ux, uy, uz = cam["up"]
    tan_y = cam["tan_y"]

    dx = px - ox
    dy = py - oy
    dz = pz - oz
    vz = dx * fx + dy * fy + dz * fz
    if vz <= 0.25:
        return None
    vx = dx * rx + dy * ry + dz * rz
    vy = dx * ux + dy * uy + dz * uz
    ndc_x = vx / vz
    ndc_y = vy / vz
    c = (ndc_x / (img_aspect * tan_y) + 1.0) * 0.5 * cols - 0.5
    r = (1.0 - ndc_y / tan_y) * 0.5 * rows - 0.5
    return c, r, vz


def _pack_sphere(cx, cy, cz, r, alb, spec, rim, ox, oy, oz):
    px = ox - cx
    py = oy - cy
    pz = oz - cz
    return (0, px, py, pz, px * px + py * py + pz * pz - r * r, 1.0 / r, alb, spec, rim)


def _pack_capsule(ax, ay, az, bx, by, bz, r, alb, spec, rim, ox, oy, oz):
    bax = bx - ax
    bay = by - ay
    baz = bz - az
    baba = bax * bax + bay * bay + baz * baz
    if baba < 1e-10:
        return _pack_sphere(ax, ay, az, r, alb, spec, rim, ox, oy, oz)
    oax = ox - ax
    oay = oy - ay
    oaz = oz - az
    obx = ox - bx
    oby = oy - by
    obz = oz - bz
    baoa = bax * oax + bay * oay + baz * oaz
    oaoa = oax * oax + oay * oay + oaz * oaz
    r2 = r * r
    return (
        1,
        bax, bay, baz, baba,
        oax, oay, oaz,
        obx, oby, obz,
        baoa,
        baba * oaoa - baoa * baoa - r2 * baba,
        oaoa - r2,
        obx * obx + oby * oby + obz * obz - r2,
        1.0 / r,
        alb, spec, rim,
    )


def build_player_primitives(player, ox, oy, oz):
    """Bygger 3D-figur med bredbremmet straahatt, skjorte, shorts og animerte armer/ben."""
    px, py, pz = player.x, player.y, player.z
    fx, fz = player.facing_x, player.facing_z
    rx, rz = fz, -fx

    speed = math.hypot(player.vx, player.vz)
    move_amt = clamp01(speed / 4.5)
    air = not player.on_ground

    sy = player.squash
    sx = 1.0 / math.sqrt(max(0.55, sy))

    def pt(lx, ly, lz):
        return (px + (lx * sx) * rx + (lz * sx) * fx, py + ly * sy, pz + (lx * sx) * rz + (lz * sx) * fz)

    if air:
        rising = player.vy > -1.0
        leg_l_fwd = 0.28 if rising else 0.14
        leg_l_up = 0.22 if rising else 0.10
        leg_r_fwd = -0.22 if rising else -0.10
        leg_r_up = 0.08
        arm_l_fwd = -0.22
        arm_l_up = 0.10
        arm_r_fwd = 0.26
        arm_r_up = 0.56 if rising else 0.30
        bob = 0.0
        lean = 0.10 if rising else -0.05
    else:
        ph = player.walk_phase
        sw = math.sin(ph) * move_amt
        leg_l_fwd = 0.35 * sw
        leg_r_fwd = -0.35 * sw
        leg_l_up = max(0.0, math.cos(ph)) * 0.12 * move_amt
        leg_r_up = max(0.0, -math.cos(ph)) * 0.12 * move_amt
        arm_l_fwd = -0.32 * sw
        arm_r_fwd = 0.32 * sw
        arm_l_up = 0.0
        arm_r_up = 0.0
        bob = abs(math.sin(ph)) * 0.06 * move_amt + 0.02 * math.sin(player.idle_time * 2.5) * (1.0 - move_amt)
        lean = 0.07 * move_amt

    prims = []

    # Ben & sandaler
    hip_y = 0.94 + bob
    prims.append(_pack_capsule(*pt(-0.14, hip_y, 0.0), *pt(-0.15, 0.14 + leg_l_up, leg_l_fwd), 0.112 * sx, 0.22, 0.06, 0.34, ox, oy, oz))
    prims.append(_pack_capsule(*pt(0.14, hip_y, 0.0), *pt(0.15, 0.14 + leg_r_up, leg_r_fwd), 0.112 * sx, 0.22, 0.06, 0.34, ox, oy, oz))

    # Overkropp (mork strandskjorte for hoey kontrast mot lyst sandunderlag)
    prims.append(_pack_capsule(*pt(0.0, 0.96 + bob, 0.0), *pt(0.0, 1.50 + bob, lean), 0.232 * sx, 0.62, 0.10, 0.45, ox, oy, oz))

    # Armer
    prims.append(_pack_capsule(*pt(-0.27, 1.52 + bob, lean), *pt(-0.34, 1.02 + bob + arm_l_up, lean + arm_l_fwd), 0.086 * sx, 0.26, 0.08, 0.32, ox, oy, oz))
    prims.append(_pack_capsule(*pt(0.27, 1.52 + bob, lean), *pt(0.34, 1.02 + bob + arm_r_up, lean + arm_r_fwd), 0.086 * sx, 0.26, 0.08, 0.32, ox, oy, oz))

    # Hode + bredbremmet tropisk solhatt
    prims.append(_pack_sphere(*pt(0.0, 1.84 + bob, lean + 0.02), 0.205 * sx, 0.72, 0.08, 0.26, ox, oy, oz))
    prims.append(_pack_sphere(*pt(0.0, 2.00 + bob, lean + 0.01), 0.22 * sx, 0.85, 0.14, 0.42, ox, oy, oz))
    # Bred brem i X og Z
    prims.append(_pack_capsule(*pt(-0.34, 1.95 + bob, lean), *pt(0.34, 1.95 + bob, lean), 0.055 * sx, 0.22, 0.10, 0.34, ox, oy, oz))
    prims.append(_pack_capsule(*pt(0.0, 1.95 + bob, lean - 0.32), *pt(0.0, 1.95 + bob, lean + 0.32), 0.055 * sx, 0.22, 0.10, 0.34, ox, oy, oz))

    center = (px, py + 1.10 * sy, pz)
    return center, 1.38, prims


def composite_player_into_frame(
    player,
    cam,
    rows,
    cols,
    img_aspect,
    world_lum,
    world_z,
    frame_bytes,
    palette,
    phase_luts=None,
):
    """Skriver 3D-figuren, sandstov og bakkeskygge rett inn i frame_bytes (lengde (cols+1)*rows).

    Returnerer (r_min, r_max) for endrede rader, eller None hvis figuren er utenfor skjermen.
    """
    ox, oy, oz = cam["origin"]
    fx, fy, fz = cam["fwd"]
    rx, ry, rz = cam["right"]
    ux, uy, uz = cam["up"]
    tan_y = cam["tan_y"]
    sun_x, sun_y, sun_z = SUN_DIR

    inv_rows = 2.0 / rows
    inv_cols = 2.0 / cols
    sx_scale = img_aspect * tan_y
    half_rows = 0.5 * rows
    half_cols = 0.5 * cols
    stride = cols + 1
    sqrt = math.sqrt
    exp = math.exp
    floor = math.floor
    ceil = math.ceil

    center, bound_r, prims = build_player_primitives(player, ox, oy, oz)
    cx_b, cy_b, cz_b = center

    pr_c = project_point_to_grid(cx_b, cy_b, cz_b, cam, rows, cols, img_aspect)
    if pr_c is None:
        return None
    pc_c, pr_yc, vz_c = pr_c

    body_rad_r = (bound_r / (vz_c * tan_y)) * half_rows + 1.5
    body_rad_c = (0.72 / (vz_c * sx_scale)) * half_cols + 2.0

    r_min = int(floor(pr_yc - body_rad_r))
    r_max = int(ceil(pr_yc + body_rad_r))
    c_min = int(floor(pc_c - body_rad_c))
    c_max = int(ceil(pc_c + body_rad_c))

    pr_s = project_point_to_grid(player.x, player.ground_y + 0.02, player.z, cam, rows, cols, img_aspect)
    if pr_s is not None:
        pc_s, pr_ys, vz_s = pr_s
        sr_r = (0.40 / (vz_s * tan_y)) * half_rows + 1.5
        sr_c = (0.90 / (vz_s * sx_scale)) * half_cols + 2.0
        r_min = min(r_min, int(floor(pr_ys - sr_r)))
        r_max = max(r_max, int(ceil(pr_ys + sr_r)))
        c_min = min(c_min, int(floor(pc_s - sr_c)))
        c_max = max(c_max, int(ceil(pc_s + sr_c)))

    dust_list = player.dust
    for p in dust_list:
        pr_d = project_point_to_grid(p.x, p.y, p.z, cam, rows, cols, img_aspect)
        if pr_d is not None:
            pc_d, pr_yd, vz_d = pr_d
            dr_r = ((p.radius + 0.08) / (vz_d * tan_y)) * half_rows + 1.2
            dr_c = ((p.radius + 0.08) / (vz_d * sx_scale)) * half_cols + 1.2
            r_min = min(r_min, int(floor(pr_yd - dr_r)))
            r_max = max(r_max, int(ceil(pr_yd + dr_r)))
            c_min = min(c_min, int(floor(pc_d - dr_c)))
            c_max = max(c_max, int(ceil(pc_d + dr_c)))

    r_min = max(0, r_min)
    r_max = min(rows - 1, r_max)
    c_min = max(0, c_min)
    c_max = min(cols - 1, c_max)
    if r_min > r_max or c_min > c_max:
        return None

    jump_h = max(0.0, player.y - player.ground_y)
    shadow_r = 0.56 + 0.14 * min(2.2, jump_h)
    shadow_inv_r2 = 1.0 / (shadow_r * shadow_r)
    shadow_strength = 0.60 * exp(-jump_h * 0.42)
    shadow_y = player.ground_y + 0.015

    b_ocx, b_ocy, b_ocz = ox - cx_b, oy - cy_b, oz - cz_b
    b_c = b_ocx * b_ocx + b_ocy * b_ocy + b_ocz * b_ocz - (bound_r * bound_r)

    # Spillerens statiske tegnavstand- og tegntype-tabell (moerk modus, null blinking)
    p_style = palette.styles[MAT_PLAYER]
    if phase_luts is not None:
        p_sp = p_style.micro_spacing
        p_st = p_style.micro_stagger
        p_rs = p_style.micro_row_skip
        p_ph = p_style.micro_col_phase
        lut = None
    else:
        p_sp = p_style.spacing
        p_st = p_style.stagger
        p_rs = p_style.row_skip
        p_ph = p_style.col_phase
        lut = palette.get_lut()
    p_base = MAT_PLAYER << 5

    for r in range(r_min, r_max + 1):
        row_off = r * cols
        dst_row = r * stride
        r_par = r & 1
        ndc_y = (1.0 - (r + 0.5) * inv_rows) * tan_y
        base_dx = fx + ndc_y * ux
        base_dy = fy + ndc_y * uy
        base_dz = fz + ndc_y * uz

        for c in range(c_min, c_max + 1):
            idx_cell = row_off + c
            bg_z = world_z[idx_cell]
            best_t = bg_z
            hit_lum = -1.0
            is_player_hit = False

            ndc_x = ((c + 0.5) * inv_cols - 1.0) * sx_scale
            dx = base_dx + ndc_x * rx
            dy = base_dy + ndc_x * ry
            dz = base_dz + ndc_x * rz
            inv_d = 1.0 / sqrt(dx * dx + dy * dy + dz * dz)
            dx *= inv_d
            dy *= inv_d
            dz *= inv_d

            b_b = b_ocx * dx + b_ocy * dy + b_ocz * dz
            b_disc = b_b * b_b - b_c
            if b_disc >= 0.0 and (-b_b - sqrt(b_disc)) < best_t:
                hit_nx = hit_ny = hit_nz = 0.0
                hit_mat = None
                for prim in prims:
                    if prim[0] == 0:
                        _, spx, spy, spz, spc, inv_r, alb, spk, rmk = prim
                        sb = spx * dx + spy * dy + spz * dz
                        sd = sb * sb - spc
                        if sd >= 0.0:
                            st_t = -sb - sqrt(sd)
                            if 1e-4 < st_t < best_t:
                                best_t = st_t
                                hit_nx = (spx + st_t * dx) * inv_r
                                hit_ny = (spy + st_t * dy) * inv_r
                                hit_nz = (spz + st_t * dz) * inv_r
                                hit_mat = (alb, spk, rmk)
                    else:
                        (
                            _, bax, bay, baz, baba,
                            oax, oay, oaz,
                            obx, oby, obz,
                            baoa, c_cap, c_a, c_b,
                            inv_r, alb, spk, rmk,
                        ) = prim
                        bard = bax * dx + bay * dy + baz * dz
                        rdoa = dx * oax + dy * oay + dz * oaz
                        a_c = baba - bard * bard
                        if a_c > 1e-10:
                            b_cap = baba * rdoa - baoa * bard
                            h_cap = b_cap * b_cap - a_c * c_cap
                            if h_cap >= 0.0:
                                t_c = (-b_cap - sqrt(h_cap)) / a_c
                                y_c = baoa + t_c * bard
                                if 0.0 <= y_c <= baba:
                                    if 1e-4 < t_c < best_t:
                                        best_t = t_c
                                        k_c = y_c / baba
                                        hit_nx = (oax + t_c * dx - bax * k_c) * inv_r
                                        hit_ny = (oay + t_c * dy - bay * k_c) * inv_r
                                        hit_nz = (oaz + t_c * dz - baz * k_c) * inv_r
                                        hit_mat = (alb, spk, rmk)
                                else:
                                    if y_c <= 0.0:
                                        b2 = rdoa
                                        h2 = b2 * b2 - c_a
                                        if h2 >= 0.0:
                                            t2 = -b2 - sqrt(h2)
                                            if 1e-4 < t2 < best_t:
                                                best_t = t2
                                                hit_nx = (oax + t2 * dx) * inv_r
                                                hit_ny = (oay + t2 * dy) * inv_r
                                                hit_nz = (oaz + t2 * dz) * inv_r
                                                hit_mat = (alb, spk, rmk)
                                    else:
                                        b2 = dx * obx + dy * oby + dz * obz
                                        h2 = b2 * b2 - c_b
                                        if h2 >= 0.0:
                                            t2 = -b2 - sqrt(h2)
                                            if 1e-4 < t2 < best_t:
                                                best_t = t2
                                                hit_nx = (obx + t2 * dx) * inv_r
                                                hit_ny = (oby + t2 * dy) * inv_r
                                                hit_nz = (obz + t2 * dz) * inv_r
                                                hit_mat = (alb, spk, rmk)

                if hit_mat is not None:
                    alb, spec_k, rim_k = hit_mat
                    ndotl = max(0.0, hit_nx * sun_x + hit_ny * sun_y + hit_nz * sun_z)
                    lum = alb * (0.28 + 0.72 * ndotl)
                    if spec_k > 0.0 and ndotl > 0.0:
                        hxv = sun_x - dx
                        hyv = sun_y - dy
                        hzv = sun_z - dz
                        hl = 1.0 / sqrt(hxv * hxv + hyv * hyv + hzv * hzv)
                        sp = max(0.0, (hit_nx * hxv + hit_ny * hyv + hit_nz * hzv) * hl)
                        lum += spec_k * (sp ** 16)
                    graz = max(0.0, 1.0 - abs(hit_nx * dx + hit_ny * dy + hit_nz * dz))
                    # Skarp hvit kantlys-kontur paa moerk bakgrunn
                    lum += 0.28 * rim_k * (graz * graz)
                    fog_amt = 1.0 - exp(-best_t * 0.0075)
                    hit_lum = clamp01(lum * (1.0 - fog_amt) + 0.94 * fog_amt)
                    is_player_hit = True

            if hit_lum < 0.0 and dust_list:
                for p in dust_list:
                    dpx, dpy, dpz = ox - p.x, oy - p.y, oz - p.z
                    db = dpx * dx + dpy * dy + dpz * dz
                    dd = db * db - (dpx * dpx + dpy * dpy + dpz * dpz - p.radius * p.radius)
                    if dd >= 0.0:
                        dt_p = -db - sqrt(dd)
                        if 1e-4 < dt_p < best_t:
                            alpha = clamp01(p.life / p.max_life) * 0.55
                            bg_lum = world_lum[idx_cell] / 255.0
                            hit_lum = clamp01(bg_lum * (1.0 - alpha) + 0.85 * alpha)
                            best_t = dt_p
                            break

            if hit_lum < 0.0 and dy < -1e-5:
                ts = (shadow_y - oy) / dy
                if 0.0 < ts < bg_z + 0.45 and abs(ts - bg_z) < 0.65:
                    sx_p = ox + ts * dx - player.x
                    sz_p = oz + ts * dz - player.z
                    d2 = (sx_p * sx_p + sz_p * sz_p) * shadow_inv_r2
                    if d2 < 1.0:
                        att = 1.0 - shadow_strength * ((1.0 - d2) ** 1.5)
                        bg_lum = world_lum[idx_cell] / 255.0
                        hit_lum = clamp01(bg_lum * att)

            if hit_lum >= 0.0:
                if is_player_hit:
                    if (p_rs > 1 and r_par == 1) or (p_sp > 1 and ((c + p_ph + r_par * p_st) % p_sp) != 0):
                        frame_bytes[dst_row + c] = 32
                    else:
                        q = int(hit_lum * 31.0 + 0.5)
                        code = p_base | (31 if q > 31 else (0 if q < 0 else q))
                        if phase_luts is not None:
                            frame_bytes[dst_row + c] = phase_luts[(dst_row + c) & 3][code]
                        else:
                            frame_bytes[dst_row + c] = lut[code]
                else:
                    # Sandsky / bakkeskygge bruker sand-materialets LUT
                    q = int(hit_lum * 31.0 + 0.5)
                    code = (2 << 5) | (31 if q > 31 else (0 if q < 0 else q))
                    if phase_luts is not None:
                        frame_bytes[dst_row + c] = phase_luts[(dst_row + c) & 3][code]
                    else:
                        frame_bytes[dst_row + c] = lut[code]

    return r_min, r_max
