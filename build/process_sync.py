#!/usr/bin/env python3
"""OCR clock readings (ocr_raw.json: {gid: {segs: [[p, clock, vFirst, vLast, n], ...]}}) -> sync.json knots.

Each knot is [period, elapsed_seconds, video_first_seen, video_last_seen]. The site interpolates between knots.
"""
import json, math, os, sys, bisect

HERE = os.path.dirname(os.path.abspath(__file__))


def plen(p):
    return 1200 if p <= 3 else 300


def lnds(keys, w):
    """indices of the max-weight non-decreasing subsequence of keys (O(n^2), n is small)."""
    n = len(keys)
    best = [0.0] * n
    prev = [-1] * n
    for i in range(n):
        best[i] = w[i]
        for j in range(max(0, i - 400), i):
            if keys[j] <= keys[i] and best[j] + w[i] > best[i]:
                best[i] = best[j] + w[i]
                prev[i] = j
    i = max(range(n), key=lambda k: best[k]) if n else -1
    out = []
    while i >= 0:
        out.append(i)
        i = prev[i]
    return out[::-1]


def rdp(pts, tol):
    """Ramer-Douglas-Peucker on (x, y) points, vertical distance. Returns kept indices."""
    if len(pts) < 3:
        return list(range(len(pts)))
    keep = {0, len(pts) - 1}
    stack = [(0, len(pts) - 1)]
    while stack:
        a, b = stack.pop()
        (x0, y0), (x1, y1) = pts[a], pts[b]
        worst, wi = -1, -1
        for k in range(a + 1, b):
            x, y = pts[k]
            yy = y0 + (y1 - y0) * (x - x0) / ((x1 - x0) or 1)
            d = abs(y - yy)
            if d > worst:
                worst, wi = d, k
        if worst > tol:
            keep.add(wi)
            stack += [(a, wi), (wi, b)]
    return sorted(keep)


def process(segs, tol=1.0):
    rows = []
    for p, clock, vf, vl, n in segs:
        p = int(p)
        if p < 1 or p > 4:
            continue
        e = plen(p) - float(clock)
        if e < -0.5 or e > plen(p) + 0.5:
            continue
        rows.append((float(vf), float(vl), p, max(0.0, e), int(n)))
    rows.sort()
    # drop exact duplicates from overlapping resumes
    ded = []
    for r in rows:
        if ded and abs(ded[-1][0] - r[0]) < 0.05 and ded[-1][2:4] == r[2:4]:
            continue
        ded.append(r)
    rows = ded
    keys = [r[2] * 10000 + math.floor(r[3] + 1e-6) for r in rows]
    w = [min(r[4], 30) + 0.5 for r in rows]
    keep = lnds(keys, w)
    rows = [rows[i] for i in keep]
    dropped = len(keys) - len(rows)
    # merge per (period, whole elapsed second)
    m = {}
    for vf, vl, p, e, n in rows:
        k = (p, math.floor(e + 1e-6))
        if k in m:
            m[k][0] = min(m[k][0], vf)
            m[k][1] = max(m[k][1], vl)
        else:
            m[k] = [vf, vl]
    knots = []
    for p in sorted({k[0] for k in m}):
        es = sorted(k[1] for k in m if k[0] == p)
        vf = [(e, m[(p, e)][0]) for e in es]
        vl = [(e, m[(p, e)][1]) for e in es]
        idx = sorted(set(rdp(vf, tol)) | set(rdp(vl, tol)))
        knots += [[p, es[i], round(vf[i][1], 1), round(vl[i][1], 1)] for i in idx]
    return knots, dropped, len(m)


def vtime(knots, p, e, col):
    k = [x for x in knots if x[0] == p]
    if not k:
        return None
    if e <= k[0][1]:
        return k[0][col] - (k[0][1] - e)
    if e >= k[-1][1]:
        return k[-1][col] + (e - k[-1][1])
    i = 1
    while k[i][1] < e:
        i += 1
    a, b = k[i - 1], k[i]
    return a[col] + (b[col] - a[col]) * (e - a[1]) / ((b[1] - a[1]) or 1)


if __name__ == '__main__':
    raw = json.load(open(os.path.join(HERE, 'ocr_raw.json')))
    out = {}
    path = os.path.join(HERE, 'sync.json')
    if os.path.exists(path):
        out = json.load(open(path))
    for gid, r in raw.items():
        knots, dropped, nsec = process(r['segs'])
        cover = {p: len({k[1] for k in knots if k[0] == p}) for p in (1, 2, 3, 4)}
        per = {p: sum(1 for s in r['segs'] if s[0] == p) for p in (1, 2, 3, 4)}
        print(gid, 'segs', len(r['segs']), 'dropped', dropped, 'seconds seen', nsec, 'knots', len(knots), 'segs/period', per)
        out[gid] = knots
    json.dump(out, open(path, 'w'), separators=(',', ':'))


def quality(segs):
    """game seconds (per period) that sit inside unobserved stretches where video time and game time disagree."""
    rows = []
    for p, clock, vf, vl, n in segs:
        p = int(p)
        if 1 <= p <= 4:
            rows.append((float(vf), float(vl), p, max(0.0, plen(p) - float(clock)), int(n)))
    rows.sort()
    keys = [r[2] * 10000 + math.floor(r[3] + 1e-6) for r in rows]
    keep = lnds(keys, [min(r[4], 30) + 0.5 for r in rows])
    rows = [rows[i] for i in keep]
    out = {}
    for p in (1, 2, 3, 4):
        pr = [r for r in rows if r[2] == p]
        if not pr:
            out[p] = 'none'
            continue
        bad = 0
        for a, b in zip(pr, pr[1:]):
            de, dv = b[3] - a[3], b[0] - a[1]
            if de > 4 and dv - de > 8:
                bad += de
        out[p] = f"e {pr[0][3]:.0f}-{pr[-1][3]:.0f}, unsure {bad:.0f}s"
    return out
