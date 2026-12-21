#!/usr/bin/env python3
"""Fit an expected-goals model on a league's own shots (used for the NHL; the PWHL model is built into
build_data.py). Same features as the PWHL model, so build_data.py uses it unchanged: distance,
log distance, angle, behind the net, rebound (same team, within 3 s), shot type. The NHL feed has no
shot-quality tag, so that feature is fixed at zero. Empty-net shots are left out.

Usage: AZS_DIR=nhl python3 xg_fit.py   -> writes nhl/xg_model.json
"""
import json, math, os, re
import numpy as np
from sklearn.linear_model import LogisticRegression

HERE = os.path.abspath(os.environ.get('AZS_DIR') or '.')
raw = json.load(open(os.path.join(HERE, 'raw.json')))
TYPES = ['Snap', 'Slap', 'Backhand', 'Tip', 'Default']
FEATS = ['dist', 'log1p_dist', 'angle', 'behind', 'rebound', 'quality'] + ['type_' + t for t in TYPES]


def secs(s):
    m = re.match(r'^(\d+):(\d\d)', str(s or ''))
    return int(m.group(1)) * 60 + int(m.group(2)) if m else None


def feats(side, x, y, reb, typ):
    netx = 33.0 if side == 'h' else 567.0
    dx = abs(x - netx) / 3.0
    dy = abs(y - 150) * 85 / 300.0
    dist = min(math.hypot(dx, dy), 100.0)
    ang = math.degrees(math.atan2(dy, dx)) if dx > 0 else 90.0
    behind = (x < netx) if side == 'h' else (x > netx)
    return [dist, math.log1p(dist), ang, 1.0 if behind else 0.0, 1.0 if reb else 0.0, 0.0] + [1.0 if typ == t else 0.0 for t in TYPES]


X, Y = [], []
for gid, G in raw['games'].items():
    s = G['sum']
    side = {str(s['homeTeam']['info']['id']): 'h', str(s['visitingTeam']['info']['id']): 'v'}
    rows = []
    for ev in G.get('pbp') or []:
        if ev['event'] not in ('shot', 'blocked_shot'):
            continue
        d = ev['details']
        sd = side.get(str(d.get('shooterTeamId')))
        p = int(d['period']['id']) if str(d['period']['id']).isdigit() else 4
        e = secs(d.get('time'))
        if sd is None or e is None:
            continue
        rows.append((p, e, sd, ev['event'], d))
    rows.sort(key=lambda r: (r[0], r[1]))
    last = {}
    for p, e, sd, k, d in rows:
        prev = last.get((sd, p))
        reb = prev is not None and 0 <= e - prev <= 3
        last[(sd, p)] = e
        if k != 'shot' or d.get('xLocation') is None or not d.get('goalie'):
            continue
        X.append(feats(sd, d['xLocation'], d['yLocation'], reb, d.get('shotType') or 'Default'))
        Y.append(1 if d.get('isGoal') else 0)

X, Y = np.array(X), np.array(Y)
keep = [i for i, f in enumerate(FEATS) if f != 'quality']
m = LogisticRegression(C=10.0, max_iter=2000).fit(X[:, keep], Y)
coef = [0.0] * len(FEATS)
for j, i in enumerate(keep):
    coef[i] = round(float(m.coef_[0][j]), 6)
p = m.predict_proba(X[:, keep])[:, 1]
ll = -np.mean(Y * np.log(p) + (1 - Y) * np.log(1 - p))
base = Y.mean()
ll0 = -(base * math.log(base) + (1 - base) * math.log(1 - base))
out = {'coef': coef, 'intercept': round(float(m.intercept_[0]), 6), 'features': FEATS,
       'train': {'shots': int(len(Y)), 'goals': int(Y.sum()), 'seasons': [raw.get('season_name', '')]}}
json.dump(out, open(os.path.join(HERE, 'xg_model.json'), 'w'))
print(f'{len(Y)} shots, {int(Y.sum())} goals; log loss {ll:.4f} vs {ll0:.4f} for the league rate; '
      f'xG {p.sum():.0f} vs goals {Y.sum()}')
