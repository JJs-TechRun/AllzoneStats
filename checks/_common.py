"""Shared bits for the PWHL site check scripts (Playwright + Chrome/Chromium)."""
import os, re, json, shutil

SITE = os.path.abspath(os.environ.get('PWHL_SITE') or os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'build', 'site', 'index.html'))
URL = 'file://' + SITE
CHROME = os.environ.get('CHROME') or shutil.which('google-chrome') or shutil.which('chromium') or shutil.which('chromium-browser')


def data():
    """The season data, read straight out of the built page."""
    s = open(SITE, encoding='utf-8').read()
    m = re.search(r'<script id="pwhl-data" type="application/json">(.*?)</script>', s, re.S)
    return json.loads(m.group(1).replace('<\\/', '</'))


async def launch(p):
    if CHROME:
        return await p.chromium.launch(executable_path=CHROME, args=['--no-sandbox'])
    return await p.chromium.launch(args=['--no-sandbox'])


def routes(d, players=60):
    """Every kind of page the site has, picked from the current data."""
    fin = [g['id'] for g in d['sched'] if g['f']]
    live = [g['id'] for g in d['sched'] if g.get('live')]
    sk = [s['id'] for s in d['sk']]
    gk = [s['id'] for s in d['gk']]
    hs = ['home', 'scores', 'standings', 'stats', 'teams', 'issues', 'compare', 'guess']
    if len(sk) > 1: hs.append(f'compare-{sk[0]}-{sk[1]}')
    if len(gk) > 1: hs.append(f'compare-{gk[0]}-{gk[1]}')
    hs += ['team-' + t['c'] for t in d['teams'].values()]
    hs += ['game-' + g for g in fin[-22:]] + ['game-' + g for g in live]
    if fin: hs += [f'game-{fin[-1]}-shifts', f'game-{fin[-1]}-shots']
    hs += ['player-' + i for i in sk[:players]] + ['player-' + i for i in gk]
    return hs
