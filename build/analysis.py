"""Game situation (skaters per side over time) and a league-wide list of shift-record issues."""


def absT(p, e):
    return (p - 1) * 1200 + e if p <= 3 else 3600 + (p - 4) * 300 + e


def fromAbs(t):
    if t < 3600:
        return t // 1200 + 1, t % 1200
    return 4, t - 3600


def strength(b, nper):
    """Return list of [p, start, end, h_skaters, v_skaters] for the game."""
    end_abs = 3600 + (300 if nper > 3 else 0)
    pens = []
    for x in b['pens']:
        if not x.get('pp'):
            continue
        dur = {2: 120, 4: 240, 5: 300}.get(x['min'])
        if not dur:
            continue
        t = absT(x['p'], x['e'])
        pens.append({'side': x['tm'], 'start': t, 'end': t + dur, 'minor': x['min'] in (2, 4)})
    goals = sorted((absT(g['p'], g['e']), g['tm']) for g in b['goals'] if g['p'] <= 4)

    def counts(t):
        act = {'h': [q for q in pens if q['start'] <= t < q['end']], 'v': [q for q in pens if q['start'] <= t < q['end']]}
        nh = len([q for q in act['h'] if q['side'] == 'h'])
        nv = len([q for q in act['v'] if q['side'] == 'v'])
        if t >= 3600:
            return min(5, 3 + max(0, nv - nh)), min(5, 3 + max(0, nh - nv))
        return 5 - min(nh, 2), 5 - min(nv, 2)

    # power-play goals end the earliest minor of the shorthanded side
    for t, side in goals:
        h, v = counts(t - 0.5)
        me, opp = (h, v) if side == 'h' else (v, h)
        if me > opp:
            other = 'v' if side == 'h' else 'h'
            act = sorted([q for q in pens if q['side'] == other and q['start'] <= t < q['end'] and q['minor']], key=lambda q: q['end'])
            if act:
                act[0]['end'] = t
    pts = sorted({0, end_abs, 1200, 2400, 3600} | {q['start'] for q in pens} | {q['end'] for q in pens})
    pts = [x for x in pts if 0 <= x <= end_abs]
    segs = []
    for a, c in zip(pts, pts[1:]):
        if c <= a:
            continue
        h, v = counts(a)
        pa, ea = fromAbs(a)
        pc, ec = fromAbs(c)
        if pc != pa:
            ec = 1200 if pa <= 3 else 300
        if segs and segs[-1][0] == pa and segs[-1][3] == h and segs[-1][4] == v and segs[-1][2] == ea:
            segs[-1][2] = ec
        else:
            segs.append([pa, ea, ec, h, v])
    return segs


def expected_at(segs, p, e, side):
    for s in segs:
        if s[0] == p and s[1] <= e < s[2]:
            return s[3] if side == 'h' else s[4]
    return 3 if p >= 4 else 5


def issues(D):
    out = []
    pl = D['pl']
    isG = lambda pid: pl.get(pid, {}).get('pos') == 'G'
    for gid, b in D['box'].items():
        sh = D['shifts'].get(gid, {})
        trips = {pid: [(r[i], r[i + 1], r[i + 2]) for i in range(1, len(r), 3)] for pid, r in sh.items()}
        side = {pid: r[0] for pid, r in sh.items()}
        segs = D['str'].get(gid, [])
        # 1. plays with no covering shift
        for x in D['ev'].get(gid, []):
            for pid in x[3] + x[4]:
                if pid not in trips or isG(pid):
                    continue
                if not any(q == x[1] and a - 2 <= x[2] <= c + 2 for q, a, c in trips[pid]):
                    out.append({'g': gid, 'k': 'play', 'p': x[1], 'e': x[2], 'id': pid, 'ev': x[0], 'o': (x[4] if pid in x[3] else x[3])[:1], 'mine': pid in x[3], 'x': x[5]})
        # 2. goals: official on-ice list vs shifts
        for g in b['goals']:
            if g['p'] > 4:
                continue
            listed = set(g['plus'] + g['minus'])
            for pid in sorted(listed, key=lambda x: (len(str(x)), str(x))):
                if pid in trips and not isG(pid) and not any(q == g['p'] and a <= g['e'] <= c for q, a, c in trips[pid]):
                    out.append({'g': gid, 'k': 'goal_missing', 'p': g['p'], 'e': g['e'], 'id': pid, 'by': g['by'], 'gf': g['tm'] == side[pid]})
            for pid, tr in trips.items():
                if isG(pid) or pid in listed:
                    continue
                if any(q == g['p'] and a < g['e'] < c for q, a, c in tr):
                    out.append({'g': gid, 'k': 'goal_extra', 'p': g['p'], 'e': g['e'], 'id': pid, 'by': g['by'], 'gf': g['tm'] == side[pid]})
        # 3. impossible skater counts (runs of 4+ seconds)
        nper = max([t[0] for tr in trips.values() for t in tr] + [3])
        for sd in ('h', 'v'):
            mine = [pid for pid in trips if side[pid] == sd and not isG(pid)]
            for p in range(1, nper + 1):
                L = 1200 if p <= 3 else 300
                run = None
                for e in range(0, L + 1):
                    if e < L:
                        n = sum(1 for pid in mine for q, a, c in trips[pid] if q == p and a <= e < c)
                        exp = expected_at(segs, p, e, sd)
                        late = (p == 3 and e >= 1020) or p >= 4
                        bad = n > exp + (1 if late else 0)
                    else:
                        bad = False
                    if bad and run is None:
                        run = [e, n, exp]
                    elif bad:
                        run[1] = max(run[1], n)
                    elif run is not None:
                        if e - run[0] >= 4:
                            on = sorted((pid for pid in mine if any(q == p and a <= run[0] < c for q, a, c in trips[pid])), key=lambda x: int(x) if str(x).isdigit() else 0)
                            out.append({'g': gid, 'k': 'count', 'p': p, 'e': run[0], 'e2': e, 'side': sd, 'n': run[1], 'exp': run[2], 'on': on})
                        run = None
        # 4. isolated very short shifts
        for pid, tr in trips.items():
            if isG(pid):
                continue
            for i, (q, a, c) in enumerate(tr):
                if c - a < 5:
                    near = any(q2 == q and (abs(a2 - c) <= 3 or abs(c2 - a) <= 3) for j, (q2, a2, c2) in enumerate(tr) if j != i)
                    if not near:
                        out.append({'g': gid, 'k': 'short', 'p': q, 'e': a, 'e2': c, 'id': pid, 'n': i + 1})
    out.sort(key=lambda r: (r['g'], r['p'], r['e']))
    return out
