#!/usr/bin/env python3
"""rows.json (from ocr_bits.py) -> segs with periods chosen by a max-weight monotone game-time chain."""
import json, re, sys, bisect
sys.path.insert(0, '/home/claude/pwhl-data')
from process_sync import process

CL = re.compile(r'(\d{1,2}):(\d{2})(?!\d)|:(\d{2})\.(\d)|(?<![\d:])(\d{1,2})\.(\d)(?!\d)')


TEN = re.compile(r':(\d{2})\.(\d)$')


def clock(s):
    m = TEN.search(s)
    if m:
        return int(m.group(1)) + int(m.group(2)) / 10, s[:m.start()]
    ms = list(CL.finditer(s))
    if not ms:
        return None, s
    m = ms[-1]
    if m.group(1):
        mm, ss = int(m.group(1)), int(m.group(2))
        if ss >= 60 or mm > 20:
            return None, s
        return mm * 60 + ss, s[:m.start()]
    if m.group(3):
        return int(m.group(3)) + int(m.group(4)) / 10, s[:m.start()]
    v = int(m.group(5)) + int(m.group(6)) / 10
    return (v if v < 60 else None), s[:m.start()]


def hint(pre):
    pre = pre[-5:]
    if re.search(r'2N|2ND|N0$', pre): return 2
    if re.search(r'3R|3$|30$', pre): return 3
    if re.search(r'1S|15T|1T|157', pre): return 1
    if re.search(r'OT|0T', pre): return 4
    return None


def assign(rows, nper=3):
    items = []
    for i, (t0, t1, n, s, _) in enumerate(rows):
        c, pre = clock(s)
        if c is None:
            continue
        items.append((t0, t1, n, c, hint(pre)))
    items.sort(key=lambda x: (x[0], x[1]))
    cands = []  # (item index, p, T, weight)
    for k, (t0, t1, n, c, h) in enumerate(items):
        for p in range(1, nper + 1):
            if p == 4 and c > 300:
                continue
            T = (p - 1) * 1200 + ((300 if p == 4 else 1200) - c)
            w = min(n, 10) ** 0.5 * (2.0 if h == p else 1.0)
            cands.append((k, p, T, w))
    # weighted longest non-decreasing chain in item order; same item's candidates processed high-T first
    Ts = sorted({round(c[2] * 10) for c in cands})
    idx = {v: i for i, v in enumerate(Ts)}
    size = len(Ts)
    tree = [(0.0, -1)] * (size + 1)

    def query(i):  # max over [0..i]
        best = (0.0, -1)
        i += 1
        while i > 0:
            if tree[i][0] > best[0]: best = tree[i]
            i -= i & -i
        return best

    def update(i, val):
        i += 1
        while i <= size:
            if val[0] > tree[i][0]: tree[i] = val
            i += i & -i

    best_of = []
    prev = []
    byitem = {}
    for ci, c in enumerate(cands):
        byitem.setdefault(c[0], []).append(ci)
    for k in sorted(byitem):
        group = sorted(byitem[k], key=lambda ci: -cands[ci][2])
        res = []
        for ci in group:
            q = query(idx[round(cands[ci][2] * 10)])
            res.append((ci, q[0] + cands[ci][3], q[1]))
        for ci, val, pr in res:
            update(idx[round(cands[ci][2] * 10)], (val, ci))
            best_of.append((val, ci, pr))
    pred = {ci: pr for val, ci, pr in best_of}
    score = {ci: val for val, ci, pr in best_of}
    end = max(score, key=score.get)
    chain = []
    while end != -1:
        chain.append(end)
        end = pred[end]
    chain.reverse()
    segs = []
    for ci in chain:
        k, p, T, w = cands[ci]
        t0, t1, n, c, h = items[k]
        segs.append([p, c, t0, t1, n])
    return segs, len(items)


if __name__ == '__main__':
    rows = json.load(open(sys.argv[1]))
    segs, ni = assign(rows)
    print('items', ni, 'chain', len(segs))
    knots, dropped, nsec = process(segs)
    print('knots', len(knots), 'dropped', dropped, 'seconds', nsec)
    for p in (1, 2, 3):
        k = [x for x in knots if x[0] == p]
        if k:
            print('P%d' % p, len(k), k[0], k[-1])
    json.dump({'segs': segs, 'knots': knots}, open(sys.argv[2], 'w'))
