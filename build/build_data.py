#!/usr/bin/env python3
"""Turn raw league feeds (raw.json) + video sync (sync.json, optional) into site/data.js."""
import json, os, re, sys, datetime, math

HERE = os.path.abspath(os.environ.get('AZS_DIR') or os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
raw = json.load(open(os.path.join(HERE, 'raw.json')))
LEAGUE = raw.get('league', 'pwhl')
sync_path = os.path.join(HERE, 'sync.json')
sync = json.load(open(sync_path)) if os.path.exists(sync_path) else {}

VIDEO = {  # game id -> YouTube replay id (from the PWHL channel)
    '365': 'u4V9KNU_3k4', '367': 'z1SvBRMIBSU', '366': 'n5GLcR_YTP4', '368': 'nwKrktXuUlg',
    '369': 'lZcCBMu41dY', '370': 'IFRsHNEGr18', '371': 'aR7VuMOW5Vg', '372': 'yCvCJuuyeqE',
    '377': 'x3Pjj1cQ1SU', '378': 'xUbafKEmsr4', '373': 'kHZaF6Hc8qM', '379': 'jb6fERloPNk',
    '380': 'Q675x96rs_Y', '381': '1760j0WTq9A', '374': '2wJN48dQ-es', '375': '7Y9vlSEjuvI',
    '382': 'blJltiHfP5s',
}
extra_video = os.path.join(HERE, 'videos.json')
if LEAGUE != 'pwhl':
    VIDEO = {}
elif os.path.exists(extra_video):
    VIDEO.update(json.load(open(extra_video)))


def i(x, d=0):
    try:
        return int(float(x))
    except (TypeError, ValueError):
        return d


def mmss(s):
    """'m:ss' or 'mm:ss' -> seconds"""
    if s is None:
        return None
    m = re.match(r'^(\d+):(\d\d)', str(s).strip())
    return int(m.group(1)) * 60 + int(m.group(2)) if m else None


# ---------- teams ----------
TEAMS = {}
for t in raw['teams']:
    if str(t.get('id')) in ('-1', ''):
        continue
    TEAMS[str(t['id'])] = {'c': t['team_code'], 'n': t['name'], 'k': t.get('nickname', ''), 'conf': ''}
    if t.get('division'):
        TEAMS[str(t['id'])]['div'] = t['division']
code2id = {v['c']: k for k, v in TEAMS.items()}
for tid, r in raw['rosters'].items():
    if tid in TEAMS and isinstance(r, dict):
        TEAMS[tid]['conf'] = (r.get('divisionName') or '').replace(' Conference', '')

# ---------- schedule ----------
SCHED = []
for g in raw['sched']:
    st = g.get('game_status', '')
    fin = g.get('final') == '1' or 'final' in st.lower()
    kind = 'SO' if g.get('shootout') == '1' else ('OT' if g.get('overtime') == '1' else '')
    if fin and not kind:
        kind = 'SO' if 'SO' in st else ('OT' if 'OT' in st else '')
    SCHED.append({
        'id': str(g['id']), 'd': g.get('GameDateISO8601'), 'h': str(g['home_team']), 'v': str(g['visiting_team']),
        'hs': i(g.get('home_goal_count')), 'vs': i(g.get('visiting_goal_count')),
        'st': st, 'f': 1 if fin else 0, 'live': 1 if (g.get('started') == '1' and not fin) else 0,
        'k': kind, 'ven': (g.get('venue_name') or '').split('|')[0].strip(), 'att': i(g.get('attendance')),
        'no': i(g.get('game_number')),
    })
SCHED.sort(key=lambda g: (g['d'] or '', g['id']))

# ---------- standings ----------
STAND = []
for r in raw['standings'][0]['sections'][0]['data']:
    r = r['row']
    tid = code2id.get(r['team_code'])
    STAND.append({'t': tid, 'gp': i(r['games_played']), 'pts': i(r['points']), 'rw': i(r['regulation_wins']),
                  'otw': i(r['non_reg_wins']), 'otl': i(r['non_reg_losses']), 'l': i(r['losses']),
                  'gf': i(r['goals_for']), 'ga': i(r['goals_against']), 'pct': r['percentage'],
                  'stk': r.get('streak_wl', ''), 'gr': i(r.get('games_remaining'))})

# ---------- season stats ----------
SK = []
for r in raw['skaters'][0]['sections'][0]['data']:
    r = r['row']
    SK.append({'id': str(r['player_id']), 't': code2id.get(r['team_code'], ''), 'pos': r['position'], 'rk': i(r['rookie']),
               'gp': i(r['games_played']), 'g': i(r['goals']), 'a': i(r['assists']), 'p': i(r['points']),
               'pm': i(r['plus_minus']), 'pim': i(r['penalty_minutes']), 'ppg': i(r['power_play_goals']),
               'ppa': i(r['power_play_assists']), 'shg': i(r['short_handed_goals']), 'sha': i(r['short_handed_assists']),
               'sog': i(r['shots']), 'fow': i(r['faceoff_wins']), 'foa': i(r['faceoff_attempts']), 'hit': i(r['hits']),
               'blk': i(r['shots_blocked_by_player']), 'toi': mmss(r['ice_time_minutes_seconds']) or 0,
               'name': r['name']})
GK = []
for r in raw['goalies'][0]['sections'][0]['data']:
    r = r['row']
    GK.append({'id': str(r['player_id']), 't': code2id.get(r['team_code'], ''), 'rk': i(r['rookie']),
               'gp': i(r['games_played']), 'min': mmss(r['minutes_played']) or 0, 'ga': i(r['goals_against']),
               'so': i(r['shutouts']), 'w': i(r['wins']), 'l': i(r['losses']), 'otl': i(r['ot_losses']),
               'sol': i(r['shootout_losses']), 'sv': i(r['saves']), 'sa': i(r['shots']), 'name': r['name']})

# ---------- past seasons: career rows ----------
CAREER, CAREERG = {}, {}
HIST = raw.get('hist', {})
for sid in sorted(HIST, key=int):
    h = HIST[sid]
    nm = h['name'].replace(' Regular Season', '')
    po = 1 if h.get('playoff') else 0
    for r in h['skaters'][0]['sections'][0]['data']:
        r = r['row']
        CAREER.setdefault(str(r['player_id']), []).append(
            [nm, po, r.get('team_code', ''), i(r['games_played']), i(r['goals']), i(r['assists']), i(r['points']),
             i(r['plus_minus']), i(r['penalty_minutes']), i(r['shots']), mmss(r.get('ice_time_minutes_seconds')) or 0])
    for r in h['goalies'][0]['sections'][0]['data']:
        r = r['row']
        CAREERG.setdefault(str(r['player_id']), []).append(
            [nm, po, r.get('team_code', ''), i(r['games_played']), i(r['wins']), i(r['losses']), i(r['ot_losses']),
             i(r['saves']), i(r['shots']), i(r['goals_against']), mmss(r['minutes_played']) or 0, i(r['shutouts'])])

# ---------- team power ratings (Elo) and win chances ----------
# Every PWHL game since 2024. Home ice +50, K 8 with a margin-of-victory multiplier (OT/SO count as one
# goal), ratings move halfway back to 1500 before each new regular season, new teams start at 1450.
# Calibrated on 2024-25 through 2026-27 results (log loss 0.666 vs 0.693 for a coin flip).
ELO_K, ELO_HFA, ELO_REG, ELO_NEW = 8, 50, 0.5, 50
ELO, WP, ELOD, ELOH = {}, {}, {}, {}
_eg = [(sid, g) for sid in sorted(HIST, key=int) for g in HIST[sid]['sched']]
_cur = [('cur', g) for g in raw['sched'] if 'final' in (g.get('game_status') or '').lower() or g.get('final') == '1']
_eg = sorted(_eg, key=lambda x: (x[1].get('GameDateISO8601') or x[1]['date_played'], int(x[1]['game_id']))) + \
      sorted(_cur, key=lambda x: (x[1].get('GameDateISO8601') or x[1]['date_played'], int(x[1]['game_id'])))
_last = None
_first = sorted(HIST, key=int)[0] if HIST else None
for sid, g in _eg:
    reg_season = sid == 'cur' or not HIST[sid].get('playoff')
    if sid != _last and reg_season and _last is not None:
        for t in ELO:
            ELO[t] = 1500 + (ELO[t] - 1500) * (1 - ELO_REG)
    _last = sid
    hh, vv = str(g['home_team']), str(g['visiting_team'])
    for t in (hh, vv):
        ELO.setdefault(t, 1500 - (0 if sid == _first else ELO_NEW))
    hs, vs = i(g['home_goal_count']), i(g['visiting_goal_count'])
    pr = 1 / (1 + 10 ** (-(ELO[hh] + ELO_HFA - ELO[vv]) / 400))
    if sid == 'cur':
        WP[str(g['game_id'])] = round(pr, 3)
        for t in (hh, vv):
            ELOH.setdefault(t, [['', round(ELO[t], 1)]])
    if hs == vs:
        continue
    y = 1 if hs > vs else 0
    margin = 1 if (str(g.get('overtime')) == '1' or str(g.get('shootout')) == '1') else abs(hs - vs)
    wd = (ELO[hh] + ELO_HFA - ELO[vv]) if y else (ELO[vv] - ELO[hh] - ELO_HFA)
    d = ELO_K * math.log(margin + 1) * 2.2 / (wd * 0.001 + 2.2) * (y - pr)
    ELO[hh] += d
    ELO[vv] -= d
    if sid == 'cur':
        ELOD[str(g['game_id'])] = round(d, 1)
        ELOH[hh].append([str(g['game_id']), round(ELO[hh], 1)])
        ELOH[vv].append([str(g['game_id']), round(ELO[vv], 1)])
for g in raw['sched']:
    gid = str(g['game_id'])
    if gid in WP:
        continue
    hh, vv = str(g['home_team']), str(g['visiting_team'])
    if hh in ELO or vv in ELO:
        rh, rv = ELO.get(hh, 1500 - ELO_NEW), ELO.get(vv, 1500 - ELO_NEW)
        WP[gid] = round(1 / (1 + 10 ** (-(rh + ELO_HFA - rv) / 400)), 3)
ELO = {t: round(v, 1) for t, v in ELO.items() if t in TEAMS}
print('ratings', sorted(((round(v), TEAMS[t]['c'] if isinstance(TEAMS[t], dict) and 'c' in TEAMS[t] else t) for t, v in ELO.items()), reverse=True))

# ---------- players (bios) ----------
PL = {}
for tid, r in raw['rosters'].items():
    if tid not in TEAMS or not isinstance(r, dict):
        continue
    for sec in r['roster'][0]['sections']:
        if sec['title'] == 'Coaches':
            continue
        for row in sec['data']:
            row = row['row']
            pid = str(row.get('player_id') or '')
            if not pid:
                continue
            nm = row.get('name', '')
            PL[pid] = {'n': nm, 'j': row.get('tp_jersey_number', ''), 'pos': row.get('position', ''),
                       'sh': row.get('shoots') or row.get('catches') or '', 'ht': row.get('h', ''),
                       'dob': row.get('birthdate', ''), 'ht2': row.get('hometown', ''), 't': tid}


def add_player(info, tid):
    pid = str(info['id'])
    if pid not in PL:
        PL[pid] = {'n': f"{info.get('firstName','')} {info.get('lastName','')}".strip(), 'j': str(info.get('jerseyNumber', '')),
                   'pos': info.get('position', ''), 'sh': '', 'ht': '', 'dob': info.get('birthDate', ''), 'ht2': '', 't': tid}
    p = PL[pid]
    if not p.get('f'):
        p['f'] = info.get('firstName', '')
        p['l'] = info.get('lastName', '')
    return pid


for s in SK + GK:
    if s['id'] not in PL:
        PL[s['id']] = {'n': s['name'], 'j': '', 'pos': s.get('pos', 'G'), 'sh': '', 'ht': '', 'dob': '', 'ht2': '', 't': s['t']}

# ---------- box scores, shifts ----------
BOX, SHIFTS = {}, {}
for gid, G in raw['games'].items():
    s = G.get('sum')
    if not s:
        continue
    side_tid = {'h': str(s['homeTeam']['info']['id']), 'v': str(s['visitingTeam']['info']['id'])}
    b = {'per': [], 'goals': [], 'pens': [], 'sk': {}, 'gk': {}, 'ts': {}, 'stars': [], 'so': None}
    for side, key in (('h', 'homeTeam'), ('v', 'visitingTeam')):
        T = s[key]
        st = T['stats']
        b['ts'][side] = {'sog': i(st.get('shots')), 'g': i(st.get('goals')), 'hit': i(st.get('hits')),
                         'ppg': i(st.get('powerPlayGoals')), 'ppo': i(st.get('powerPlayOpportunities')),
                         'pim': i(st.get('penaltyMinuteCount')), 'fow': i(st.get('faceoffWins')),
                         'foa': i(st.get('faceoffAttempts'))}
        rows = []
        for p in T['skaters']:
            pid = add_player(p['info'], side_tid[side])
            x = p['stats']
            rows.append([pid, i(x['goals']), i(x['assists']), i(x['plusMinus']), i(x['shots']), i(x['hits']),
                         i(x['blockedShots']), i(x['faceoffWins']), i(x['faceoffAttempts']), i(x['penaltyMinutes']),
                         mmss(x.get('toi')) or 0, i(p.get('starting'))])
        b['sk'][side] = rows
        rows = []
        for p in T['goalies']:
            pid = add_player(p['info'], side_tid[side])
            x = p['stats']
            rows.append([pid, mmss(x.get('timeOnIce')) or 0, i(x.get('shotsAgainst')), i(x.get('goalsAgainst')),
                         i(x.get('saves')), i(p.get('starting'))])
        b['gk'][side] = rows
        b['coach'] = b.get('coach', {})
        b['coach'][side] = [f"{c.get('firstName','')} {c.get('lastName','')}".strip() + (f" ({c['role']})" if c.get('role') else '')
                            for c in T.get('coaches', [])]
    for per in s['periods']:
        pid_ = i(per['info']['id'])
        ps = per['stats']
        b['per'].append([per['info'].get('longName') or str(pid_), i(ps.get('visitingGoals')), i(ps.get('homeGoals')),
                         i(ps.get('visitingShots')), i(ps.get('homeShots'))])
        for g in per['goals']:
            pr = g.get('properties', {})
            fl = ''.join(k for k, f in (('PP', 'isPowerPlay'), ('SH', 'isShortHanded'), ('EN', 'isEmptyNet'),
                                         ('PS', 'isPenaltyShot'), ('GW', 'isGameWinningGoal')) if str(pr.get(f)) == '1')
            tid = str(g['team']['id'])
            b['goals'].append({'p': pid_, 'e': mmss(g['time']), 'tm': 'h' if tid == side_tid['h'] else 'v',
                               'by': add_player(g['scoredBy'], tid), 'n': g.get('scorerGoalNumber'),
                               'a': [add_player(a, tid) for a in g.get('assists', [])], 'an': g.get('assistNumbers', []),
                               'fl': fl, 'plus': [str(x['id']) for x in g.get('plus_players', [])],
                               'minus': [str(x['id']) for x in g.get('minus_players', [])]})
        for p in per['penalties']:
            tid = str(p['againstTeam']['id'])
            tb = p.get('takenBy')
            sv = p.get('servedBy')
            b['pens'].append({'p': pid_, 'e': mmss(p['time']), 'tm': 'h' if tid == side_tid['h'] else 'v',
                              'by': add_player(tb, tid) if tb else None, 'sv': add_player(sv, tid) if sv else None,
                              'min': i(p.get('minutes')), 'd': p.get('description', ''), 'pp': bool(p.get('isPowerPlay')),
                              'bench': bool(p.get('isBench'))})
    if s.get('hasShootout') and s.get('shootoutDetails'):
        sd = s['shootoutDetails']
        b['so'] = {'h': [[add_player(x['shooter'], side_tid['h']), str(x['goalie']['id']) if x.get('goalie') else '', 1 if x.get('isGoal') else 0, 1 if x.get('isGameWinningGoal') else 0] for x in sd.get('homeTeamShots', [])],
                   'v': [[add_player(x['shooter'], side_tid['v']), str(x['goalie']['id']) if x.get('goalie') else '', 1 if x.get('isGoal') else 0, 1 if x.get('isGameWinningGoal') else 0] for x in sd.get('visitingTeamShots', [])],
                   'w': 'h' if str((sd.get('winningTeam') or {}).get('id')) == side_tid['h'] else 'v'}
    b['stars'] = [str(m['player']['info']['id']) for m in s.get('mostValuablePlayers', [])]
    d = s['details']
    b['info'] = {'att': i(d.get('attendance')), 'ven': (d.get('venue') or '').split('|')[0].strip(),
                 'start': d.get('startTime', ''), 'end': d.get('endTime', ''), 'dur': d.get('duration', ''),
                 'st': d.get('status', '')}
    b['refs'] = [f"{r['firstName']} {r['lastName']}" + (f" #{r['jerseyNumber']}" if r.get('jerseyNumber') else '') for r in s.get('referees', [])]
    b['lines'] = [f"{r['firstName']} {r['lastName']}" + (f" #{r['jerseyNumber']}" if r.get('jerseyNumber') else '') for r in s.get('linesmen', [])]
    b['side'] = side_tid
    BOX[gid] = b

    # shifts: feed times are the game clock counting down, so on = period length - start_time
    sh = G.get('sh') or {}
    out = {}
    for side, key in (('h', 'home'), ('v', 'visitor')):
        for p in sh.get(key, []) or []:
            pid = str(p['player_id'])
            if pid not in PL:
                PL[pid] = {'n': f"{p.get('first_name','')} {p.get('last_name','')}".strip(), 'j': p.get('jersey_number', ''),
                           'pos': '', 'sh': '', 'ht': '', 'dob': '', 'ht2': '', 't': side_tid[side]}
            flat = []
            for x in p.get('shifts', []):
                a, c = mmss(x['start_time']), mmss(x['end_time'])
                if a is None or c is None:
                    continue
                per = i(x['period'])
                L = 1200 if per <= 3 else 300
                # feed times are the game clock (time remaining): start_time is the on time
                flat += [per, L - max(a, c), L - min(a, c)]
            # sort by period, on
            trip = sorted(zip(flat[0::3], flat[1::3], flat[2::3]))
            out[pid] = [side] + [v for t in trip for v in t]
    SHIFTS[gid] = out

# ---------- play-by-play events (who did what, when) ----------
EV = {}
def _per(x):
    x = str(x or '')
    return int(x) if x.isdigit() else (4 if 'OT' in x.upper() else 0)
def _id(x):
    return str(x['id']) if isinstance(x, dict) and x.get('id') else None
for gid, G in raw['games'].items():
    out = []
    for ev in G.get('pbp') or []:
        k = ev.get('event'); dd = ev.get('details', {})
        p = _per((dd.get('period') or {}).get('id')); e = mmss(dd.get('time'))
        if p < 1 or p > 4 or e is None:
            continue
        loc = [dd.get('xLocation'), dd.get('yLocation')] if dd.get('xLocation') is not None else None
        if k == 'shot':
            a = _id(dd.get('shooter'))
            if a: out.append(['S', p, e, [a], [], 1 if str(dd.get('isGoal')).lower() in ('1', 'true') else 0, loc + [dd.get('shotQuality') or ''] if loc else None, _id(dd.get('goalie'))])
        elif k == 'blocked_shot':
            a, bb = _id(dd.get('shooter')), _id(dd.get('blocker'))
            out.append(['B', p, e, [a] if a else [], [bb] if bb else [], 0, loc])
        elif k == 'hit':
            a, bb = _id(dd.get('player')), _id(dd.get('onPlayer'))
            out.append(['H', p, e, [a] if a else [], [bb] if bb else [], 0])
        elif k == 'faceoff':
            hp, vp = _id(dd.get('homePlayer')), _id(dd.get('visitingPlayer'))
            hw = str(dd.get('homeWin')) == '1'
            w, l = (hp, vp) if hw else (vp, hp)
            out.append(['F', p, e, [w] if w else [], [l] if l else [], 0])
        elif k == 'penalty':
            a = _id(dd.get('takenBy'))
            if a and not dd.get('isBench'):
                out.append(['P', p, e, [a], [], dd.get('description', '')])
        elif k == 'goal':
            a = _id(dd.get('scoredBy'))
            if a: out.append(['G', p, e, [a], [x for x in (_id(y) for y in dd.get('assists', [])) if x], 0, loc])
    for row in out:
        for pid in row[3] + row[4]:
            if pid not in PL:
                PL[pid] = {'n': '#' + pid, 'j': '', 'pos': '', 'sh': '', 'ht': '', 'dob': '', 'ht2': '', 't': ''}
    EV[gid] = out

ORIG_EV = json.loads(json.dumps(EV))
# ---------- manual corrections to the league's shift record ----------
FIX = {}
cpath = os.path.join(HERE, 'corrections.json')
if os.path.exists(cpath):
    for c in json.load(open(cpath)):
        for k, pp, ee in c.get('drop_plays', []):
            EV[c['g']] = [x for x in EV.get(c['g'], []) if not (x[0] == k and x[1] == pp and x[2] == ee and c['p'] in x[3] + x[4])]
        for row in c.get('add_plays', []):
            row = list(row)
            if len(row) < 7:
                src = next((x for x in ORIG_EV.get(c['g'], []) if x[0] == row[0] and x[1] == row[1] and x[2] == row[2]), None)
                row += src[6:] if src else []
            EV.setdefault(c['g'], []).append(row)
            EV[c['g']].sort(key=lambda x: (x[1], x[2]))
        if (c.get('drop_plays') or c.get('add_plays')) and not c.get('drop'):
            FIX.setdefault(c['g'], {})[c['p']] = (FIX.get(c['g'], {}).get(c['p'], '') + ' ' + c['note']).strip()
            print('correction', c['g'], c['p'], 'plays removed', c.get('drop_plays', []), 'added', c.get('add_plays', []))
            continue
        r = SHIFTS.get(c['g'], {}).get(c['p'])
        if not r:
            continue
        drop = {tuple(x) for x in c['drop']}
        trip = [tuple(r[i:i + 3]) for i in range(1, len(r), 3)]
        keep = [t for t in trip if t not in drop]
        SHIFTS[c['g']][c['p']] = [r[0]] + [v for t in keep for v in t]
        FIX.setdefault(c['g'], {})[c['p']] = c['note']
        print('correction', c['g'], c['p'], 'removed', len(trip) - len(keep), 'shifts')

# ---------- game situation and shift-record issues ----------
from analysis import strength, issues as find_issues
STR = {}
for gid, b in BOX.items():
    nper = len([x for x in b['per'] if not ('SO' in x[0] or 'hoot' in x[0])])
    STR[gid] = strength(b, nper)
FIN = {g['id'] for g in SCHED if g['f']}

# ---------- expected goals and shot attempts (Corsi) ----------
# xG: chance a shot on goal is scored, from a logistic model (xg_model.json) trained on the league's
# 2024-25 and 2025-26 shots: distance, angle, behind-the-net, rebound (same team, within 3 s), the
# league's quality tag and shot type. Empty-net shots get no xG. Attempts = shots on goal + blocked
# shots (the league doesn't record missed shots). 5v5 = both teams at five skaters with goalies in.
import math
XGM = {"coef": [0.014615, -1.053969, -0.006583, 0.701396, 0.744959, 0.581365, 0.23404, 0.515864, -0.249872, 0.221088, 0.319708], "intercept": 0.159986, "features": ["dist", "log1p_dist", "angle", "behind", "rebound", "quality", "type_Snap", "type_Slap", "type_Backhand", "type_Tip", "type_Default"], "train": {"shots": 13102, "goals": 1093, "seasons": [8, 5, 9, 6]}}  # fitted by xg/fit (sklearn logistic regression)
XG_TYPES = ['Snap', 'Slap', 'Backhand', 'Tip', 'Default']
if os.path.exists(os.path.join(HERE, 'xg_model.json')):   # a league's own model (the NHL's is fitted on NHL shots by xg_fit.py)
    XGM = json.load(open(os.path.join(HERE, 'xg_model.json')))


def xg_of(side, x, y, reb, qual, typ):
    netx = 33.0 if side == 'h' else 567.0
    dx = abs(x - netx) / 3.0
    dy = abs(y - 150) * 85 / 300.0
    dist = min(math.hypot(dx, dy), 100.0)
    ang = math.degrees(math.atan2(dy, dx)) if dx > 0 else 90.0
    behind = (x < netx) if side == 'h' else (x > netx)
    v = [dist, math.log1p(dist), ang, 1.0 if behind else 0.0, 1.0 if reb else 0.0, 1.0 if qual else 0.0]
    v += [1.0 if typ == t else 0.0 for t in XG_TYPES]
    z = XGM['intercept'] + sum(c * f for c, f in zip(XGM['coef'], v))
    return 1 / (1 + math.exp(-z))


ADV, ADVS, ADVT = {}, {}, {}
for gid, b in BOX.items():
    sidemap = {}
    for sd in ('h', 'v'):
        for r in b['sk'].get(sd, []):
            sidemap[str(r[0])] = sd
        for r in b['gk'].get(sd, []):
            sidemap[str(r[0])] = sd
    for pid, r in SHIFTS.get(gid, {}).items():
        sidemap.setdefault(pid, r[0])
    types = {}
    for ev in raw['games'].get(gid, {}).get('pbp') or []:
        if ev.get('event') == 'shot':
            dd = ev.get('details', {})
            key = (_per((dd.get('period') or {}).get('id')), mmss(dd.get('time')))
            types[key + (_id(dd.get('shooter')),)] = dd.get('shotType') or 'Default'
            types.setdefault(key, dd.get('shotType') or 'Default')
    segs = STR.get(gid, [])

    def five(p, e):
        for q in segs:
            if q[0] == p and q[1] <= e < q[2]:
                return q[3] == 5 and q[4] == 5
        return False
    sh = SHIFTS.get(gid, {})
    skaters = {pid: r for pid, r in sh.items() if PL.get(pid, {}).get('pos') != 'G'}

    def onice(sd, p, e):
        out = []
        for pid, r in skaters.items():
            if r[0] != sd:
                continue
            for i in range(1, len(r), 3):
                if r[i] == p and r[i + 1] < e <= r[i + 2]:
                    out.append(pid)
                    break
        return out
    pl, tm = {}, {sd: [0, 0, 0.0, 0.0, 0, 0, 0.0, 0.0] for sd in ('h', 'v')}
    P_ = lambda pid: pl.setdefault(pid, [0, 0.0, 0, 0, 0.0, 0.0, 0])
    last = {}
    for row in sorted((x for x in EV.get(gid, []) if x[0] in ('S', 'B') and x[3]), key=lambda x: (x[1], x[2])):
        shooter = row[3][0]
        sd = sidemap.get(shooter) or PL.get(shooter, {}).get('t') and ('h' if PL[shooter]['t'] == b.get('tid', {}).get('h') else 'v')
        if sd not in ('h', 'v'):
            continue
        od = 'v' if sd == 'h' else 'h'
        p, e = row[1], row[2]
        prev = last.get((sd, p))
        reb = prev is not None and 0 <= e - prev <= 3
        last[(sd, p)] = e
        xg = 0.0
        if row[0] == 'S' and row[6] and row[7]:
            loc = row[6]
            typ = types.get((p, e, shooter)) or types.get((p, e)) or 'Default'
            xg = xg_of(sd, loc[0], loc[1], reb, str(loc[2] if len(loc) > 2 else '').startswith('Quality'), typ)
            row[6] = loc[:3] + [round(xg, 3)]
        en = row[0] == 'S' and not row[7]
        P_(shooter)[0] += 1
        P_(shooter)[1] += xg
        tm[sd][0] += 1; tm[od][1] += 1; tm[sd][2] += xg; tm[od][3] += xg
        if five(p, e) and not en:
            tm[sd][4] += 1; tm[od][5] += 1; tm[sd][6] += xg; tm[od][7] += xg
            for pid in onice(sd, p, e):
                P_(pid)[2] += 1; P_(pid)[4] += xg
            for pid in onice(od, p, e):
                P_(pid)[3] += 1; P_(pid)[5] += xg
    # 5v5 time on ice
    fives = [(q[0], q[1], q[2]) for q in segs if q[3] == 5 and q[4] == 5]
    for pid, r in skaters.items():
        t5 = 0
        for i in range(1, len(r), 3):
            for (p, a, c) in fives:
                if r[i] == p:
                    t5 += max(0, min(r[i + 2], c) - max(r[i + 1], a))
        if t5:
            P_(pid)[6] += t5
    ADV[gid] = {'pl': {pid: [v[0], round(v[1], 3), v[2], v[3], round(v[4], 3), round(v[5], 3), v[6]] for pid, v in pl.items()},
                'tm': {sd: [v[0], v[1], round(v[2], 2), round(v[3], 2), v[4], v[5], round(v[6], 2), round(v[7], 2)] for sd, v in tm.items()}}
    if gid in FIN:
        for pid, v in ADV[gid]['pl'].items():
            t = ADVS.setdefault(pid, [0, 0, 0.0, 0, 0, 0.0, 0.0, 0])
            t[0] += 1
            for k in range(7):
                t[k + 1] += v[k]
        g = next(x for x in SCHED if x['id'] == gid)
        for sd, tid in (('h', g['h']), ('v', g['v'])):
            t = ADVT.setdefault(tid, [0] + [0] * 8)
            t[0] += 1
            for k in range(8):
                t[k + 1] += ADV[gid]['tm'][sd][k]
ADVS = {pid: [v[0], v[1], round(v[2], 2), v[3], v[4], round(v[5], 2), round(v[6], 2), v[7]] for pid, v in ADVS.items()}
ADVT = {tid: [v[0], v[1], v[2], round(v[3], 2), round(v[4], 2), v[5], v[6], round(v[7], 2), round(v[8], 2)] for tid, v in ADVT.items()}

# ---------- deep stats: 5v5 / power play / penalty kill splits, special teams, goalies ----------
# Situation for a team at each moment comes from the penalty model (STR) plus goalie shifts:
# '5v5', 'PP' (more skaters), 'PK' (fewer), 'oth' (4v4, 3v3 overtime, and any empty net).
SITS = ('5v5', 'PP', 'PK', 'oth')
NS = 16   # skater fields: toi g a1 a2 icf isf ixg cf ca sf sa xgf xga gf ga gp
DS, DG, DT = {}, {}, {}
FO, FOH, ZS, LINES, PAIRS, WW, TFO = {}, {}, {}, {}, {}, {}, {}
XGB = (0.05, 0.15)   # danger bands by xG: low < .05 <= medium < .15 <= high
starts = {}


def _sk(pid):
    return DS.setdefault(pid, {k: [0] * NS for k in SITS})


def _gk(pid):
    return DG.setdefault(pid, {'gp': 0, 'gs': 0, 'toi': 0, 'reb': 0, 'sv': 0,
                               'sit': {k: [0, 0, 0, 0.0] for k in SITS}, 'band': [[0, 0, 0.0] for _ in range(3)]})


def _tm(tid):
    return DT.setdefault(tid, {'gp': 0, 'ppo': 0, 'ppg': 0, 'tsh': 0, 'ppga': 0, 'shg': 0, 'shga': 0,
                               'sit': {k: [0, 0, 0, 0, 0, 0.0, 0.0, 0, 0] for k in SITS}})


for gid in sorted(FIN, key=int):
    b = BOX.get(gid)
    if not b:
        continue
    g = next(x for x in SCHED if x['id'] == gid)
    tid = {'h': g['h'], 'v': g['v']}
    sh = SHIFTS.get(gid, {})
    gsh = {'h': [], 'v': []}
    for pid, r in sh.items():
        if PL.get(pid, {}).get('pos') == 'G':
            for k in range(1, len(r), 3):
                gsh[r[0]].append((r[k], r[k + 1], r[k + 2], pid))
    # The league's goalie shifts have holes (whole periods, or the first minutes of one). Real pulls are
    # limited by the box score: the time a team played without its goalie = game length - goalie TOI.
    # Gaps ending a late period (trailing-team pulls) and short ones (delayed penalties) are taken as real
    # pulls until that budget is used; any other gap is missing data and the goalie is put back in net.
    pend = {}
    for (p, a, c, nh, nv) in STR.get(gid, []):
        pend[p] = max(pend.get(p, 0), c)
    for sd in 'hv':
        rows_ = [r for r in b['gk'].get(sd, []) if r[1] > 0]
        if not rows_:
            continue
        main = str(max(rows_, key=lambda r: r[1])[0])
        budget = sum(pend.values()) - sum(r[1] for r in rows_)
        gaps = []
        for p, end in pend.items():
            iv_ = sorted((x, y, pid) for (q, x, y, pid) in gsh[sd] if q == p)
            t = 0
            prev_pid = None
            for (x, y, pid) in iv_:
                if x > t:
                    gaps.append((p, t, x, prev_pid or pid))
                t = max(t, y)
                prev_pid = pid
            if t < end:
                gaps.append((p, t, end, prev_pid or main))
        late = max(pend) if pend else 3
        order = sorted(gaps, key=lambda g_: (0 if (g_[2] == pend[g_[0]] and g_[0] >= min(3, late) and g_[1] > 0) else 1, g_[2] - g_[1]))
        for (p, x, y, pid) in order:
            ln = y - x
            if ln <= budget + 5 and (ln <= 60 or (y == pend[p] and p >= 3 and x > 0)):
                budget -= ln
                continue
            gsh[sd].append((p, x, y, pid))
    ivs = []
    for (p, a, c, nh, nv) in STR.get(gid, []):
        cuts = {a, c}
        for sd in 'hv':
            for (q, x, y, _) in gsh[sd]:
                if q == p:
                    if a < x < c: cuts.add(x)
                    if a < y < c: cuts.add(y)
        cuts = sorted(cuts)
        for x, y in zip(cuts, cuts[1:]):
            mid = (x + y) / 2
            gin = {sd: (not gsh[sd]) or any(q == p and gx <= mid < gy for (q, gx, gy, _) in gsh[sd]) for sd in 'hv'}
            ivs.append((p, x, y, nh, nv, gin['h'], gin['v']))

    def sit_of(iv, sd):
        p, x, y, nh, nv, gh, gv = iv
        own, opp = (nh, nv) if sd == 'h' else (nv, nh)
        if not (gh and gv):
            return 'oth'
        if own == 5 and opp == 5:
            return '5v5'
        return 'PP' if own > opp else 'PK' if own < opp else 'oth'

    def iv_at(p, e):
        for iv in ivs:
            if iv[0] == p and (iv[1] < e <= iv[2] or (e == 0 and iv[1] == 0)):
                return iv
        return None

    def onice(sd, p, e):
        out = []
        for pid, r in sh.items():
            if r[0] != sd or PL.get(pid, {}).get('pos') == 'G':
                continue
            for k in range(1, len(r), 3):
                if r[k] == p and r[k + 1] < e <= r[k + 2]:
                    out.append(pid)
                    break
        return out

    def goalie_in(sd, p, e):
        for (q, x, y, pid) in gsh[sd]:
            if q == p and x < e <= y:
                return pid
        return None
    # time on ice by situation (skaters, goalies, teams)
    for sd in 'hv':
        T_ = _tm(tid[sd])['sit']
        for iv in ivs:
            T_[sit_of(iv, sd)][0] += iv[2] - iv[1]
    gacc = {}
    for sd in 'hv':
        for (q, x, y, pid) in gsh[sd]:
            a_ = gacc.setdefault(pid, [sd, {k: 0 for k in SITS}, False])
            if q == 1 and x == 0:
                a_[2] = True
            for iv in ivs:
                if iv[0] == q:
                    ov = min(y, iv[2]) - max(x, iv[1])
                    if ov > 0:
                        a_[1][sit_of(iv, sd)] += ov
    for pid, (sd, acc, started) in gacc.items():
        G_ = _gk(pid)
        tot = sum(acc.values())
        if tot > 0:
            G_['gp'] += 1
            G_['toi'] += tot
            for k in SITS:
                G_['sit'][k][0] += acc[k]
            if started:
                G_['gs'] += 1
                row = next((x for x in b['gk'].get(sd, []) if str(x[0]) == pid), None)
                if row:
                    starts.setdefault(pid, []).append((row[2], row[3]))
    for pid, r in sh.items():
        sd = r[0]
        if PL.get(pid, {}).get('pos') == 'G':
            continue
        acc = {k: 0 for k in SITS}
        for k in range(1, len(r), 3):
            q, x, y = r[k], r[k + 1], r[k + 2]
            for iv in ivs:
                if iv[0] == q:
                    ov = min(y, iv[2]) - max(x, iv[1])
                    if ov > 0:
                        acc[sit_of(iv, sd)] += ov
        if True:
            S_ = _sk(pid)
            for k in SITS:
                S_[k][0] += acc[k]
                if acc[k] > 0:
                    S_[k][15] += 1
    # shot attempts, shots, xG; goalie shots faced, danger bands, rebounds
    side_of = {}
    for sd in 'hv':
        for r in b['sk'].get(sd, []):
            side_of[str(r[0])] = sd
    for pid, r in sh.items():
        side_of.setdefault(pid, r[0])
    rows = sorted((x for x in EV.get(gid, []) if x[0] in ('S', 'B') and x[3]), key=lambda x: (x[1], x[2]))
    for n_, row in enumerate(rows):
        shooter = row[3][0]
        sd = side_of.get(shooter)
        if sd not in ('h', 'v'):
            continue
        od = 'v' if sd == 'h' else 'h'
        p, e = row[1], row[2]
        iv = iv_at(p, e)
        if not iv:
            continue
        s1, s2 = sit_of(iv, sd), sit_of(iv, od)
        on_g = row[0] == 'S'
        xg = (row[6][3] if on_g and row[6] and len(row[6]) > 3 else 0.0) or 0.0
        S_ = _sk(shooter)[s1]
        S_[4] += 1
        if on_g:
            S_[5] += 1
            S_[6] += xg
        Tf, Ta = _tm(tid[sd])['sit'][s1], _tm(tid[od])['sit'][s2]
        Tf[1] += 1; Ta[2] += 1
        if on_g:
            Tf[3] += 1; Ta[4] += 1; Tf[5] += xg; Ta[6] += xg
        for pid in onice(sd, p, e):
            X = _sk(pid)[s1]; X[7] += 1
            if on_g: X[9] += 1; X[11] += xg
        for pid in onice(od, p, e):
            X = _sk(pid)[s2]; X[8] += 1
            if on_g: X[10] += 1; X[12] += xg
        gk = str(row[7]) if on_g and row[7] else None
        if gk:
            G_ = _gk(gk)
            goal = bool(row[5])
            st = G_['sit'][s2]
            st[1] += 1; st[2] += 1 if goal else 0; st[3] += xg
            bi = 0 if xg < XGB[0] else 1 if xg < XGB[1] else 2
            G_['band'][bi][0] += 1; G_['band'][bi][1] += 1 if goal else 0; G_['band'][bi][2] += xg
            if not goal:
                G_['sv'] += 1
                nx = rows[n_ + 1] if n_ + 1 < len(rows) else None
                if nx and nx[1] == p and 0 <= nx[2] - e <= 3 and side_of.get(nx[3][0]) == sd:
                    G_['reb'] += 1
    # goals and points by situation (official goal list)
    for gl in b['goals']:
        sd = gl['tm']
        od = 'v' if sd == 'h' else 'h'
        iv = iv_at(gl['p'], gl['e'])
        if not iv or sd not in ('h', 'v'):
            continue
        s1, s2 = sit_of(iv, sd), sit_of(iv, od)
        _sk(gl['by'])[s1][1] += 1
        for k, a in enumerate(gl.get('a') or []):
            _sk(a)[s1][2 + min(k, 1)] += 1
        for pid in onice(sd, gl['p'], gl['e']):
            _sk(pid)[s1][13] += 1
        for pid in onice(od, gl['p'], gl['e']):
            _sk(pid)[s2][14] += 1
        _tm(tid[sd])['sit'][s1][7] += 1
        _tm(tid[od])['sit'][s2][8] += 1
        if 'SH' in (gl.get('fl') or ''):
            _tm(tid[sd])['shg'] += 1
            _tm(tid[od])['shga'] += 1
    # ----- faceoffs (zone, situation, head-to-head) and zone starts -----
    # Home attacks the left net: its offensive zone is x < 225 (blue line), visitors' is x > 375.
    def zone_of(sd, x):
        if x is None:
            return None
        if x < 225:
            return 'OZ' if sd == 'h' else 'DZ'
        if x > 375:
            return 'DZ' if sd == 'h' else 'OZ'
        return 'NZ'
    FOI = {'OZ': 0, 'NZ': 2, 'DZ': 4, '5v5': 6, 'PP': 8, 'PK': 10}
    fos = []
    for ev in raw['games'].get(gid, {}).get('pbp') or []:
        if ev.get('event') != 'faceoff':
            continue
        dd = ev.get('details', {})
        hp, vp = _id(dd.get('homePlayer')), _id(dd.get('visitingPlayer'))
        p_, e_ = _per((dd.get('period') or {}).get('id')), mmss(dd.get('time'))
        if e_ is None:
            continue
        fos.append((p_, e_, hp, vp, str(dd.get('homeWin')) == '1', dd.get('xLocation')))
    for (p_, e_, hp, vp, hw, x) in fos:
        iv = iv_at(p_, e_ + 0.5) or iv_at(p_, e_)
        for sd, pid, opp, won in (('h', hp, vp, hw), ('v', vp, hp, not hw)):
            if not pid:
                continue
            a_ = FO.setdefault(pid, [0] * 12)
            tf = TFO.setdefault(tid[sd], [0] * 12)
            z = zone_of(sd, x)
            keys = [z] if z else []
            if iv:
                st_ = sit_of(iv, sd)
                if st_ in FOI:
                    keys.append(st_)
            for k in keys:
                a_[FOI[k]] += 1 if won else 0
                a_[FOI[k] + 1] += 1
                tf[FOI[k]] += 1 if won else 0
                tf[FOI[k] + 1] += 1
            if opp:
                h_ = FOH.setdefault(pid, {}).setdefault(opp, [0, 0])
                h_[0 if won else 1] += 1
    # zone starts: a shift that begins exactly on a faceoff, at 5-on-5
    fo_at = {}
    for (p_, e_, hp, vp, hw, x) in fos:
        fo_at[(p_, e_)] = x
    for pid, r in sh.items():
        sd = r[0]
        if PL.get(pid, {}).get('pos') == 'G':
            continue
        for k in range(1, len(r), 3):
            key = next(((r[k], r[k + 1] + dt) for dt in (0, 1, -1) if (r[k], r[k + 1] + dt) in fo_at), None)
            if key and r[k + 1] > 0:
                iv = iv_at(key[0], key[1] + 0.5)
                if iv and sit_of(iv, sd) == '5v5':
                    z = zone_of(sd, fo_at[key])
                    if z:
                        a_ = ZS.setdefault(pid, [0, 0, 0])
                        a_[('OZ', 'NZ', 'DZ').index(z)] += 1
    # ----- 5-on-5 lines, defence pairs and teammate pairs (with or without) -----
    isD = lambda pid: 'D' in (PL.get(pid, {}).get('pos') or '')
    cuts_by_p = {}
    for pid, r in sh.items():
        for k in range(1, len(r), 3):
            cuts_by_p.setdefault(r[k], set()).update((r[k + 1], r[k + 2]))
    for iv in ivs:
        cuts_by_p.setdefault(iv[0], set()).update((iv[1], iv[2]))

    def unit_keys(sd, members):
        F_ = tuple(sorted(x for x in members if not isD(x)))
        D_ = tuple(sorted(x for x in members if isD(x)))
        out = []
        if len(F_) == 3:
            out.append((LINES, (tid[sd],) + F_))
        if len(D_) == 2:
            out.append((PAIRS, (tid[sd],) + D_))
        mem = sorted(members)
        for i_ in range(len(mem)):
            for j_ in range(i_ + 1, len(mem)):
                out.append((WW, (mem[i_], mem[j_])))
        return out
    for p_, cuts in cuts_by_p.items():
        cuts = sorted(cuts)
        for a, c in zip(cuts, cuts[1:]):
            if c <= a:
                continue
            mid = (a + c) / 2
            iv = iv_at(p_, mid)
            if not iv or sit_of(iv, 'h') != '5v5':
                continue
            for sd in 'hv':
                mem = [pid for pid, r in sh.items() if r[0] == sd and PL.get(pid, {}).get('pos') != 'G'
                       and any(r[k] == p_ and r[k + 1] < mid <= r[k + 2] for k in range(1, len(r), 3))]
                if len(mem) != 5:
                    continue
                for store, key in unit_keys(sd, mem):
                    store.setdefault(key, [0, 0, 0, 0, 0, 0.0, 0.0, 0, 0])[0] += c - a

    def unit_event(p_, e_, sd, kind, xg=0.0):
        # kind: 'att' (blocked attempt), 'shot' (on goal, not a goal), 'goal'
        od = 'v' if sd == 'h' else 'h'
        iv = iv_at(p_, e_)
        if not iv or sit_of(iv, sd) != '5v5':
            return
        for side, f in ((sd, 0), (od, 1)):
            mem = onice(side, p_, e_)
            if len(mem) != 5:
                continue
            for store, key in unit_keys(side, mem):
                a_ = store.setdefault(key, [0, 0, 0, 0, 0, 0.0, 0.0, 0, 0])
                a_[1 + f] += 1
                if kind in ('shot', 'goal'):
                    a_[3 + f] += 1
                    a_[5 + f] += xg
                if kind == 'goal':
                    a_[7 + f] += 1
    for row in rows:
        sd_ = side_of.get(row[3][0])
        if sd_ in ('h', 'v'):
            on_g = row[0] == 'S'
            xg = (row[6][3] if on_g and row[6] and len(row[6]) > 3 else 0.0) or 0.0
            unit_event(row[1], row[2], sd_, 'goal' if on_g and row[5] else 'shot' if on_g else 'att', xg)
    for sd in 'hv':
        od = 'v' if sd == 'h' else 'h'
        T_ = _tm(tid[sd])
        T_['gp'] += 1
        ts, to = b['ts'].get(sd, {}), b['ts'].get(od, {})
        T_['ppo'] += ts.get('ppo', 0); T_['ppg'] += ts.get('ppg', 0)
        T_['tsh'] += to.get('ppo', 0); T_['ppga'] += to.get('ppg', 0)
# quality starts: save % at or above the league's, or .885+ on 20 shots or fewer
_lsv = sum(x['sv'] for x in GK) / max(1, sum(x['sa'] for x in GK))
for pid, lst in starts.items():
    DG[pid]['qs'] = sum(1 for sa, ga in lst if sa and ((sa - ga) / sa >= _lsv or (sa <= 20 and (sa - ga) / sa >= .885)))
for pid, G_ in DG.items():
    G_.setdefault('qs', 0)
    for k in SITS:
        G_['sit'][k][3] = round(G_['sit'][k][3], 2)
    for bd in G_['band']:
        bd[2] = round(bd[2], 2)
DS = {pid: {k: [round(v, 2) if isinstance(v, float) else v for v in arr] for k, arr in d_.items()} for pid, d_ in DS.items()}
for t_ in DT.values():
    for k in SITS:
        t_['sit'][k][5] = round(t_['sit'][k][5], 2); t_['sit'][k][6] = round(t_['sit'][k][6], 2)
# ----- shot detail: by shot type and distance, for shooters and goalies (finished games) -----
SH_TYPES = ['Wrist', 'Snap', 'Slap', 'Backhand', 'Tip', 'Default']
SH_BANDS = (15, 30, 45)
SHT, SHZ, SHB, GKT, GKZ, SHD = {}, {}, {}, {}, {}, {}
LSHT = {t: [0, 0, 0.0] for t in SH_TYPES}
LSHZ = [[0, 0, 0.0] for _ in range(4)]


def shot_dist(side, x, y):
    netx = 33.0 if side == 'h' else 567.0
    return min(math.hypot(abs(x - netx) / 3.0, abs(y - 150) * 85 / 300.0), 100.0)


for gid in sorted(FIN, key=int):
    g = next((x for x in SCHED if x['id'] == gid), None)
    if not g:
        continue
    tside = {str(g['h']): 'h', str(g['v']): 'v'}
    typ = {}
    for ev in raw['games'].get(gid, {}).get('pbp') or []:
        if ev.get('event') in ('shot', 'blocked_shot'):
            dd = ev.get('details', {})
            key = (ev['event'][0], _per((dd.get('period') or {}).get('id')), mmss(dd.get('time')), _id(dd.get('shooter')))
            typ[key] = (dd.get('shotType') or 'Default', tside.get(str(dd.get('shooterTeamId'))))
    for x in EV.get(gid, []):
        if x[0] not in ('S', 'B') or not x[3]:
            continue
        pid = x[3][0]
        t_, sd = typ.get((x[0].lower() if x[0] == 'B' else 's', x[1], x[2], pid), ('Default', None))
        if t_ not in SH_TYPES:
            t_ = 'Default'
        if x[0] == 'B':
            SHB[pid] = SHB.get(pid, 0) + 1
            continue
        loc = x[6]
        if not loc or sd is None:
            continue
        xg = loc[3] if len(loc) > 3 and loc[3] is not None else 0.0
        goal = 1 if x[5] else 0
        d_ = shot_dist(sd, loc[0], loc[1])
        band = sum(1 for b_ in SH_BANDS if d_ >= b_)
        for store, k_ in ((SHT.setdefault(pid, {}), t_),):
            a_ = store.setdefault(k_, [0, 0, 0.0])
            a_[0] += 1; a_[1] += goal; a_[2] += xg
        z_ = SHZ.setdefault(pid, [[0, 0, 0.0] for _ in range(4)])[band]
        z_[0] += 1; z_[1] += goal; z_[2] += xg
        dd_ = SHD.setdefault(pid, [0.0, 0])
        dd_[0] += d_; dd_[1] += 1
        LSHT[t_][0] += 1; LSHT[t_][1] += goal; LSHT[t_][2] += xg
        LSHZ[band][0] += 1; LSHZ[band][1] += goal; LSHZ[band][2] += xg
        gk = x[7] if len(x) > 7 else None
        if gk:
            a_ = GKT.setdefault(str(gk), {}).setdefault(t_, [0, 0, 0.0])
            a_[0] += 1; a_[1] += goal; a_[2] += xg
            z_ = GKZ.setdefault(str(gk), [[0, 0, 0.0] for _ in range(4)])[band]
            z_[0] += 1; z_[1] += goal; z_[2] += xg
rd = lambda v: [round(q, 3) if isinstance(q, float) else q for q in v]
SHOTS_OUT = {'types': SH_TYPES, 'bands': list(SH_BANDS),
             't': {pid: {k: rd(v) for k, v in d_.items()} for pid, d_ in SHT.items()},
             'z': {pid: [rd(v) for v in z_] for pid, z_ in SHZ.items()},
             'b': SHB, 'd': {pid: round(v[0] / v[1], 1) for pid, v in SHD.items() if v[1]},
             'gt': {pid: {k: rd(v) for k, v in d_.items()} for pid, d_ in GKT.items()},
             'gz': {pid: [rd(v) for v in z_] for pid, z_ in GKZ.items()},
             'lt': {k: rd(v) for k, v in LSHT.items()}, 'lz': [rd(v) for v in LSHZ]}
print('shot detail: shooters', len(SHT), 'goalies', len(GKT), 'league by type', {k: v[:2] for k, v in LSHT.items()})
# ----- hits, penalties, officials, scoring splits, shootouts (finished games) -----
HIT, HITP, PEN, TPEN, REF, SPL, SOS, SOG_ = {}, {}, {}, {}, {}, {}, {}, {}
for gid in sorted(FIN, key=int):
    g = next((x for x in SCHED if x['id'] == gid), None)
    b = BOX.get(gid)
    if not g or not b:
        continue
    tside = {str(g['h']): 'h', str(g['v']): 'v'}
    side_of = {}
    for sd in 'hv':
        for r in b['sk'].get(sd, []):
            side_of[str(r[0])] = sd
    pens = {'h': 0, 'v': 0}
    ppo = 0
    for ev in raw['games'].get(gid, {}).get('pbp') or []:
        dd = ev.get('details', {})
        if ev.get('event') == 'hit':
            a, bb = _id(dd.get('player')), _id(dd.get('onPlayer'))
            sd = tside.get(str(dd.get('teamId'))) or side_of.get(a)
            x = dd.get('xLocation')
            if a:
                h_ = HIT.setdefault(a, [0, 0, 0, 0, 0])
                h_[0] += 1
                if x is not None and sd:
                    zi = (0 if x < 225 else 2 if x > 375 else 1) if sd == 'h' else (2 if x < 225 else 0 if x > 375 else 1)
                    h_[2 + zi] += 1
                if bb:
                    HITP.setdefault(a, {}).setdefault('g', {}).setdefault(bb, 0)
                    HITP[a]['g'][bb] += 1
            if bb:
                HIT.setdefault(bb, [0, 0, 0, 0, 0])[1] += 1
                if a:
                    HITP.setdefault(bb, {}).setdefault('t', {}).setdefault(a, 0)
                    HITP[bb]['t'][a] += 1
        elif ev.get('event') == 'penalty':
            tid_ = str((dd.get('againstTeam') or {}).get('id') or '')
            sd = tside.get(tid_)
            try:
                mins = float(dd.get('minutes') or 0)
            except ValueError:
                mins = 0
            desc = (dd.get('description') or 'Other').strip() or 'Other'
            if mins >= 10 and 'isconduct' not in desc:
                desc = desc + ' (major)' if mins == 5 else desc
            bench = bool(dd.get('isBench'))
            who = _id(dd.get('takenBy'))
            if sd:
                tp = TPEN.setdefault(tid_, {'gp': set(), 'n': 0, 'm': 0, 'bench': 0, 'pp': 0, 't': {}})
                tp['n'] += 1; tp['m'] += mins; tp['bench'] += 1 if bench else 0; tp['pp'] += 1 if dd.get('isPowerPlay') else 0
                tp['t'][desc] = tp['t'].get(desc, 0) + 1
                pens[sd] += 1
            if dd.get('isPowerPlay'):
                ppo += 1
            if who and not bench:
                pe = PEN.setdefault(who, {'n': 0, 'm': 0, 't': {}})
                pe['n'] += 1; pe['m'] += mins; pe['t'][desc] = pe['t'].get(desc, 0) + 1
    for t_ in (str(g['h']), str(g['v'])):
        TPEN.setdefault(t_, {'gp': set(), 'n': 0, 'm': 0, 'bench': 0, 'pp': 0, 't': {}})['gp'].add(gid)
    for ref in b.get('refs') or []:
        rr = REF.setdefault(ref, [0, 0, 0, 0, 0])
        rr[0] += 1; rr[1] += pens['h'] + pens['v']; rr[2] += ppo; rr[3] += pens['h']; rr[4] += pens['v']
    # scoring splits: period and score state when the goal went in
    score = {'h': 0, 'v': 0}
    for x in sorted((x for x in EV.get(gid, []) if x[0] == 'G' and x[3]), key=lambda x: (x[1], x[2])):
        sd = side_of.get(x[3][0])
        if not sd:
            continue
        od = 'v' if sd == 'h' else 'h'
        st = 0 if score[sd] > score[od] else 1 if score[sd] == score[od] else 2
        pi = min(x[1], 4) - 1
        for k, pid in enumerate([x[3][0]] + list(x[4][:2])):
            sp = SPL.setdefault(pid, {'per': [[0, 0] for _ in range(4)], 'st': [[0, 0] for _ in range(3)]})
            sp['per'][pi][0 if k == 0 else 1] += 1
            sp['st'][st][0 if k == 0 else 1] += 1
        score[sd] += 1
    so = b.get('so')
    if so:
        for sd in 'hv':
            for (pid, gk, goal, gw) in so.get(sd) or []:
                if pid:
                    a_ = SOS.setdefault(str(pid), [0, 0]); a_[0] += 1; a_[1] += goal
                if gk:
                    a_ = SOG_.setdefault(str(gk), [0, 0]); a_[0] += 1; a_[1] += 0 if goal else 1
top_ = lambda d_: sorted(([k, v] for k, v in d_.items()), key=lambda r: -r[1])[:3]
HITP_OUT = {pid: {k: top_(v) for k, v in d_.items()} for pid, d_ in HITP.items()}
TPEN_OUT = {t_: {'gp': len(v['gp']), 'n': v['n'], 'm': v['m'], 'bench': v['bench'], 'pp': v['pp'], 't': sorted(([k, n] for k, n in v['t'].items()), key=lambda r: -r[1])} for t_, v in TPEN.items()}
PEN_OUT = {pid: {'n': v['n'], 'm': v['m'], 't': sorted(([k, n] for k, n in v['t'].items()), key=lambda r: -r[1])} for pid, v in PEN.items()}
print('hits', sum(v[0] for v in HIT.values()), 'penalties', sum(v['n'] for v in TPEN_OUT.values()), 'refs', len(REF), 'shootout shooters', len(SOS))
# ----- goal build-ups: recorded events from the last faceoff (or 30 s) before each goal -----
BU = {}
for gid in sorted(raw['games'], key=int):
    gg = next((x for x in SCHED if x['id'] == gid), None)
    pbp = raw['games'][gid].get('pbp') or []
    if not gg or not pbp:
        continue
    tside = {str(gg['h']): 'h', str(gg['v']): 'v'}
    evs = []
    for ev in pbp:
        k, dd = ev.get('event'), ev.get('details', {})
        p_, t_ = _per((dd.get('period') or {}).get('id')), mmss(dd.get('time'))
        x, y = dd.get('xLocation'), dd.get('yLocation')
        if t_ is None or p_ is None:
            continue
        if k == 'faceoff':
            hw = str(dd.get('homeWin')) == '1'
            evs.append([p_, t_, 'F', 'h' if hw else 'v', x, y, _id(dd.get('homePlayer') if hw else dd.get('visitingPlayer')), _id(dd.get('visitingPlayer') if hw else dd.get('homePlayer'))])
        elif k == 'hit':
            evs.append([p_, t_, 'H', tside.get(str(dd.get('teamId'))), x, y, _id(dd.get('player')), _id(dd.get('onPlayer'))])
        elif k == 'shot' and not dd.get('isGoal'):
            evs.append([p_, t_, 'S', tside.get(str(dd.get('shooterTeamId'))), x, y, _id(dd.get('shooter')), _id(dd.get('goalie'))])
        elif k == 'blocked_shot':
            evs.append([p_, t_, 'B', tside.get(str(dd.get('shooterTeamId'))), x, y, _id(dd.get('shooter')), _id(dd.get('blocker'))])
        elif k == 'goal':
            evs.append([p_, t_, 'G', tside.get(str((dd.get('team') or {}).get('id'))), x, y, _id(dd.get('scoredBy')), None])
    out = []
    for g_ in [e for e in evs if e[2] == 'G']:
        p_, t_ = g_[0], g_[1]
        fos = [e[1] for e in evs if e[0] == p_ and e[2] == 'F' and t_ - 45 <= e[1] < t_]
        start = max(fos) if fos else t_ - 30
        gi = evs.index(g_)
        seq = [e for i_, e in enumerate(evs) if e[0] == p_ and start <= e[1] <= t_ and e[4] is not None and e[3]
               and (e[1] < t_ or i_ <= gi) and (e[2] != 'G' or e is g_)]
        out.append({'p': p_, 't': t_, 'ev': [[e[1] - t_, e[2], e[3], e[4], e[5], e[6], e[7]] for e in seq]})
    if out:
        BU[gid] = out
# league scoring rates for the in-game win probability model
_toi = _gf = _pp_t = _pp_g = _sh_g = _ev_t = _ev_g = 0.0
for t_, v in DT.items():
    for sit_, a in v['sit'].items():
        _toi += a[0]; _gf += a[7]
        if sit_ == '5v5':
            _ev_t += a[0]; _ev_g += a[7]
        elif sit_ == 'PP':
            _pp_t += a[0]; _pp_g += a[7]
        elif sit_ == 'PK':
            _sh_g += a[7]
WPM = {'L': round(_gf / _toi * 3600, 3) if _toi else 2.6,
       'mpp': round((_pp_g / _pp_t) / (_ev_g / _ev_t), 3) if _pp_t and _ev_t and _ev_g else 2.3,
       'msh': round((_sh_g / _pp_t) / (_ev_g / _ev_t), 3) if _pp_t and _ev_t and _ev_g else 0.4}
print('build-ups', sum(len(v) for v in BU.values()), 'goals; win-prob rates', WPM)
LINES_OUT, PAIRS_OUT = {}, {}
for (store, out, mn) in ((LINES, LINES_OUT, 60), (PAIRS, PAIRS_OUT, 60)):
    for key, v in store.items():
        if v[0] >= mn:
            out.setdefault(key[0], []).append([list(key[1:])] + [round(x, 2) if isinstance(x, float) else x for x in v])
    for t_ in out:
        out[t_].sort(key=lambda r: -r[1])
        out[t_] = out[t_][:15]
WW_OUT = {a + '|' + b: [round(x, 2) if isinstance(x, float) else x for x in v] for (a, b), v in WW.items() if v[0] >= 120}
FOH_OUT = {pid: sorted(([o] + v for o, v in d_.items()), key=lambda r: -(r[1] + r[2]))[:10] for pid, d_ in FOH.items()}
print('faceoffs', len(FO), 'zone starts', len(ZS), 'lines', sum(len(v) for v in LINES_OUT.values()), 'pairs', sum(len(v) for v in PAIRS_OUT.values()), 'wowy pairs', len(WW_OUT))
print('deep stats: skaters', len(DS), 'goalies', len(DG), 'teams', len(DT), 'league sv%', round(_lsv, 3))
print('xG/attempts for', len(ADV), 'games; model sum xG vs goals (finished games):',
      round(sum(t[3] for t in ADVT.values()), 1), sum(len(BOX[g]['goals']) for g in FIN if g in BOX))

ISS = [] if LEAGUE != 'pwhl' else find_issues({'box': {k: v for k, v in BOX.items() if k in FIN}, 'shifts': {k: v for k, v in SHIFTS.items() if k in FIN},
                   'ev': {k: v for k, v in EV.items() if k in FIN}, 'pl': PL, 'str': {k: v for k, v in STR.items() if k in FIN}})
print('issues', len(ISS))

# ---------- video sync ----------
SYNC = {g: v for g, v in sync.items() if g in BOX}

for p in PL.values():
    for k in list(p):
        if p[k] in ('', None):
            del p[k]

DATA = {
    'league': LEAGUE,
    'season': raw['rosters'].get('1', {}).get('seasonName', '2026-27 Regular Season'),
    'asOf': datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'),
    'teams': TEAMS, 'sched': SCHED, 'stand': STAND, 'sk': SK, 'gk': GK, 'pl': PL,
    'box': BOX, 'shifts': SHIFTS, 'career': CAREER, 'careerg': CAREERG, 'ds': DS, 'dg': DG, 'dt': DT, 'bu': BU, 'wpm': WPM, 'shots': SHOTS_OUT, 'hit': HIT, 'hitp': HITP_OUT, 'pen': PEN_OUT, 'tpen': TPEN_OUT, 'ref': REF, 'spl': SPL, 'sos': SOS, 'sog': SOG_, 'fo': FO, 'foh': FOH_OUT, 'zs': ZS, 'lines': LINES_OUT, 'pairs': PAIRS_OUT, 'ww': WW_OUT, 'tfo': TFO, 'xgb': XGB, 'elo': ELO, 'wp': WP, 'elod': ELOD, 'eloh': {t: v for t, v in ELOH.items() if t in TEAMS}, 'adv': ADV, 'advs': ADVS, 'advt': ADVT, 'xgm': {'shots': XGM['train']['shots'], 'goals': XGM['train']['goals']}, 'video': VIDEO, 'sync': SYNC, 'fix': FIX, 'ev': EV, 'str': STR, 'iss': ISS,
}
os.makedirs(os.path.join(HERE, 'site'), exist_ok=True)
js = json.dumps(DATA, separators=(',', ':'), ensure_ascii=False)
open(os.path.join(HERE, 'site', 'data.json'), 'w').write(js)
print('data.json', len(js.encode()), 'bytes;', 'games w/ box', len(BOX), 'players', len(PL), 'sync', len(SYNC))
for k in ('sched', 'sk', 'pl', 'box', 'shifts', 'sync'):
    print(' ', k, len(json.dumps(DATA[k], separators=(',', ':'))))
