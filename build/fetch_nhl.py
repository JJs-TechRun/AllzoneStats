#!/usr/bin/env python3
"""Pull the NHL regular season from the NHL's public feeds and write raw.json in the same layout
fetch_league.py makes for the PWHL, so build_data.py builds the NHL side of the site unchanged.

Usage: fetch_nhl.py [OUT=nhl/raw.json] [SEASON=20262027]
Finished games are cached in a cache/ folder next to OUT and never fetched again.
Needs network access to api-web.nhle.com and api.nhle.com.

What changes on the way:
- Shot, hit and faceoff locations are turned into the PWHL feed's 600 x 300 rink with the home team
  shooting at the left net, so shot maps, zones and xG work the same.
- Shift times are turned into the PWHL feed's count-down clock.
- On-ice players for each goal come from the shift charts (the NHL feed doesn't list them).
- Missed shots are left out, as the PWHL feed doesn't record them.
"""
import json, os, re, sys, time, datetime as dt, urllib.request, concurrent.futures as cf

W = 'https://api-web.nhle.com/v1'
S = 'https://api.nhle.com/stats/rest/en'
UA = {'User-Agent': 'AllzoneStats/1.0 (fan site; github.com/JJs-TechRun/AllzoneStats)', 'Accept': 'application/json'}
POS = {'C': 'C', 'L': 'LW', 'R': 'RW', 'D': 'D', 'G': 'G'}
SHOT = {'wrist': 'Wrist', 'snap': 'Snap', 'slap': 'Slap', 'backhand': 'Backhand', 'tip-in': 'Tip', 'deflected': 'Tip'}
ORD = {1: '1st', 2: '2nd', 3: '3rd', 4: 'OT'}
STARTED = ('LIVE', 'CRIT', 'OFF', 'FINAL')
DONE = ('OFF', 'FINAL')


def get(url, tries=5):
    for k in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=45) as r:
                return json.loads(r.read().decode('utf-8'))
        except Exception as e:
            if k == tries - 1:
                raise RuntimeError(f'{url}: {e}')
            time.sleep(1.5 * (k + 1))


def tryget(url):
    try:
        return get(url, tries=2)
    except RuntimeError:
        return None


def nm(x):
    return (x or {}).get('default', '') if isinstance(x, dict) else (x or '')


def secs(s):
    m = re.match(r'^(\d+):(\d\d)', str(s or ''))
    return int(m.group(1)) * 60 + int(m.group(2)) if m else None


def mmss(t):
    t = max(0, int(round(t)))
    return f'{t // 60:02d}:{t % 60:02d}'


def eastern(utc, off):
    """'2026-12-20T00:00:00Z', '-05:00' -> '2026-12-19T19:00:00-05:00'"""
    t = dt.datetime.strptime(utc, '%Y-%m-%dT%H:%M:%SZ').replace(tzinfo=dt.timezone.utc)
    sign = -1 if off.startswith('-') else 1
    h, m = off[1:].split(':')
    tz = dt.timezone(sign * dt.timedelta(hours=int(h), minutes=int(m)))
    return t.astimezone(tz).isoformat()


def loc(d, side):
    """NHL feet (centre ice 0,0) -> PWHL feed pixels, home team always shooting at the left net."""
    x, y = d.get('xCoord'), d.get('yCoord')
    if x is None or y is None:
        return None, None
    if side == 'left':      # home defends the left net, so it shoots right: turn the rink around
        x, y = -x, -y
    return round((x + 100) * 3), round((42.5 - y) * 300 / 85)


def humanize(k):
    s = (k or 'Penalty').replace('-', ' ').strip()
    return s[:1].upper() + s[1:]


# ---------------------------------------------------------------- one game
def convert(gid, box, pbp, land, rr, shifts):
    home, away = box['homeTeam'], box['awayTeam']
    hid, vid = str(home['id']), str(away['id'])
    side_of_team = {hid: 'h', vid: 'v'}
    people = {}   # id -> info dict in the PWHL feed's shape
    team_of = {}
    for r in pbp.get('rosterSpots', []):
        pid = str(r['playerId'])
        people[pid] = {'id': r['playerId'], 'firstName': nm(r.get('firstName')), 'lastName': nm(r.get('lastName')),
                       'jerseyNumber': r.get('sweaterNumber', ''), 'position': POS.get(r.get('positionCode'), r.get('positionCode', '')), 'birthDate': ''}
        team_of[pid] = str(r['teamId'])
    P = lambda pid: people.get(str(pid)) or {'id': int(pid), 'firstName': '', 'lastName': '', 'jerseyNumber': '', 'position': '', 'birthDate': ''}
    goalies = {pid for pid, p in people.items() if p['position'] == 'G'}

    # shifts: [period, on, off] in seconds into the period
    trips = {}
    sh_out = {'home': [], 'visitor': []}
    for x in (shifts or {}).get('data', []):
        if x.get('typeCode') != 517:
            continue
        a, c, per = secs(x.get('startTime')), secs(x.get('endTime')), x.get('period')
        if a is None or c is None or not per or per > 4 or c <= a:
            continue
        pid = str(x['playerId'])
        trips.setdefault(pid, []).append((per, a, c))
        team_of.setdefault(pid, str(x.get('teamId')))
        if pid not in people:
            people[pid] = {'id': x['playerId'], 'firstName': x.get('firstName', ''), 'lastName': x.get('lastName', ''),
                           'jerseyNumber': '', 'position': '', 'birthDate': ''}
    for pid, tr in trips.items():
        L = lambda p: 1200 if p <= 3 else 300
        key = 'home' if team_of.get(pid) == hid else 'visitor'
        p = people[pid]
        sh_out[key].append({'player_id': int(pid), 'first_name': p['firstName'], 'last_name': p['lastName'],
                            'jersey_number': str(p['jerseyNumber']),
                            'shifts': [{'period': str(q), 'start_time': mmss(L(q) - a), 'end_time': mmss(L(q) - c)} for q, a, c in sorted(tr)]})

    def on_ice(team, per, e):
        return [{'id': int(pid)} for pid, tr in trips.items()
                if team_of.get(pid) == team and pid not in goalies and any(q == per and a < e <= c for q, a, c in tr)]

    # landing: strength and empty-net / penalty-shot flags per goal, three stars
    gflags = {}
    for blk in ((land or {}).get('summary') or {}).get('scoring', []) or []:
        for g in blk.get('goals', []):
            gflags[g.get('eventId')] = (g.get('strength') or '', g.get('goalModifier') or '')

    plays = [p for p in pbp.get('plays', []) if (p.get('periodDescriptor') or {}).get('number', 0) <= 4]
    so_plays = [p for p in pbp.get('plays', []) if (p.get('periodDescriptor') or {}).get('periodType') == 'SO']
    out_pbp, periods = [], {}
    fo_count = {}
    goals_seq = []
    for p in plays:
        k, d = p.get('typeDescKey'), p.get('details') or {}
        per = p['periodDescriptor']['number']
        pinfo = {'id': str(per), 'shortName': str(per) if per <= 3 else 'OT', 'longName': ORD.get(per, 'OT')}
        tm = p.get('timeInPeriod', '00:00')
        e = secs(tm)
        x, y = loc(d, p.get('homeTeamDefendingSide'))
        base = {'period': pinfo, 'time': tm, 'xLocation': x, 'yLocation': y}
        if k == 'faceoff':
            w, l = str(d.get('winningPlayerId') or ''), str(d.get('losingPlayerId') or '')
            hw = team_of.get(w) == hid if w else str(d.get('eventOwnerTeamId')) == hid
            hp, vp = (w, l) if hw else (l, w)
            out_pbp.append({'event': 'faceoff', 'details': {**base, 'homePlayer': P(hp) if hp else None, 'visitingPlayer': P(vp) if vp else None, 'homeWin': '1' if hw else '0'}})
            for pid, won in ((w, 1), (l, 0)):
                if pid:
                    c_ = fo_count.setdefault(pid, [0, 0]); c_[0] += won; c_[1] += 1
        elif k in ('shot-on-goal', 'goal'):
            sid = str(d.get('shootingPlayerId') or d.get('scoringPlayerId') or '')
            if not sid:
                continue
            gk = d.get('goalieInNetId')
            out_pbp.append({'event': 'shot', 'details': {**base, 'shooter': P(sid), 'goalie': P(gk) if gk else None,
                            'shooterTeamId': str(d.get('eventOwnerTeamId') or team_of.get(sid, '')), 'isGoal': k == 'goal',
                            'shotQuality': '', 'shotType': SHOT.get(d.get('shotType'), 'Default')}})
            if k == 'goal':
                tid = str(d.get('eventOwnerTeamId') or team_of.get(sid, ''))
                ast = [str(d[a]) for a in ('assist1PlayerId', 'assist2PlayerId') if d.get(a)]
                out_pbp.append({'event': 'goal', 'details': {**base, 'team': {'id': int(tid)}, 'scoredBy': P(sid), 'assists': [P(a) for a in ast]}})
                st, mod = gflags.get(p.get('eventId'), ('', ''))
                sc = str(p.get('situationCode') or '')
                opp_goalie = (sc[0] if tid == hid else sc[3]) if len(sc) == 4 else '1'
                goals_seq.append({'p': per, 'e': e, 'tid': tid, 'sid': sid, 'ast': ast, 'd': d, 'time': tm,
                                  'pp': st == 'pp', 'sh': st == 'sh', 'en': mod == 'empty-net' or opp_goalie == '0',
                                  'ps': mod == 'penalty-shot'})
        elif k == 'blocked-shot':
            sid, bid = str(d.get('shootingPlayerId') or ''), str(d.get('blockingPlayerId') or '')
            out_pbp.append({'event': 'blocked_shot', 'details': {**base, 'shooter': P(sid) if sid else None, 'blocker': P(bid) if bid else None,
                            'shooterTeamId': team_of.get(sid, ''), 'shotQuality': '', 'shotType': SHOT.get(d.get('shotType'), 'Default')}})
        elif k == 'hit':
            a, b = str(d.get('hittingPlayerId') or ''), str(d.get('hitteePlayerId') or '')
            out_pbp.append({'event': 'hit', 'details': {**base, 'teamId': team_of.get(a) or str(d.get('eventOwnerTeamId') or ''),
                            'player': P(a) if a else None, 'onPlayer': P(b) if b else None}})
        elif k == 'penalty':
            who = str(d.get('committedByPlayerId') or '')
            srv = str(d.get('servedByPlayerId') or who or '')
            tid = team_of.get(who) or str(d.get('eventOwnerTeamId') or '')
            out_pbp.append({'event': 'penalty', 'details': {**base, 'againstTeam': {'id': int(tid) if tid.isdigit() else tid},
                            'minutes': d.get('duration') or 0, 'description': humanize(d.get('descKey')),
                            'takenBy': P(who) if who else None, 'servedBy': P(srv) if srv else None,
                            'isBench': d.get('typeCode') == 'BEN' or not who, 'kind': d.get('typeCode', ''), '_e': e, '_p': per}})

    # which penalties put a team short-handed: minors, doubles and majors, less matching ones at the same moment
    pens = [x['details'] for x in out_pbp if x['event'] == 'penalty']
    for q in pens:
        q['isPowerPlay'] = q['minutes'] in (2, 4, 5) and q['kind'] in ('MIN', 'MAJ', 'BEN', 'MAT')
    by_time = {}
    for q in pens:
        if q['isPowerPlay']:
            by_time.setdefault((q['_p'], q['_e'], q['minutes']), []).append(q)
    for grp in by_time.values():
        hs = [q for q in grp if str(q['againstTeam']['id']) == hid]
        vs = [q for q in grp if str(q['againstTeam']['id']) == vid]
        for a, b in zip(hs, vs):
            a['isPowerPlay'] = b['isPowerPlay'] = False

    # game-winning goal: the winner's goal that put them one past the loser's final total (none in a shootout)
    hs_, vs_ = home.get('score', 0), away.get('score', 0)
    so = (box.get('gameOutcome') or {}).get('lastPeriodType') == 'SO'
    gw = None
    if not so and hs_ != vs_:
        win, need = (hid, vs_ + 1) if hs_ > vs_ else (vid, hs_ + 1)
        n = 0
        for g in goals_seq:
            if g['tid'] == win:
                n += 1
                if n == need:
                    gw = g
                    break

    # period table
    lines = {(b['periodDescriptor']['number']): b for b in ((rr or {}).get('linescore') or {}).get('byPeriod', [])}
    shots = {(b['periodDescriptor']['number']): b for b in (rr or {}).get('shotsByPeriod', []) or []}
    nper = max([g['p'] for g in goals_seq] + [x for x in lines if x <= 4] + [3])
    per_out = []
    for per in range(1, nper + 1):
        pinfo = {'id': str(per), 'shortName': str(per) if per <= 3 else 'OT', 'longName': ORD.get(per, 'OT')}
        ls, ss = lines.get(per, {}), shots.get(per, {})
        gl = []
        for g in [g for g in goals_seq if g['p'] == per]:
            d = g['d']
            tid = g['tid']
            opp = vid if tid == hid else hid
            gl.append({'team': {'id': int(tid)}, 'period': pinfo, 'time': g['time'], 'scorerGoalNumber': str(d.get('scoringPlayerTotal', '')),
                       'scoredBy': P(g['sid']), 'assists': [P(a) for a in g['ast']],
                       'assistNumbers': [str(d.get('assist1PlayerTotal', '')), str(d.get('assist2PlayerTotal', ''))][:len(g['ast'])],
                       'properties': {'isPowerPlay': '1' if g['pp'] else '0', 'isShortHanded': '1' if g['sh'] else '0',
                                      'isEmptyNet': '1' if g['en'] else '0', 'isPenaltyShot': '1' if g['ps'] else '0',
                                      'isGameWinningGoal': '1' if g is gw else '0'},
                       'plus_players': on_ice(tid, per, g['e']), 'minus_players': on_ice(opp, per, g['e'])})
        pl = [{k: v for k, v in q.items() if not k.startswith('_') and k != 'kind'} for q in pens if q['_p'] == per]
        per_out.append({'info': pinfo, 'stats': {'homeGoals': ls.get('home', 0), 'visitingGoals': ls.get('away', 0),
                                                 'homeShots': ss.get('home', 0), 'visitingShots': ss.get('away', 0)},
                        'goals': gl, 'penalties': pl})
    for x in out_pbp:
        if x['event'] == 'penalty':
            for k in ('_e', '_p', 'kind'):
                x['details'].pop(k, None)

    # team stats
    tgs = {r['category']: r for r in (rr or {}).get('teamGameStats', []) or []}
    def pair(cat, side):
        v = str((tgs.get(cat) or {}).get(side + 'Value', '0/0'))
        a, _, b = v.partition('/')
        return int(a or 0), int(b or 0)

    def team(side, T, key):
        pbg = box['playerByGameStats'][key]
        sk = []
        for r in pbg.get('forwards', []) + pbg.get('defense', []):
            pid = str(r['playerId'])
            fw, fa = fo_count.get(pid, [0, 0])
            sk.append({'info': P(pid), 'starting': 0, 'stats': {'goals': r.get('goals', 0), 'assists': r.get('assists', 0), 'points': r.get('points', 0),
                       'plusMinus': r.get('plusMinus', 0), 'shots': r.get('sog', 0), 'hits': r.get('hits', 0), 'blockedShots': r.get('blockedShots', 0),
                       'faceoffWins': fw, 'faceoffAttempts': fa, 'penaltyMinutes': r.get('pim', 0), 'toi': r.get('toi', '0:00')}})
        gk = []
        for r in pbg.get('goalies', []):
            gk.append({'info': P(r['playerId']), 'starting': 1 if r.get('starter') else 0, 'decision': r.get('decision', ''),
                       'stats': {'timeOnIce': r.get('toi'), 'shotsAgainst': r.get('shotsAgainst', 0), 'goalsAgainst': r.get('goalsAgainst', 0), 'saves': r.get('saves', 0)}})
        ppg, ppo = pair('powerPlay', side)
        fow, foa = pair('faceoffWins', side)
        sv = 'home' if side == 'home' else 'away'
        coach = nm(((rr or {}).get('gameInfo') or {}).get(sv + 'Team', {}).get('headCoach'))
        return {'info': {'id': T['id'], 'name': nm(T.get('placeName')) + ' ' + nm(T.get('commonName')), 'nickname': nm(T.get('commonName')), 'abbreviation': T.get('abbrev')},
                'stats': {'shots': T.get('sog', 0), 'goals': T.get('score', 0), 'hits': (tgs.get('hits') or {}).get(side + 'Value', 0),
                          'powerPlayGoals': ppg, 'powerPlayOpportunities': ppo, 'penaltyMinuteCount': (tgs.get('pim') or {}).get(side + 'Value', 0),
                          'faceoffWins': fow, 'faceoffAttempts': foa},
                'skaters': sk, 'goalies': gk,
                'coaches': [{'firstName': coach.split(' ')[0], 'lastName': ' '.join(coach.split(' ')[1:]), 'role': 'Head Coach'}] if coach else []}

    gi = (rr or {}).get('gameInfo') or {}
    off = lambda r: {'firstName': nm(r.get('fullName')).split(' ')[0], 'lastName': ' '.join(nm(r.get('fullName')).split(' ')[1:]), 'jerseyNumber': r.get('sweaterNumber', '')}
    stars = [{'player': {'info': {'id': s['playerId']}}} for s in sorted(((land or {}).get('summary') or {}).get('threeStars') or [], key=lambda s: s.get('star', 9))]
    so_det = None
    if so and so_plays:
        att = {'h': [], 'v': []}
        for p in so_plays:
            d = p.get('details') or {}
            if p.get('typeDescKey') not in ('shot-on-goal', 'goal', 'missed-shot', 'failed-shot-attempt'):
                continue
            sid = str(d.get('shootingPlayerId') or d.get('scoringPlayerId') or '')
            if not sid:
                continue
            sd = 'h' if (team_of.get(sid) or str(d.get('eventOwnerTeamId'))) == hid else 'v'
            gk = d.get('goalieInNetId')
            att[sd].append({'shooter': P(sid), 'goalie': P(gk) if gk else None, 'isGoal': p.get('typeDescKey') == 'goal', 'isGameWinningGoal': False})
        win = 'h' if hs_ > vs_ else 'v'
        wg = [x for x in att[win] if x['isGoal']]
        if wg:
            wg[-1]['isGameWinningGoal'] = True
        so_det = {'homeTeamShots': att['h'], 'visitingTeamShots': att['v'], 'winningTeam': {'id': int(hid if win == 'h' else vid)}}
    st = box.get('gameState')
    status = 'Final' + (' SO' if so else ' OT' if (box.get('gameOutcome') or {}).get('lastPeriodType') == 'OT' else '') if st in DONE else 'In Progress'
    summ = {'details': {'attendance': 0, 'venue': nm(box.get('venue')), 'startTime': '', 'endTime': '', 'duration': '', 'status': status},
            'referees': [off(r) for r in gi.get('referees', [])], 'linesmen': [off(r) for r in gi.get('linesmen', [])],
            'mostValuablePlayers': stars, 'hasShootout': bool(so_det), 'shootoutDetails': so_det,
            'homeTeam': team('home', home, 'homeTeam'), 'visitingTeam': team('away', away, 'awayTeam'), 'periods': per_out}
    return {'sum': summ, 'pbp': out_pbp, 'sh': sh_out, 'state': st,
            'clock': box.get('clock') or {}, 'pd': box.get('periodDescriptor') or {}}


def fetch_game(gid):
    box = get(f'{W}/gamecenter/{gid}/boxscore')
    pbp = get(f'{W}/gamecenter/{gid}/play-by-play')
    land = get(f'{W}/gamecenter/{gid}/landing')
    rr = get(f'{W}/gamecenter/{gid}/right-rail')
    try:
        shifts = get(f'https://api.nhle.com/stats/rest/en/shiftcharts?cayenneExp=gameId={gid}')
    except RuntimeError:
        shifts = None
    return convert(gid, box, pbp, land, rr, shifts)


# ---------------------------------------------------------------- season
def main():
    out = sys.argv[1] if len(sys.argv) > 1 else 'nhl/raw.json'
    season = sys.argv[2] if len(sys.argv) > 2 else '20262027'
    cache = os.path.join(os.path.dirname(os.path.abspath(out)), 'cache')
    os.makedirs(cache, exist_ok=True)
    t0 = time.time()
    stand = get(f'{W}/standings/now')['standings']
    abbrevs = sorted(nm(r['teamAbbrev']) for r in stand)
    with cf.ThreadPoolExecutor(8) as ex:
        scheds = dict(zip(abbrevs, ex.map(lambda a: get(f'{W}/club-schedule-season/{a}/{season}'), abbrevs)))
        rosters_raw = dict(zip(abbrevs, ex.map(lambda a: get(f'{W}/roster/{a}/{season}'), abbrevs)))
    games, tid_of = {}, {}
    for a, s in scheds.items():
        for g in s.get('games', []):
            if g.get('gameType') != 2:
                continue
            games[g['id']] = g
            for k in ('homeTeam', 'awayTeam'):
                tid_of[g[k]['abbrev']] = str(g[k]['id'])
    print(f'{len(games)} games, {len(tid_of)} teams ({time.time() - t0:.0f}s)')

    teams, rosters = [], {}
    for r in stand:
        a = nm(r['teamAbbrev'])
        tid = tid_of.get(a)
        if not tid:
            continue
        teams.append({'id': tid, 'team_code': a, 'name': nm(r['teamName']), 'nickname': nm(r['teamCommonName']),
                      'division': r.get('divisionName', ''), 'conference': r.get('conferenceName', '')})
        secs_ = []
        for title, key in (('Forwards', 'forwards'), ('Defenders', 'defensemen'), ('Goalies', 'goalies')):
            rows = []
            for p in rosters_raw.get(a, {}).get(key, []):
                hi = p.get('heightInInches')
                home = ', '.join(x for x in (nm(p.get('birthCity')), nm(p.get('birthStateProvince')) or p.get('birthCountry', '')) if x)
                rows.append({'row': {'player_id': str(p['id']), 'name': f"{nm(p.get('firstName'))} {nm(p.get('lastName'))}".strip(),
                                     'tp_jersey_number': str(p.get('sweaterNumber', '')), 'position': POS.get(p.get('positionCode'), ''),
                                     'shoots': p.get('shootsCatches', ''), 'h': f"{hi // 12}'{hi % 12}\"" if hi else '',
                                     'birthdate': p.get('birthDate', ''), 'hometown': home}})
            secs_.append({'title': title, 'data': rows})
        rosters[tid] = {'teamName': nm(r['teamName']), 'seasonName': f'{season[:4]}-{season[6:]} Regular Season',
                        'divisionName': r.get('conferenceName', '') + ' Conference', 'roster': [{'sections': secs_}]}

    # games: cached when finished, fetched otherwise
    todo, conv, recheck = [], {}, []
    for gid, g in games.items():
        if g.get('gameState') not in STARTED:
            continue
        p = os.path.join(cache, f'{gid}.json')
        if g.get('gameState') in DONE and os.path.exists(p):
            c = json.load(open(p))
            if c.get('noshift') and time.time() - c['noshift'] > 6 * 3600:
                recheck.append(gid)
            conv[gid] = c
        else:
            todo.append(gid)
    print(f'{len(conv)} games from cache, fetching {len(todo)}')
    fails = []
    with cf.ThreadPoolExecutor(8) as ex:
        futs = {ex.submit(fetch_game, gid): gid for gid in todo}
        for f in cf.as_completed(futs):
            gid = futs[f]
            try:
                c = f.result()
            except Exception as e:
                fails.append(gid)
                print('failed', gid, e, file=sys.stderr)
                continue
            conv[gid] = c
            if c['state'] in DONE:
                if not (c['sh']['home'] and c['sh']['visitor']):
                    c['noshift'] = time.time()
                json.dump(c, open(os.path.join(cache, f'{gid}.json'), 'w'), separators=(',', ':'))
        # the NHL's shift charts are sometimes empty for days: look again a few times a day
        for gid, sc in zip(recheck, ex.map(lambda g: tryget(f'https://api.nhle.com/stats/rest/en/shiftcharts?cayenneExp=gameId={g}'), recheck)):
            if any(x.get('typeCode') == 517 for x in (sc or {}).get('data', [])):
                try:
                    c = fetch_game(gid)
                except Exception as e:
                    print('failed', gid, e, file=sys.stderr)
                    continue
                conv[gid] = c
            else:
                conv[gid]['noshift'] = time.time()
            json.dump(conv[gid], open(os.path.join(cache, f'{gid}.json'), 'w'), separators=(',', ':'))
    nos = sum(1 for c in conv.values() if not (c['sh']['home'] and c['sh']['visitor']))
    print(f'games ready: {len(conv)}, failed {len(fails)}, rechecked shifts {len(recheck)}, still without shifts {nos} ({time.time() - t0:.0f}s)')

    # schedule rows in the PWHL feed's shape
    sched = []
    for gid, g in sorted(games.items(), key=lambda x: (x[1].get('startTimeUTC', ''), x[0])):
        st = g.get('gameState')
        c = conv.get(gid)
        lp = (g.get('gameOutcome') or {}).get('lastPeriodType', '')
        d = eastern(g['startTimeUTC'], g.get('easternUTCOffset', '-05:00'))
        if st in DONE:
            status = 'Final' + (' ' + lp if lp in ('OT', 'SO') else '')
        elif st in STARTED and c:
            ck, pd = c.get('clock') or {}, c.get('pd') or {}
            n = pd.get('number', 1)
            pn = 'SO' if pd.get('periodType') == 'SO' else ORD.get(n, 'OT')
            status = f"00:00 {pn}" if ck.get('inIntermission') else f"{ck.get('timeRemaining', '20:00')} {pn}"
        elif g.get('gameScheduleState') in ('PPD', 'SUSP', 'CNCL'):
            status = {'PPD': 'Postponed', 'SUSP': 'Suspended', 'CNCL': 'Cancelled'}[g['gameScheduleState']]
        else:
            t = dt.datetime.fromisoformat(d)
            status = t.strftime('%I:%M %p').lstrip('0').lower() + ' ET'
        hs = (c['sum']['homeTeam']['stats']['goals'] if c else None)
        vs = (c['sum']['visitingTeam']['stats']['goals'] if c else None)
        sched.append({'id': str(gid), 'game_id': str(gid), 'GameDateISO8601': d, 'date_played': d[:10],
                      'home_team': str(g['homeTeam']['id']), 'visiting_team': str(g['awayTeam']['id']),
                      'home_goal_count': str(hs if hs is not None else g['homeTeam'].get('score', 0)),
                      'visiting_goal_count': str(vs if vs is not None else g['awayTeam'].get('score', 0)),
                      'game_status': status, 'final': '1' if st in DONE else '0', 'started': '1' if st in STARTED else '0',
                      'overtime': '1' if st in DONE and lp == 'OT' else '0', 'shootout': '1' if st in DONE and lp == 'SO' else '0',
                      'venue_name': nm(g.get('venue')), 'attendance': '0', 'game_number': str(gid % 10000)})

    # standings
    nsched = {}
    for g in games.values():
        for k in ('homeTeam', 'awayTeam'):
            nsched[g[k]['abbrev']] = nsched.get(g[k]['abbrev'], 0) + 1
    srows = []
    for r in stand:
        gp = r.get('gamesPlayed', 0)
        srows.append({'row': {'team_code': nm(r['teamAbbrev']), 'games_played': gp, 'points': r.get('points', 0),
                              'regulation_wins': r.get('regulationWins', 0), 'non_reg_wins': r.get('wins', 0) - r.get('regulationWins', 0),
                              'non_reg_losses': r.get('otLosses', 0), 'losses': r.get('losses', 0),
                              'goals_for': r.get('goalFor', 0), 'goals_against': r.get('goalAgainst', 0),
                              'percentage': f"{r.get('pointPctg', 0):.3f}", 'streak_wl': f"{r.get('streakCount', '')}{r.get('streakCode', '')}",
                              'games_remaining': nsched.get(nm(r['teamAbbrev']), 84) - gp}})

    # season totals from the box scores (finished and live games)
    # rookies, by the NHL's rule: under 25 NHL games in every earlier season, not 6+ in both of the last two,
    # and under 26 on September 15. Worked out once per player from the player's career page and kept.
    rp = os.path.join(cache, 'rookies.json')
    rook = json.load(open(rp)) if os.path.exists(rp) else {}
    seen = {str(pl['info']['id']) for c in conv.values() for side in ('homeTeam', 'visitingTeam')
            for pl in c['sum'][side]['skaters'] + c['sum'][side]['goalies']}
    y0 = int(season[:4])

    def rookie(pid):
        d = tryget(f'{W}/player/{pid}/landing')
        if not d:
            return None
        prev = {}
        for t in d.get('seasonTotals', []):
            if t.get('leagueAbbrev') == 'NHL' and t.get('gameTypeId') == 2 and int(t.get('season', 0)) < int(season):
                prev[int(t['season'])] = prev.get(int(t['season']), 0) + (t.get('gamesPlayed') or 0)
        last2 = [prev.get(int(f'{y0 - k - 1}{y0 - k}'), 0) for k in (0, 1)]
        bd = d.get('birthDate') or '1900-01-01'
        old = bd < f'{y0 - 26}-09-16'
        return not (old or any(v >= 25 for v in prev.values()) or all(v >= 6 for v in last2))
    todo_r = sorted(seen - set(rook))
    with cf.ThreadPoolExecutor(8) as ex:
        for pid, r in zip(todo_r, ex.map(rookie, todo_r)):
            if r is not None:
                rook[pid] = r
    json.dump(rook, open(rp, 'w'))
    rookies = {pid for pid, r in rook.items() if r}
    print(f'rookies: {len(rookies)} ({len(todo_r)} players looked up)')
    code_of = {v: k for k, v in tid_of.items()}
    sk, gk, last_team = {}, {}, {}
    for gid in sorted(conv, key=lambda x: games[x]['startTimeUTC']):
        c = conv[gid]
        s = c['sum']
        lp = (games[gid].get('gameOutcome') or {}).get('lastPeriodType', '')
        gpp = {}
        for per in s['periods']:
            for g in per['goals']:
                pp, shg = g['properties']['isPowerPlay'] == '1', g['properties']['isShortHanded'] == '1'
                for pid, kind in [(str(g['scoredBy']['id']), 'g')] + [(str(a['id']), 'a') for a in g['assists']]:
                    t = gpp.setdefault(pid, {'ppg': 0, 'ppa': 0, 'shg': 0, 'sha': 0})
                    if pp:
                        t['pp' + kind] += 1
                    if shg:
                        t['sh' + kind] += 1
        for side in ('homeTeam', 'visitingTeam'):
            T = s[side]
            tid = str(T['info']['id'])
            opp = s['visitingTeam' if side == 'homeTeam' else 'homeTeam']
            for r in T['skaters']:
                pid = str(r['info']['id']); x = r['stats']
                a = sk.setdefault(pid, {'name': f"{r['info']['firstName']} {r['info']['lastName']}".strip(), 'pos': r['info']['position'],
                                        'gp': 0, 'g': 0, 'a': 0, 'pm': 0, 'pim': 0, 'ppg': 0, 'ppa': 0, 'shg': 0, 'sha': 0, 'sog': 0,
                                        'fow': 0, 'foa': 0, 'hit': 0, 'blk': 0, 'toi': 0})
                a['gp'] += 1; a['g'] += x['goals']; a['a'] += x['assists']; a['pm'] += x['plusMinus']; a['pim'] += x['penaltyMinutes']
                a['sog'] += x['shots']; a['fow'] += x['faceoffWins']; a['foa'] += x['faceoffAttempts']; a['hit'] += x['hits']
                a['blk'] += x['blockedShots']; a['toi'] += secs(x['toi']) or 0
                for k_, v_ in gpp.get(pid, {}).items():
                    a[k_] += v_
                last_team[pid] = tid
            n_g = len([r for r in T['goalies'] if (secs(r['stats']['timeOnIce']) or 0) > 0])
            for r in T['goalies']:
                pid = str(r['info']['id']); x = r['stats']
                t_ = secs(x['timeOnIce']) or 0
                last_team[pid] = tid
                if t_ <= 0:
                    continue
                a = gk.setdefault(pid, {'name': f"{r['info']['firstName']} {r['info']['lastName']}".strip(),
                                        'gp': 0, 'min': 0, 'ga': 0, 'so': 0, 'w': 0, 'l': 0, 'otl': 0, 'sol': 0, 'sv': 0, 'sa': 0})
                a['gp'] += 1; a['min'] += t_; a['ga'] += x['goalsAgainst']; a['sv'] += x['saves']; a['sa'] += x['shotsAgainst']
                dec = r.get('decision')
                if dec == 'W':
                    a['w'] += 1
                elif dec == 'L':
                    a['l'] += 1
                elif dec == 'O':
                    a['sol' if lp == 'SO' else 'otl'] += 1
                if c['state'] in DONE and x['goalsAgainst'] == 0 and n_g == 1:
                    a['so'] += 1
    mm = lambda t: f'{t // 60}:{t % 60:02d}'
    skaters = [{'row': {'player_id': pid, 'name': a['name'], 'position': a['pos'], 'team_code': code_of.get(last_team.get(pid), ''),
                        'rookie': '1' if pid in rookies else '0', 'games_played': a['gp'], 'goals': a['g'], 'assists': a['a'],
                        'points': a['g'] + a['a'], 'plus_minus': a['pm'], 'penalty_minutes': a['pim'], 'power_play_goals': a['ppg'],
                        'power_play_assists': a['ppa'], 'short_handed_goals': a['shg'], 'short_handed_assists': a['sha'], 'shots': a['sog'],
                        'faceoff_wins': a['fow'], 'faceoff_attempts': a['foa'], 'hits': a['hit'], 'shots_blocked_by_player': a['blk'],
                        'ice_time_minutes_seconds': mm(a['toi'])}} for pid, a in sk.items()]
    goalies = [{'row': {'player_id': pid, 'name': a['name'], 'team_code': code_of.get(last_team.get(pid), ''), 'rookie': '1' if pid in rookies else '0',
                        'games_played': a['gp'], 'minutes_played': mm(a['min']), 'goals_against': a['ga'], 'shutouts': a['so'],
                        'wins': a['w'], 'losses': a['l'], 'ot_losses': a['otl'], 'shootout_losses': a['sol'], 'saves': a['sv'], 'shots': a['sa']}}
               for pid, a in gk.items()]
    skaters.sort(key=lambda r: -r['row']['points'])

    raw = {'league': 'nhl', 'teams': teams, 'sched': sched, 'standings': [{'sections': [{'data': srows}]}],
           'skaters': [{'sections': [{'data': skaters}]}], 'goalies': [{'sections': [{'data': goalies}]}],
           'rosters': rosters, 'games': {str(gid): {'sum': c['sum'], 'pbp': c['pbp'], 'sh': c['sh']} for gid, c in conv.items()},
           'hist': {}, 'season_name': f'{season[:4]}-{season[6:]} Regular Season'}
    json.dump(raw, open(out, 'w'), separators=(',', ':'))
    print(f'{out}: {len(sched)} scheduled, {len(conv)} games finished or in progress, {len(rosters)} rosters, '
          f'{len(skaters)} skaters, {len(goalies)} goalies, {len(fails)} failed ({time.time() - t0:.0f}s)')
    if fails and len(fails) > 5:
        sys.exit(1)


if __name__ == '__main__':
    main()
