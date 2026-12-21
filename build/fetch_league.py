#!/usr/bin/env python3
"""Pull the PWHL season feeds from HockeyTech into raw.json (same layout the site build expects).

Usage: fetch_league.py [OUT=raw.json] [SEASON=11]
Needs network access to lscluster.hockeytech.com.
"""
import json, sys, time, urllib.request, urllib.parse

BASE = 'https://lscluster.hockeytech.com/feed/index.php?'
K_SV = '694cfeed58c932ee'   # statviewfeed key (public, used by thepwhl.com)
K_MK = '446521baf8c38984'   # modulekit key (public)


def get(params, tries=4):
    url = BASE + urllib.parse.urlencode(params)
    for i in range(tries):
        try:
            with urllib.request.urlopen(url, timeout=40) as r:
                t = r.read().decode('utf-8')
            t = t.strip()
            if t.startswith('(') and t.endswith(')'):
                t = t[1:-1]
            return json.loads(t)
        except Exception as e:
            if i == tries - 1:
                raise RuntimeError(f'{url}: {e}')
            time.sleep(2 * (i + 1))


def sv(view, **kw):
    p = {'feed': 'statviewfeed', 'view': view, 'key': K_SV, 'client_code': 'pwhl', 'lang': 'en', 'site_id': 0, 'league_id': 1}
    p.update(kw)
    return get(p)


def mk(view, **kw):
    p = {'feed': 'modulekit', 'view': view, 'key': K_MK, 'client_code': 'pwhl', 'lang': 'en', 'fmt': 'json'}
    p.update(kw)
    return get(p)['SiteKit']


DROP = ('logo', 'teamLogo', 'playerImageURL', 'playerImage', 'image', 'headshot')


def strip(x):
    if isinstance(x, dict):
        return {k: strip(v) for k, v in x.items() if k not in DROP}
    if isinstance(x, list):
        return [strip(v) for v in x]
    return x


def final(g):
    st = (g.get('game_status') or g.get('status') or '').lower()
    return 'final' in st or str(g.get('final', '0')) == '1'


def main():
    out = sys.argv[1] if len(sys.argv) > 1 else 'raw.json'
    season = int(sys.argv[2]) if len(sys.argv) > 2 else 11
    boot = sv('bootstrap', season=season, pageName='schedule')
    teams = boot['teams']
    sched = mk('schedule', season_id=season)['Schedule']
    standings = sv('teams', groupTeamsBy='league', context='overall', season=season, special='false', sort='points')
    skaters = sv('players', season=season, team='all', position='skaters', rookies=0, statsType='standard',
                 rosterstatus='undefined', first=0, limit=1000, sort='points', division=-1, conference=-1)
    goalies = sv('players', season=season, team='all', position='goalies', rookies=0, statsType='standard',
                 rosterstatus='undefined', first=0, limit=1000, sort='gaa', qualified='all', division=-1, conference=-1)
    rosters = {}
    for t in teams:
        tid = str(t['id'])
        if tid == '-1':
            continue
        rosters[tid] = sv('roster', team_id=tid, season_id=season)
    games = {}
    for g in sched:
        if not (final(g) or str(g.get('started', '0')) == '1'):
            continue
        gid = str(g['game_id'])
        games[gid] = {
            'sum': sv('gameSummary', game_id=gid),
            'pbp': sv('gameCenterPlayByPlay', game_id=gid),
            'sh': mk('gameshifts', game_id=gid)['Gameshifts'],
        }
    # past seasons: results (for team ratings) and per-season player totals (for career tables)
    hist = {}
    for s in boot.get('seasons', []):
        sid = int(s['id'])
        name = s.get('name', '')
        if sid == season or 'season' not in name.lower() and 'playoff' not in name.lower() or 'pre' in name.lower():
            continue
        h = {'name': name, 'playoff': 'playoff' in name.lower()}
        h['sched'] = [g for g in mk('schedule', season_id=sid)['Schedule'] if final(g)]
        h['skaters'] = sv('players', season=sid, team='all', position='skaters', rookies=0, statsType='standard',
                          rosterstatus='undefined', first=0, limit=1000, sort='points', division=-1, conference=-1)
        h['goalies'] = sv('players', season=sid, team='all', position='goalies', rookies=0, statsType='standard',
                          rosterstatus='undefined', first=0, limit=1000, sort='gaa', qualified='all', division=-1, conference=-1)
        hist[str(sid)] = h
    raw = {'teams': teams, 'sched': sched, 'standings': standings, 'skaters': skaters,
           'goalies': goalies, 'rosters': rosters, 'games': games, 'hist': hist, 'season_name': next((s.get('name') for s in boot.get('seasons', []) if int(s['id']) == season), '')}
    json.dump(strip(raw), open(out, 'w'))
    print(f'{out}: {len(sched)} scheduled, {len(games)} games finished or in progress, {len(rosters)} rosters, {len(hist)} past seasons')


if __name__ == '__main__':
    main()
