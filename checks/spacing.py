"""Spacing audit at 1280 and 390 px: gaps between page sections, card padding, cramped or loose
blocks inside cards, and text pushed against a card's edge. Prints the most common problems.
usage: [PWHL_SITE=path/to/index.html] python3 spacing.py
Expect 22 px between sections. Known fine: page titles followed by a sticky jump bar (10-12 px), "About these numbers" tucked
12 px under its card, accordion rows (details.gi, 0 px), three-star rows (0 px), the Officials card
(its bold title is inline, so top padding reads 37), leader cards in one row stretched to equal height."""
import asyncio, json
from collections import Counter
from playwright.async_api import async_playwright
from _common import URL, data, launch, routes

JS = r"""
() => {
  const vis = e => { const r = e.getBoundingClientRect(), cs = getComputedStyle(e); return r.height > 0 && r.width > 0 && cs.visibility !== 'hidden' && cs.display !== 'none' };
  const desc = e => { let s = e.tagName.toLowerCase(); if (e.className && typeof e.className === 'string') s += '.' + e.className.trim().split(/\s+/).slice(0, 2).join('.'); const t = (e.textContent || '').trim().replace(/\s+/g, ' ').slice(0, 40); return s + (t ? ' "' + t + '"' : '') };
  const out = { top: 0, main: [], pad: [], cramp: [], loose: [], edge: [] };
  const app = document.getElementById('app'), kids = [...app.children].filter(vis);
  out.top = Math.round(kids[0].getBoundingClientRect().top - document.querySelector('header').getBoundingClientRect().bottom);
  for (let i = 1; i < kids.length; i++) { const a = kids[i - 1].getBoundingClientRect(), b = kids[i].getBoundingClientRect(); out.main.push([Math.round(b.top - a.bottom), desc(kids[i - 1]).slice(0, 50), desc(kids[i]).slice(0, 50)]) }
  const blocky = e => { const d = getComputedStyle(e).display; return !d.startsWith('inline') && d !== 'contents' && !['SCRIPT', 'STYLE'].includes(e.tagName) };
  for (const c of app.querySelectorAll('.card')) {
    if (!vis(c)) continue;
    const cr = c.getBoundingClientRect();
    const ch = [...c.children].filter(e => vis(e) && blocky(e) && getComputedStyle(e).position !== 'absolute');
    if (!ch.length) continue;
    const t = ch[0].getBoundingClientRect().top - cr.top, bt = cr.bottom - Math.max(...ch.map(e => e.getBoundingClientRect().bottom));
    if (t < 8 || t > 30 || bt < 8 || bt > 34) out.pad.push([Math.round(t), Math.round(bt), desc(c)]);
    for (let i = 1; i < ch.length; i++) {
      const a = ch[i - 1].getBoundingClientRect(), b = ch[i].getBoundingClientRect();
      if (b.top < a.bottom - 1 && b.left < a.right) continue;
      const g = b.top - a.bottom;
      if (g < 4) out.cramp.push([Math.round(g), desc(ch[i - 1]), desc(ch[i])]);
      else if (g > 36) out.loose.push([Math.round(g), desc(ch[i - 1]), desc(ch[i])]);
    }
    for (const e of c.querySelectorAll('h2,h3,p,li,.band,.kp,.btn,label,.smkey,.note,summary')) {
      if (!vis(e) || e.closest('.scroll,.mapwrap,.strip,svg,.htick,.seg.views')) continue;
      const r = e.getBoundingClientRect();
      if (r.right > cr.right - 6 || r.left < cr.left + 6) out.edge.push([Math.round(r.left - cr.left), Math.round(cr.right - r.right), desc(e)]);
    }
  }
  return out;
}
"""


async def main():
    d = data(); hs = [h for h in routes(d, players=3)]
    res = {}
    async with async_playwright() as p:
        b = await launch(p)
        for w, mob in ((1280, False), (390, True)):
            ctx = await b.new_context(viewport={'width': w, 'height': 900}, has_touch=mob, is_mobile=mob)
            pg = await ctx.new_page()
            await pg.goto(URL); await pg.wait_for_timeout(900)
            for h in hs:
                await pg.evaluate(f"location.hash={json.dumps(h)}"); await pg.wait_for_timeout(120)
                res[f'{w}:{h}'] = await pg.evaluate(JS)
        await b.close()
    tops = Counter(v['top'] for v in res.values()); print('space under header', dict(tops))
    gaps = Counter(g for v in res.values() for g, _, _ in v['main']); print('gaps between sections', gaps.most_common(8))
    for k, v in res.items():
        for g, a, b in v['main']:
            if g not in (22,) and not (g in (10, 12) and 'jump' in (a + b)): print('  gap', g, k, '|', a, '|', b)
    for cat in ('pad', 'cramp', 'loose', 'edge'):
        c = Counter(); ex = {}
        for k, v in res.items():
            for it in v[cat]:
                key = it[-1][:44]; c[key] += 1; ex.setdefault(key, (k, it))
        print(f'== {cat}: {sum(c.values())}')
        for key, n in c.most_common(12): print(' ', n, ex[key][0], ex[key][1])

asyncio.run(main())
