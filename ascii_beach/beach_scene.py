"""3D raytracet tropisk strand med palmer, havrefleksjoner, brygge, strandhytte og 4 kameraomrader."""

import math
from .math3d import (
    clamp01,
    make_basis,
    norm3,
    ray_aabb_range,
    ray_box,
    ray_cone_y,
    ray_cyl_y,
    ray_sphere,
    smoothstep,
)
from .optical_color import MAT_FRONDS, MAT_OCEAN, MAT_SAND, MAT_SKY, MAT_WOOD

WATER_Y = 0.0

# Solretning: varm ettermiddagssol over havet fra venstre-foran for tydelige palmeskygger og vannrefleksjoner
SUN_DIR = norm3(-0.46, 0.42, 0.78)

# Spillbare yttergrenser langs stranden og ut paa bryggen
WORLD_MIN_X = -28.0
WORLD_MAX_X = 28.0
WORLD_MIN_Z = -19.5
WORLD_MAX_Z = 18.5

# 4 tilknyttede kameraomrader langs stranden (automatisk bytte ved skjermkanten + manuell [1]-[4])
# Format: (navn, origin_xyz, target_xyz, fov_half_deg)
CAMERA_ZONES = (
    (
        "Hovedstrand & Palmelund",
        (-1.5, 5.8, -24.5),
        (1.0, 2.5, 10.0),
        23.0,
    ),
    (
        "Veststrand & Strandhytte",
        (-26.5, 6.2, -21.0),
        (-10.0, 2.5, 4.0),
        23.5,
    ),
    (
        "Brygge & Lagune (Ost)",
        (24.5, 6.0, -20.5),
        (8.5, 2.2, 8.5),
        23.5,
    ),
    (
        "Sanddyner & Utsikt",
        (0.0, 10.5, -31.5),
        (0.5, 1.8, 12.0),
        22.5,
    ),
)


def shore_z(x):
    """Buet strandlinje z(x): z < shore_z er land/sand, z > shore_z er hav."""
    return 4.5 + 3.6 * math.sin(x * 0.085 + 0.35) - 0.0045 * x * x


def terrain_height(x, z):
    """Analytisk hoydefunksjon for sandstrand, sanddyner, sjoegrunn og liten palmeoey i bukta."""
    # Liten tropisk palmeoey ute i lagunen (x=19, z=44)
    dx_i = (x - 19.0) / 10.5
    dz_i = (z - 44.0) / 7.5
    r_i2 = dx_i * dx_i + dz_i * dz_i
    island_h = -4.0
    if r_i2 < 1.6:
        island_h = 2.6 * math.exp(-r_i2 * 1.65) - 0.55

    # Avstand innover paa land (>0 = land, <0 = hav)
    inland = shore_z(x) - z
    if inland <= 0.0:
        # Grunn sjoegrunn som synker mykt nedover
        sea_h = -2.4 * (1.0 - math.exp(inland * 0.14))
        return sea_h if sea_h > island_h else island_h

    # Slak, gaa-vennlig sandstrand som reiser seg i myke dyner innover
    slope = 0.095 * inland + 0.0028 * inland * inland
    dune = (
        0.48 * smoothstep(3.5, 14.0, inland) * (0.5 + 0.5 * math.sin(x * 0.17 + z * 0.11))
        + 0.32 * smoothstep(6.0, 18.0, inland) * math.cos(x * 0.11 - z * 0.16)
    )
    h = min(4.8, slope + dune)
    return h if h > island_h else island_h


def terrain_normal(x, z, dist):
    eps = 0.22 if dist < 45.0 else 0.52
    hl = terrain_height(x - eps, z)
    hr = terrain_height(x + eps, z)
    hd = terrain_height(x, z - eps)
    hu = terrain_height(x, z + eps)
    nx = hl - hr
    ny = 2.0 * eps
    nz = hd - hu

    if dist < 48.0:
        fade = math.exp(-dist * 0.055)
        rip = math.cos(x * 1.9 + z * 2.6 + 0.8 * math.sin(x * 0.35)) * 0.09 * fade
        nx += rip * 0.55
        nz += rip * 0.83

    inv = 1.0 / math.sqrt(nx * nx + ny * ny + nz * nz)
    return nx * inv, ny * inv, nz * inv


def build_camera(zone_idx=0):
    name, origin, target, fov_half_deg = CAMERA_ZONES[zone_idx % len(CAMERA_ZONES)]
    ox, oy, oz = origin
    tx, ty, tz = target

    fx, fy, fz = tx - ox, ty - oy, tz - oz
    fl = 1.0 / math.sqrt(fx * fx + fy * fy + fz * fz)
    fx, fy, fz = fx * fl, fy * fl, fz * fl

    # Right = world_up x fwd = (fz, 0, -fx)
    rx, rz = fz, -fx
    rl = 1.0 / math.sqrt(rx * rx + rz * rz)
    rx, ry, rz = rx * rl, 0.0, rz * rl

    # Up = fwd x right
    ux = fy * rz - fz * ry
    uy = fz * rx - fx * rz
    uz = fx * ry - fy * rx
    tan_y = math.tan(math.radians(fov_half_deg))

    return {
        "zone_idx": zone_idx % len(CAMERA_ZONES),
        "name": name,
        "origin": (ox, oy, oz),
        "fwd": (fx, fy, fz),
        "right": (rx, ry, rz),
        "up": (ux, uy, uz),
        "tan_y": tan_y,
    }


def pick_camera_zone(cur_zone, px, pz, proj_col=None, cols=None):
    """Automatisk kamerabytte ved kanten av omradene med hysterese."""
    near_left = proj_col is not None and cols is not None and proj_col < cols * 0.05
    near_right = proj_col is not None and cols is not None and proj_col > cols * 0.95

    if cur_zone == 0:
        if px < -11.5 or (near_left and px < -8.0):
            return 1
        if px > 11.5 or (near_right and px > 8.0):
            return 2
        if pz < -14.8:
            return 3
        return 0
    if cur_zone == 1:
        if px > -7.5 or (near_right and px > -11.0):
            return 0
        if pz < -15.5 and px > -14.0:
            return 3
        return 1
    if cur_zone == 2:
        if px < 7.5 or (near_left and px < 11.0):
            return 0
        if pz < -15.5 and px < 14.0:
            return 3
        return 2
    # Zone 3 (sanddyner)
    if pz > -10.5:
        if px < -10.5:
            return 1
        if px > 10.5:
            return 2
        return 0
    return 3


class PalmTree:
    """Realistisk 3D-palmetre med buet ringmoenstret stamme, kokosnoetter og 11 fjaerdelte V-blad."""

    def __init__(self, bx, bz, height, lean_x, lean_z, seed):
        self.bx = bx
        self.bz = bz
        by = terrain_height(bx, bz) - 0.16
        self.by = by
        self.segs = []
        self.fronds = []
        self.coconuts = []

        n_seg = 7
        pts = []
        for i in range(n_seg + 1):
            t = i / n_seg
            curve = t * t
            pts.append((bx + lean_x * curve, by + height * t - 0.22 * curve, bz + lean_z * curve))

        min_x = min_y = min_z = 1e9
        max_x = max_y = max_z = -1e9

        for i in range(n_seg):
            p0, p1 = pts[i], pts[i + 1]
            dx, dy, dz = p1[0] - p0[0], p1[1] - p0[1], p1[2] - p0[2]
            seg_len = math.sqrt(dx * dx + dy * dy + dz * dz)
            r = 0.34 * (1.0 - 0.44 * (i / n_seg))
            if i == 0:
                r = 0.44
            u, v, w = make_basis(dx, dy, dz)
            self.segs.append((p0, u, v, w, seg_len, r, i / n_seg))
            for q in (p0, p1):
                min_x = min(min_x, q[0] - r)
                max_x = max(max_x, q[0] + r)
                min_y = min(min_y, q[1] - r)
                max_y = max(max_y, q[1] + r)
                min_z = min(min_z, q[2] - r)
                max_z = max(max_z, q[2] + r)

        top = pts[-1]
        self.crown = top

        for k in range(4):
            ang = seed * 1.7 + k * (math.pi * 0.5)
            self.coconuts.append((
                top[0] + math.cos(ang) * 0.28,
                top[1] - 0.22,
                top[2] + math.sin(ang) * 0.28,
                0.19,
            ))

        n_fronds = 11
        for k in range(n_fronds):
            ang = seed * 2.3 + k * (2.0 * math.pi / n_fronds) + 0.16 * math.sin(k * 3.1 + seed)
            ux, uz = math.cos(ang), math.sin(ang)
            sx, sz = -uz, ux
            upper = (k % 2 == 0)
            flen = (3.65 if upper else 4.20) * (0.90 + 0.16 * math.sin(k * 1.9 + seed))
            lift = 1.95 if upper else 1.15
            droop = 3.05 if upper else 3.45
            n_q = 5
            fpts = []
            for j in range(n_q + 1):
                u_t = j / n_q
                fpts.append((
                    top[0] + ux * flen * u_t,
                    top[1] + 0.16 + lift * u_t - droop * u_t * u_t,
                    top[2] + uz * flen * u_t,
                ))
            for j in range(n_q):
                p0, p1 = fpts[j], fpts[j + 1]
                u0, u1 = j / n_q, (j + 1) / n_q
                tx, ty, tz = p1[0] - p0[0], p1[1] - p0[1], p1[2] - p0[2]
                tlen = math.sqrt(tx * tx + ty * ty + tz * tz)
                ttx, tty, ttz = tx / tlen, ty / tlen, tz / tlen
                nx = tty * sz
                ny = ttz * sx - ttx * sz
                nz = -tty * sx
                nl = max(1e-8, math.sqrt(nx * nx + ny * ny + nz * nz))
                nx, ny, nz = nx / nl, ny / nl, nz / nl
                if ny < 0.0:
                    nx, ny, nz = -nx, -ny, -nz
                hw = 0.90 * (0.94 if not upper else 0.86)
                self.fronds.append((p0, ttx, tty, ttz, tlen, sx, sz, nx, ny, nz, hw, u0, u1))
                for q in (p0, p1):
                    min_x = min(min_x, q[0] - hw)
                    max_x = max(max_x, q[0] + hw)
                    min_y = min(min_y, q[1] - 0.35)
                    max_y = max(max_y, q[1] + 0.35)
                    min_z = min(min_z, q[2] - hw)
                    max_z = max(max_z, q[2] + hw)

        self.bbox = (min_x - 0.1, min_y - 0.1, min_z - 0.1, max_x + 0.1, max_y + 0.1, max_z + 0.1)

    def intersect(self, ox, oy, oz, dx, dy, dz, max_t, shadow_only=False):
        idx = 1.0 / dx if abs(dx) > 1e-12 else 1e30
        idy = 1.0 / dy if abs(dy) > 1e-12 else 1e30
        idz = 1.0 / dz if abs(dz) > 1e-12 else 1e30
        b = self.bbox
        tmin, tmax = ray_aabb_range(ox, oy, oz, idx, idy, idz, b[0], b[1], b[2], b[3], b[4], b[5])
        if tmax < 0.0 or tmin >= max_t:
            return None

        best_t = max_t
        best_info = None

        for p0, u, v, w, seg_len, r, s0 in self.segs:
            rx, ry, rz = ox - p0[0], oy - p0[1], oz - p0[2]
            lo_x = rx * u[0] + ry * u[1] + rz * u[2]
            lo_y = rx * w[0] + ry * w[1] + rz * w[2]
            lo_z = rx * v[0] + ry * v[1] + rz * v[2]
            ld_x = dx * u[0] + dy * u[1] + dz * u[2]
            ld_y = dx * w[0] + dy * w[1] + dz * w[2]
            ld_z = dx * v[0] + dy * v[1] + dz * v[2]
            res = ray_cyl_y(lo_x, lo_y, lo_z, ld_x, ld_y, ld_z, 0.0, 0.0, r, 0.0, seg_len, best_t, False)
            if res is not None:
                best_t = res[0]
                if shadow_only:
                    return best_t
                lnx, lny, lnz = res[1], res[2], res[3]
                wnx = lnx * u[0] + lny * w[0] + lnz * v[0]
                wny = lnx * u[1] + lny * w[1] + lnz * v[1]
                wnz = lnx * u[2] + lny * w[2] + lnz * v[2]
                s_val = s0 + (lo_y + best_t * ld_y) * 0.14
                ring = 0.08 * math.sin(s_val * 58.0)
                best_info = (best_t, wnx, wny, wnz, clamp01(0.28 + ring), MAT_WOOD, False)

        for cx, cy, cz, cr in self.coconuts:
            res = ray_sphere(ox, oy, oz, dx, dy, dz, cx, cy, cz, cr, best_t)
            if res is not None:
                best_t = res[0]
                if shadow_only:
                    return best_t
                best_info = (best_t, res[1], res[2], res[3], 0.12, MAT_WOOD, False)

        for p0, ttx, tty, ttz, tlen, sx, sz, nx, ny, nz, hw, u0, u1 in self.fronds:
            denom = dx * nx + dy * ny + dz * nz
            if abs(denom) < 1e-6:
                continue
            t = ((p0[0] - ox) * nx + (p0[1] - oy) * ny + (p0[2] - oz) * nz) / denom
            if not (1e-4 < t < best_t):
                continue
            hx = ox + t * dx - p0[0]
            hy = oy + t * dy - p0[1]
            hz = oz + t * dz - p0[2]
            proj_u = hx * ttx + hy * tty + hz * ttz
            if proj_u < 0.0 or proj_u > tlen:
                continue
            proj_v = hx * sx + hz * sz
            vn = proj_v / hw
            av = abs(vn)
            if av > 1.0:
                continue
            ug = u0 + (proj_u / tlen) * (u1 - u0)
            env = math.sin(math.pow(max(0.0, min(1.0, ug)), 0.68) * math.pi)
            if av > env:
                continue
            if av > 0.13:
                blade = math.sin((ug * 11.0 - av * 1.08) * math.pi)
                if blade < -0.10:
                    continue
            best_t = t
            if shadow_only:
                return best_t
            wnx, wny, wnz = (nx, ny, nz) if denom < 0.0 else (-nx, -ny, -nz)
            tilt = 0.36 if vn >= 0.0 else -0.36
            wnx += sx * tilt
            wnz += sz * tilt
            wl = 1.0 / math.sqrt(wnx * wnx + wny * wny + wnz * wnz)
            shade_var = 0.16 if av < 0.13 else (0.24 + 0.07 * (1.0 - av))
            best_info = (best_t, wnx * wl, wny * wl, wnz * wl, shade_var, MAT_FRONDS, True)

        return best_info


class BeachScene:
    """Komplett 3D tropisk strand med 14 palmer, trebrygge, strandhytte, steiner, drivved og hav."""

    def __init__(self):
        # 14 3D-palmer spredd langs hele bukta + 2 paa palmeoeya ute i vannet
        self.palms = [
            # Hovedstrand venstre & hoyre (rammer inn utsikten mot havet)
            PalmTree(-9.2, -1.2, 10.6, 2.5, 1.9, 1.1),
            PalmTree(-6.2, -5.8, 9.2, 1.6, 1.3, 2.4),
            PalmTree(4.6, -2.6, 10.2, -1.6, 2.2, 3.7),
            PalmTree(12.2, -0.4, 9.6, -2.0, 2.4, 4.9),
            # Veststrand & rundt strandhytten
            PalmTree(-16.8, -3.5, 11.2, 2.8, 1.6, 6.2),
            PalmTree(-20.4, -7.8, 9.5, 2.2, 1.1, 7.5),
            PalmTree(-14.6, -12.6, 8.8, 1.5, 0.8, 8.8),
            PalmTree(-24.0, -0.8, 10.4, 3.0, 2.1, 9.3),
            # Oststrand ved trebryggen
            PalmTree(16.8, -5.2, 10.8, -2.5, 1.8, 10.4),
            PalmTree(21.4, -1.8, 9.4, -2.8, 2.2, 11.7),
            PalmTree(19.2, -11.4, 8.6, -1.4, 0.9, 12.6),
            # Innland ved sanddynene
            PalmTree(-2.2, -13.5, 9.8, 1.2, 1.5, 13.8),
            # To palmer paa den lille oeya ute i bukta!
            PalmTree(17.5, 43.5, 8.8, 2.0, -1.2, 14.9),
            PalmTree(21.2, 44.8, 7.4, -1.8, -0.8, 16.1),
        ]

        # Trebrygge som stikker fra sandstranden langt ut over lagunen (x in [6.2, 9.8], z in [2.4, 17.8], topp y=0.98)
        self.pier_deck = (6.2, 0.78, 4.4, 9.8, 0.98, 17.8)
        # 3 jevne trinn opp fra sanden (sand ved z=2.4 er ~0.55 m) til bryggedekket (0.98 m)
        self.pier_steps = (
            (6.4, 0.0, 2.4, 9.6, 0.62, 3.1),
            (6.4, 0.0, 3.1, 9.6, 0.80, 3.8),
            (6.4, 0.0, 3.8, 9.6, 0.94, 4.5),
        )
        self.pier_posts = [
            (x_p, z_p)
            for z_p in (5.2, 9.2, 13.4, 17.3)
            for x_p in (6.45, 9.55)
        ]
        self.pier_bbox = (5.8, -2.5, 2.2, 10.2, 2.0, 18.2)

        # Strandhytte / tiki-cabana paa vestre sanddyne (x=-13.2, z=-8.6)
        self.cab_cx = -13.2
        self.cab_cz = -8.6
        self.cab_base_y = terrain_height(self.cab_cx, self.cab_cz)
        self.cab_deck = (
            self.cab_cx - 2.35, self.cab_base_y - 0.3, self.cab_cz - 2.15,
            self.cab_cx + 2.35, self.cab_base_y + 0.32, self.cab_cz + 2.15,
        )
        self.cab_posts = (
            (self.cab_cx - 2.05, self.cab_cz - 1.85),
            (self.cab_cx + 2.05, self.cab_cz - 1.85),
            (self.cab_cx - 2.05, self.cab_cz + 1.85),
            (self.cab_cx + 2.05, self.cab_cz + 1.85),
        )
        self.cab_bbox = (
            self.cab_cx - 3.6, self.cab_base_y - 0.4, self.cab_cz - 3.6,
            self.cab_cx + 3.6, self.cab_base_y + 5.6, self.cab_cz + 3.6,
        )

        # Strandsteiner og drivved (kan hoppes opp paa!)
        self.rocks = [
            (-11.2, terrain_height(-11.2, 2.2) + 0.45, 2.2, 1.35),
            (-12.6, terrain_height(-12.6, 3.1) + 0.25, 3.1, 0.95),
            (13.8, terrain_height(13.8, 1.6) + 0.40, 1.6, 1.25),
            (15.2, terrain_height(15.2, 2.8) + 0.20, 2.8, 0.85),
            (-3.4, terrain_height(-3.4, -3.5) + 0.20, -3.5, 0.72),
        ]
        self.driftwood = [
            (-4.2, terrain_height(-4.2, 1.0), 1.0, -1.4, terrain_height(-1.4, 1.2) + 0.48, 1.55),
            (1.6, terrain_height(1.6, -6.5), -6.5, 4.4, terrain_height(4.4, -6.0) + 0.52, -5.95),
        ]

    def get_walkable_boxes(self):
        """Solide bokser for fysikkmotoren (brygge, trinn, strandhytte, steiner, drivved, palmestammer)."""
        boxes = [self.pier_deck, self.cab_deck]
        for st in self.pier_steps:
            boxes.append(st)
        for px, pz in self.cab_posts:
            boxes.append((px - 0.18, self.cab_base_y, pz - 0.18, px + 0.18, self.cab_base_y + 3.2, pz + 0.18))
        for rx, ry, rz, rr in self.rocks:
            boxes.append((rx - rr * 0.75, ry - rr, rz - rr * 0.75, rx + rr * 0.75, ry + rr * 0.62, rz + rr * 0.75))
        for d in self.driftwood:
            boxes.append(d)
        for p in self.palms:
            if p.bz < 22.0:
                boxes.append((p.bx - 0.42, p.by, p.bz - 0.42, p.bx + 0.42, p.by + 3.5, p.bz + 0.42))
        return boxes

    def sky_luminance(self, dx, dy, dz):
        elev = max(0.0, dy)
        base = 0.96 - 0.25 * math.pow(elev, 0.62)

        sdot = max(0.0, dx * SUN_DIR[0] + dy * SUN_DIR[1] + dz * SUN_DIR[2])
        glow = 0.16 * (sdot ** 6)
        if sdot > 0.9982:
            glow += 0.35

        if dy > 0.04:
            t_c = 1.0 / (dy + 0.06)
            cu = dx * t_c * 1.1
            cv = dz * t_c * 1.1
            w = (
                math.sin(cu * 1.1 + math.sin(cv * 0.7)) * 0.5
                + math.sin(cv * 1.85 - cu * 0.45) * 0.35
                + math.cos((cu + cv) * 0.6) * 0.25
            )
            cloud = smoothstep(0.18, 0.85, w) * smoothstep(0.04, 0.20, dy)
            base -= 0.13 * cloud

        return clamp01(base + glow)

    def _intersect_structures(self, ox, oy, oz, dx, dy, dz, idx, idy, idz, max_t, shadow_only=False):
        best_t = max_t
        best_info = None

        # 1. Trebrygge med trinn og paeler
        pb = self.pier_bbox
        t0, t1 = ray_aabb_range(ox, oy, oz, idx, idy, idz, pb[0], pb[1], pb[2], pb[3], pb[4], pb[5])
        if t1 >= 0.0 and t0 < best_t:
            d = self.pier_deck
            res = ray_box(ox, oy, oz, idx, idy, idz, d[0], d[1], d[2], d[3], d[4], d[5], best_t)
            if res is not None:
                best_t = res[0]
                if shadow_only:
                    return best_t
                hz = oz + best_t * dz
                plank = -0.09 if abs((hz * 3.8) - round(hz * 3.8)) < 0.08 else 0.0
                best_info = (best_t, res[1], res[2], res[3], clamp01(0.46 + plank), MAT_WOOD, False)

            for st in self.pier_steps:
                rs = ray_box(ox, oy, oz, idx, idy, idz, st[0], st[1], st[2], st[3], st[4], st[5], best_t)
                if rs is not None:
                    best_t = rs[0]
                    if shadow_only:
                        return best_t
                    best_info = (best_t, rs[1], rs[2], rs[3], 0.44, MAT_WOOD, False)

            for px, pz in self.pier_posts:
                rp = ray_cyl_y(ox, oy, oz, dx, dy, dz, px, pz, 0.16, -2.0, 1.55, best_t, True)
                if rp is not None:
                    best_t = rp[0]
                    if shadow_only:
                        return best_t
                    best_info = (best_t, rp[1], rp[2], rp[3], 0.30, MAT_WOOD, False)

        # 2. Strandhytte / cabana med straatak
        cb = self.cab_bbox
        t0, t1 = ray_aabb_range(ox, oy, oz, idx, idy, idz, cb[0], cb[1], cb[2], cb[3], cb[4], cb[5])
        if t1 >= 0.0 and t0 < best_t:
            cd = self.cab_deck
            res = ray_box(ox, oy, oz, idx, idy, idz, cd[0], cd[1], cd[2], cd[3], cd[4], cd[5], best_t)
            if res is not None:
                best_t = res[0]
                if shadow_only:
                    return best_t
                hx = ox + best_t * dx
                plank = -0.08 if abs((hx * 3.4) - round(hx * 3.4)) < 0.08 else 0.0
                best_info = (best_t, res[1], res[2], res[3], clamp01(0.44 + plank), MAT_WOOD, False)

            for px, pz in self.cab_posts:
                rp = ray_cyl_y(ox, oy, oz, dx, dy, dz, px, pz, 0.13, self.cab_base_y, self.cab_base_y + 3.15, best_t, False)
                if rp is not None:
                    best_t = rp[0]
                    if shadow_only:
                        return best_t
                    best_info = (best_t, rp[1], rp[2], rp[3], 0.32, MAT_WOOD, False)

            rc = ray_cone_y(
                ox, oy, oz, dx, dy, dz,
                self.cab_cx, self.cab_cz, 3.35,
                self.cab_base_y + 2.85, self.cab_base_y + 5.15, best_t,
            )
            if rc is not None:
                best_t = rc[0]
                if shadow_only:
                    return best_t
                hx = ox + best_t * dx
                hy = oy + best_t * dy
                hz = oz + best_t * dz
                thatch = 0.06 * math.sin(math.atan2(hz - self.cab_cz, hx - self.cab_cx) * 26.0) + 0.04 * math.sin(hy * 14.0)
                best_info = (best_t, rc[1], rc[2], rc[3], clamp01(0.36 + thatch), MAT_FRONDS, False)

        # 3. Strandsteiner
        for rx, ry, rz, rr in self.rocks:
            rs = ray_sphere(ox, oy, oz, dx, dy, dz, rx, ry, rz, rr, best_t)
            if rs is not None:
                best_t = rs[0]
                if shadow_only:
                    return best_t
                hx = ox + best_t * dx
                hy = oy + best_t * dy
                hz = oz + best_t * dz
                tex = 0.07 * math.sin(hx * 5.2 + hy * 4.1) * math.cos(hz * 4.8)
                best_info = (best_t, rs[1], rs[2], rs[3], clamp01(0.38 + tex), MAT_WOOD, False)

        # 4. Drivved paa sanden
        for x0, y0, z0, x1, y1, z1 in self.driftwood:
            rd = ray_box(ox, oy, oz, idx, idy, idz, x0, y0, z0, x1, y1, z1, best_t)
            if rd is not None:
                best_t = rd[0]
                if shadow_only:
                    return best_t
                hx = ox + best_t * dx
                grain = 0.06 * math.sin(hx * 9.0)
                best_info = (best_t, rd[1], rd[2], rd[3], clamp01(0.36 + grain), MAT_WOOD, False)

        return best_info

    def march_terrain(self, ox, oy, oz, dx, dy, dz, max_t, step_scale=0.052, min_step=0.28):
        if oy > 8.0 and dy >= 0.0:
            return None
        t_prev = 0.0
        y_prev = oy - terrain_height(ox, oz)
        t = min_step
        while t < max_t:
            px = ox + t * dx
            py = oy + t * dy
            pz = oz + t * dz
            if py > 8.5 and dy >= 0.0:
                return None
            diff = py - terrain_height(px, pz)
            if diff <= 0.0:
                lo, hi = t_prev, t
                for _ in range(6):
                    mid = 0.5 * (lo + hi)
                    mp = oy + mid * dy - terrain_height(ox + mid * dx, oz + mid * dz)
                    if mp > 0.0:
                        lo = mid
                    else:
                        hi = mid
                return 0.5 * (lo + hi)
            t_prev = t
            y_prev = diff
            dt = t * step_scale
            t += dt if dt > min_step else min_step
        if y_prev < 0.0:
            return t_prev
        return None

    def shadow_factor(self, hx, hy, hz, nx, ny, nz):
        ox = hx + nx * 0.06
        oy = hy + ny * 0.06
        oz = hz + nz * 0.06
        sx, sy, sz = SUN_DIR
        idx = 1.0 / sx
        idy = 1.0 / sy
        idz = 1.0 / sz

        if self._intersect_structures(ox, oy, oz, sx, sy, sz, idx, idy, idz, 50.0, shadow_only=True) is not None:
            return 0.28
        for palm in self.palms:
            if palm.intersect(ox, oy, oz, sx, sy, sz, 48.0, shadow_only=True) is not None:
                return 0.30
        return 1.0

    def trace_solid(self, ox, oy, oz, dx, dy, dz, max_t=190.0, is_reflection=False):
        idx = 1.0 / dx if abs(dx) > 1e-12 else 1e30
        idy = 1.0 / dy if abs(dy) > 1e-12 else 1e30
        idz = 1.0 / dz if abs(dz) > 1e-12 else 1e30

        best_t = max_t
        hit_kind = None
        payload = None

        st_hit = self._intersect_structures(ox, oy, oz, dx, dy, dz, idx, idy, idz, best_t, shadow_only=False)
        if st_hit is not None:
            best_t = st_hit[0]
            hit_kind = "obj"
            payload = st_hit

        for palm in self.palms:
            p_hit = palm.intersect(ox, oy, oz, dx, dy, dz, best_t, shadow_only=False)
            if p_hit is not None:
                best_t = p_hit[0]
                hit_kind = "obj"
                payload = p_hit

        t_ter_limit = best_t
        if not is_reflection and dy < -1e-6 and oy > WATER_Y:
            tw = (WATER_Y - oy) / dy
            if 0.0 < tw < t_ter_limit:
                t_ter_limit = tw

        t_ter = self.march_terrain(
            ox, oy, oz, dx, dy, dz, t_ter_limit,
            step_scale=(0.085 if is_reflection else 0.052),
            min_step=(0.55 if is_reflection else 0.28),
        )
        if t_ter is not None and t_ter < best_t:
            best_t = t_ter
            hit_kind = "terrain"
            payload = t_ter

        if hit_kind is None:
            return self.sky_luminance(dx, dy, dz), max_t, MAT_SKY

        hx = ox + best_t * dx
        hy = oy + best_t * dy
        hz = oz + best_t * dz

        if hit_kind == "terrain":
            nx, ny, nz = terrain_normal(hx, hz, best_t)
            ndotl = max(0.0, nx * SUN_DIR[0] + ny * SUN_DIR[1] + nz * SUN_DIR[2])
            sh = 1.0 if (is_reflection or best_t > 105.0) else self.shadow_factor(hx, hy, hz, nx, ny, nz)
            albedo = 0.84
            # Vaat, morkere sand helt nede ved vannkanten
            if hy < 0.42:
                wet = smoothstep(0.01, 0.42, hy)
                albedo *= 0.52 + 0.48 * wet
            lum = albedo * (0.28 + 0.72 * ndotl * sh)
            if ndotl > 0.0 and sh > 0.5:
                hxv = SUN_DIR[0] - dx
                hyv = SUN_DIR[1] - dy
                hzv = SUN_DIR[2] - dz
                hl = 1.0 / math.sqrt(hxv * hxv + hyv * hyv + hzv * hzv)
                sp = max(0.0, (nx * hxv + ny * hyv + nz * hzv) * hl)
                lum += (0.14 if hy < 0.35 else 0.05) * (sp ** 14)
            mat_id = MAT_SAND
        else:
            _, nx, ny, nz, albedo, mat_id, is_frond = payload
            ndotl = max(0.0, nx * SUN_DIR[0] + ny * SUN_DIR[1] + nz * SUN_DIR[2])
            sh = 1.0 if (is_reflection or is_frond or best_t > 95.0) else self.shadow_factor(hx, hy, hz, nx, ny, nz)
            amb = 0.30 if is_frond else 0.26
            lum = albedo * (amb + (1.0 - amb) * ndotl * sh)
            if is_frond:
                backlit = max(0.0, dx * SUN_DIR[0] + dy * SUN_DIR[1] + dz * SUN_DIR[2])
                lum += 0.16 * (backlit ** 3)

        fog_amt = 1.0 - math.exp(-best_t * 0.0075)
        haze = 0.94
        return clamp01(lum * (1.0 - fog_amt) + haze * fog_amt), best_t, mat_id

    def trace_ray_full(self, ox, oy, oz, dx, dy, dz):
        """Returnerer (lysstyrke [0..1], ray_t, mat_id) for eksakt 3D Z-buffer og material-optikk."""
        if dy < -1e-6 and oy > WATER_Y:
            tw = (WATER_Y - oy) / dy
            if 0.0 < tw < 165.0:
                wx = ox + tw * dx
                wz = oz + tw * dz
                bed_h = terrain_height(wx, wz)
                if bed_h < WATER_Y:
                    solid_lum, solid_t, solid_mat = self.trace_solid(ox, oy, oz, dx, dy, dz, max_t=tw, is_reflection=False)
                    if solid_t < tw - 1e-3:
                        return solid_lum, solid_t, solid_mat

                    # Boelgende sjoeoverflate med avstandsdemping
                    ripple_fade = math.exp(-tw * 0.012)
                    r1 = math.cos(wx * 1.15 + wz * 2.55) * 0.036
                    r2 = math.sin(wx * 2.35 - wz * 3.85 + 0.9) * 0.025
                    r3 = math.cos(wz * 6.4 + wx * 0.70) * 0.018
                    wnx = (r1 + r2) * ripple_fade
                    wnz = (r1 * 1.3 - r2 * 0.85 + r3) * ripple_fade
                    wnl = 1.0 / math.sqrt(wnx * wnx + 1.0 + wnz * wnz)
                    wnx *= wnl
                    wny = wnl
                    wnz *= wnl

                    dot_vn = dx * wnx + dy * wny + dz * wnz
                    rdx = dx - 2.0 * dot_vn * wnx
                    rdy = dy - 2.0 * dot_vn * wny
                    rdz = dz - 2.0 * dot_vn * wnz
                    if rdy < 0.01:
                        rdy = 0.01
                    rl = 1.0 / math.sqrt(rdx * rdx + rdy * rdy + rdz * rdz)
                    rdx *= rl
                    rdy *= rl
                    rdz *= rl

                    refl_lum, _, _ = self.trace_solid(wx, WATER_Y + 0.03, wz, rdx, rdy, rdz, max_t=130.0, is_reflection=True)

                    cos_th = clamp01(-dot_vn)
                    fresnel = 0.16 + 0.78 * ((1.0 - cos_th) ** 4)
                    depth = -bed_h
                    water_body = 0.16 + 0.26 * math.exp(-depth * 1.35)

                    hxv = SUN_DIR[0] - dx
                    hyv = SUN_DIR[1] - dy
                    hzv = SUN_DIR[2] - dz
                    hl = 1.0 / math.sqrt(hxv * hxv + hyv * hyv + hzv * hzv)
                    glint = max(0.0, (wnx * hxv + wny * hyv + wnz * hzv) * hl)
                    glitter = 0.42 * (glint ** 26)

                    # Hvitt boelgeskum langs grunna ved strandkanten
                    foam_wave = 0.5 + 0.5 * math.sin(wx * 0.85 + wz * 2.1)
                    foam = 0.54 * (1.0 - smoothstep(0.0, 0.16 + 0.06 * foam_wave, depth))

                    lum = water_body * (1.0 - fresnel) + refl_lum * fresnel + glitter + foam
                    fog_amt = 1.0 - math.exp(-tw * 0.0075)
                    return clamp01(lum * (1.0 - fog_amt) + 0.94 * fog_amt), tw, MAT_OCEAN

        return self.trace_solid(ox, oy, oz, dx, dy, dz, max_t=190.0, is_reflection=False)
