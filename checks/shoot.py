"""Screenshot one page or one card.
usage: python3 shoot.py out.png <hash> <width> <light|dark> [top|full|<card heading text>] [css selectors to click first...]
  e.g. shoot.py chem.png team-MIN 390 dark "Line chemistry" "[data-chem='23']"
  hash 'fav:<json>' sets followed teams/players first, e.g. fav:{"t":["2"],"p":[]}"""
import asyncio, sys
from playwright.async_api import async_playwright
from _common import URL, launch


async def main(out, h, w, scheme, mode='top', *clicks):
    async with async_playwright() as p:
        b = await launch(p)
        mob = int(w) < 600
        ctx = await b.new_context(viewport={'width': int(w), 'height': 900}, color_scheme=scheme, has_touch=mob, is_mobile=mob, device_scale_factor=1)
        pg = await ctx.new_page(); errs = []
        pg.on('pageerror', lambda e: errs.append(str(e)))
        if h.startswith('fav:'):
            await pg.goto(URL); await pg.evaluate("localStorage.setItem('pwhl.fav',JSON.stringify(" + h[4:] + "))"); await pg.reload(); h = 'home'
        await pg.goto(URL + '#' + h); await pg.wait_for_timeout(900)
        for c in clicks:
            await pg.click(c); await pg.wait_for_timeout(400)
        if mode == 'full': await pg.screenshot(path=out, full_page=True)
        elif mode == 'top': await pg.screenshot(path=out)
        else:
            for e in await pg.query_selector_all('section.card h2, section h2, .band h2'):
                if mode in (await e.inner_text()):
                    card = await e.evaluate_handle("e=>e.closest('section')"); await card.as_element().screenshot(path=out); break
            else:
                print('no card with heading', repr(mode))
        ov = await pg.evaluate("document.documentElement.scrollWidth>innerWidth")
        print(out, 'overflow', ov, 'errors', errs)
        await b.close()

asyncio.run(main(*sys.argv[1:]))
