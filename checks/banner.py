"""Screenshot the home banner at a pretend time, to check its game-day / live / wrap-up / next-up / season-over states.
usage: python3 banner.py out.png <width> <light|dark> <ISO time with offset, or - for now> [site html]
  e.g. banner.py next.png 390 dark 2026-12-21T10:00:00-06:00
For a live state, build a copy of the page with a game's live/score fields changed and pass its path."""
import asyncio, sys, os
from playwright.async_api import async_playwright
from _common import URL, launch


async def main(out, w, scheme, iso, site=None):
    url = ('file://' + os.path.abspath(site)) if site else URL
    async with async_playwright() as p:
        b = await launch(p)
        ctx = await b.new_context(viewport={'width': int(w), 'height': 900}, color_scheme=scheme, timezone_id='America/Chicago')
        if iso != '-':
            await ctx.add_init_script("{const T=+new Date('%s');const R=Date;const off=T-R.now();class F extends R{constructor(...a){if(a.length)super(...a);else super(R.now()+off)}static now(){return R.now()+off}};window.Date=F}" % iso)
        pg = await ctx.new_page(); errs = []; pg.on('pageerror', lambda e: errs.append(str(e)))
        await pg.goto(url + '#home'); await pg.wait_for_timeout(2600)
        await (await pg.query_selector('.ihero')).screenshot(path=out)
        print(out, errs, await pg.evaluate("document.querySelector('.ihero h1').textContent+' | '+document.querySelector('.hsub').textContent"))
        await b.close()

asyncio.run(main(*sys.argv[1:]))
