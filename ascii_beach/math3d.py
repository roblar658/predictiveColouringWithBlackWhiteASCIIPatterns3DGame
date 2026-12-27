"""Raske 3D-matematikk- og raytracing-primitiver uten eksterne avhengigheter."""

import math


def clamp01(v):
    if v < 0.0:
        return 0.0
    if v > 1.0:
        return 1.0
    return v


def smoothstep(e0, e1, x):
    t = clamp01((x - e0) / (e1 - e0))
    return t * t * (3.0 - 2.0 * t)


def norm3(x, y, z):
    inv = 1.0 / math.sqrt(x * x + y * y + z * z)
    return x * inv, y * inv, z * inv


def make_basis(ax, ay, az):
    """Ortogonal basis (u, v, w) der w er aksen langs (ax, ay, az)."""
    inv = 1.0 / math.sqrt(ax * ax + ay * ay + az * az)
    wx, wy, wz = ax * inv, ay * inv, az * inv
    if abs(wy) < 0.9:
        ux, uy, uz = -wz, 0.0, wx
    else:
        ux, uy, uz = 1.0, 0.0, 0.0
    ul = 1.0 / math.sqrt(ux * ux + uy * uy + uz * uz)
    ux, uy, uz = ux * ul, uy * ul, uz * ul
    vx = wy * uz - wz * uy
    vy = wz * ux - wx * uz
    vz = wx * uy - wy * ux
    return (ux, uy, uz), (vx, vy, vz), (wx, wy, wz)


def ray_aabb_range(ox, oy, oz, idx, idy, idz, x0, y0, z0, x1, y1, z1):
    t1 = (x0 - ox) * idx
    t2 = (x1 - ox) * idx
    tmin = t1 if t1 < t2 else t2
    tmax = t2 if t1 < t2 else t1

    t1 = (y0 - oy) * idy
    t2 = (y1 - oy) * idy
    if t1 > t2:
        t1, t2 = t2, t1
    if t1 > tmin:
        tmin = t1
    if t2 < tmax:
        tmax = t2
    if tmax < tmin or tmax < 0.0:
        return -1.0, -1.0

    t1 = (z0 - oz) * idz
    t2 = (z1 - oz) * idz
    if t1 > t2:
        t1, t2 = t2, t1
    if t1 > tmin:
        tmin = t1
    if t2 < tmax:
        tmax = t2
    if tmax < tmin or tmax < 0.0:
        return -1.0, -1.0
    return tmin, tmax


def ray_box(ox, oy, oz, idx, idy, idz, x0, y0, z0, x1, y1, z1, max_t):
    t1 = (x0 - ox) * idx
    t2 = (x1 - ox) * idx
    if t1 <= t2:
        tx0, tx1, sx = t1, t2, -1.0
    else:
        tx0, tx1, sx = t2, t1, 1.0

    t1 = (y0 - oy) * idy
    t2 = (y1 - oy) * idy
    if t1 <= t2:
        ty0, ty1, sy = t1, t2, -1.0
    else:
        ty0, ty1, sy = t2, t1, 1.0

    if tx0 > ty0:
        tmin, axis, sign = tx0, 0, sx
    else:
        tmin, axis, sign = ty0, 1, sy
    tmax = tx1 if tx1 < ty1 else ty1
    if tmax < tmin or tmax <= 1e-4 or tmin >= max_t:
        return None

    t1 = (z0 - oz) * idz
    t2 = (z1 - oz) * idz
    if t1 <= t2:
        tz0, tz1, sz = t1, t2, -1.0
    else:
        tz0, tz1, sz = t2, t1, 1.0

    if tz0 > tmin:
        tmin, axis, sign = tz0, 2, sz
    if tz1 < tmax:
        tmax = tz1
    if tmax < tmin or tmin <= 1e-4 or tmin >= max_t:
        return None

    if axis == 0:
        return tmin, sign, 0.0, 0.0
    if axis == 1:
        return tmin, 0.0, sign, 0.0
    return tmin, 0.0, 0.0, sign


def ray_cyl_y(ox, oy, oz, dx, dy, dz, cx, cz, r, y0, y1, max_t, cap_top=True):
    px = ox - cx
    pz = oz - cz
    a = dx * dx + dz * dz
    r2 = r * r
    inv_r = 1.0 / r
    best_t = max_t
    best_n = None

    if a > 1e-10:
        b = 2.0 * (px * dx + pz * dz)
        c = px * px + pz * pz - r2
        disc = b * b - 4.0 * a * c
        if disc >= 0.0:
            t = (-b - math.sqrt(disc)) * (0.5 / a)
            if 1e-4 < t < best_t:
                hy = oy + t * dy
                if y0 <= hy <= y1:
                    best_t = t
                    best_n = ((px + t * dx) * inv_r, 0.0, (pz + t * dz) * inv_r)

    if cap_top and abs(dy) > 1e-8:
        t = (y1 - oy) / dy
        if 1e-4 < t < best_t:
            hx = px + t * dx
            hz = pz + t * dz
            if hx * hx + hz * hz <= r2:
                best_t = t
                best_n = (0.0, 1.0, 0.0)

    if best_n is None:
        return None
    return best_t, best_n[0], best_n[1], best_n[2]


def ray_cone_y(ox, oy, oz, dx, dy, dz, cx, cz, r0, y0, y1, max_t):
    """Kjegletak (til strandhytte-tak)."""
    h = y1 - y0
    k = r0 / h
    k2 = k * k
    px = ox - cx
    pz = oz - cz
    py = y1 - oy

    a = dx * dx + dz * dz - k2 * dy * dy
    b = 2.0 * (px * dx + pz * dz + k2 * py * dy)
    c = px * px + pz * pz - k2 * py * py

    best_t = max_t
    best_n = None

    if abs(a) > 1e-9:
        disc = b * b - 4.0 * a * c
        if disc >= 0.0:
            sq = math.sqrt(disc)
            inv_2a = 0.5 / a
            t1 = (-b - sq) * inv_2a
            t2 = (-b + sq) * inv_2a
            if t1 > t2:
                t1, t2 = t2, t1
            for t in (t1, t2):
                if 1e-4 < t < best_t:
                    hy = oy + t * dy
                    if y0 <= hy <= y1:
                        hx = px + t * dx
                        hz = pz + t * dz
                        ny = k2 * (y1 - hy)
                        inv = 1.0 / math.sqrt(hx * hx + ny * ny + hz * hz)
                        best_t = t
                        best_n = (hx * inv, ny * inv, hz * inv)
                        break

    if abs(dy) > 1e-8:
        t = (y0 - oy) / dy
        if 1e-4 < t < best_t:
            hx = px + t * dx
            hz = pz + t * dz
            if hx * hx + hz * hz <= r0 * r0:
                best_t = t
                best_n = (0.0, -1.0, 0.0)

    if best_n is None:
        return None
    return best_t, best_n[0], best_n[1], best_n[2]


def ray_sphere(ox, oy, oz, dx, dy, dz, cx, cy, cz, r, max_t):
    px = ox - cx
    py = oy - cy
    pz = oz - cz
    b = px * dx + py * dy + pz * dz
    c = px * px + py * py + pz * pz - r * r
    disc = b * b - c
    if disc < 0.0:
        return None
    t = -b - math.sqrt(disc)
    if 1e-4 < t < max_t:
        inv_r = 1.0 / r
        return t, (px + t * dx) * inv_r, (py + t * dy) * inv_r, (pz + t * dz) * inv_r
    return None
