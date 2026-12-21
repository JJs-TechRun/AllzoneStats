#!/usr/bin/env python3
"""Turn OCR rows for one game's replay into sync knots and record the video.

Usage: sync_game.py GID VIDEO_ID ROWS.json [ROWS2.json ...]
Updates sync.json and videos.json next to this script, prints coverage, trimmed stretches and
clock moments to spot-check in the video.
"""
import json, os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from assign_periods import assign
from process_sync import process, vtime

gid, video, files = sys.argv[1], sys.argv[2], sys.argv[3:]
rows = sorted((r for f in files for r in json.load(open(f))), key=lambda r: (r[0], r[1]))
import re
for r in rows:  # the wider crop can catch a stray digit after the clock (e.g. '18:124' for 18:12)
    r[3] = re.sub(r'(\d{1,2}:\d{2})\d+$', r'\1', r[3] or '')
raw = json.load(open(os.path.join(HERE, 'raw.json')))
g = next(x for x in raw['sched'] if str(x['game_id']) == gid)
nper = 4 if str(g.get('overtime', '0')) == '1' else 3
segs, ni = assign(rows, nper)
knots, dropped, nsec = process(segs)
print(f'game {gid}: {len(rows)} pictures, {ni} clock readings, {len(segs)} kept, {len(knots)} knots, {nsec} game seconds seen')
per = {}
for k in knots:
    per.setdefault(k[0], []).append(k)
for p in range(1, nper + 1):
    k = per.get(p)
    print(f'  P{p}:', f'{len(k)} knots, video {k[0][2]:.0f}-{k[-1][3]:.0f} s, clock seen from elapsed {k[0][1]} to {k[-1][1]}' if k else 'NOT IN VIDEO')
cut = 0
for a, b in zip(knots, knots[1:]):
    if a[0] == b[0] and (b[1] - a[1]) - (b[2] - a[3]) > 4:
        cut += (b[1] - a[1]) - (b[2] - a[3])
print(f'  game time trimmed by the edit: about {cut / 60:.1f} min')
print('  spot checks (seek to the video time, the scorebug should show this clock within ~1 s):')
for p in sorted(per):
    L = 300 if p == 4 else 1200
    k = per[p]
    for frac in (0.25, 0.75):
        e = round(k[0][1] + (k[-1][1] - k[0][1]) * frac)
        c = L - e
        print(f'    P{p} {c // 60}:{c % 60:02d} -> {vtime(knots, p, e, 2):.1f}')
s = json.load(open(os.path.join(HERE, 'sync.json')))
s[gid] = knots
json.dump(s, open(os.path.join(HERE, 'sync.json'), 'w'))
vp = os.path.join(HERE, 'videos.json')
v = json.load(open(vp)) if os.path.exists(vp) else {}
v[gid] = video
json.dump(v, open(vp, 'w'))
print('saved sync.json and videos.json')
