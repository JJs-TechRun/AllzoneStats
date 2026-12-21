"""Load every page at desktop (light) and phone (dark) width; report script errors and sideways overflow.
usage: [PWHL_SITE=path/to/index.html] python3 sweep.py"""
import asyncio, json
from playwright.async_api import async_playwright
from _common import URL, PFX, data, launch, routes


async def main():
    hs = routes(data())
    async with async_playwright() as p:
        b = await launch(p)
        for w, mob in ((1280, False), (390, True)):
            ctx = await b.new_context(viewport={'width': w, 'height': 900}, has_touch=mob, is_mobile=mob, color_scheme='dark' if mob else 'light')
            pg = await ctx.new_page(); errs = []; pg.on('pageerror', lambda e: errs.append(str(e)))
            await pg.goto(URL); await pg.wait_for_timeout(800)
            ov = []
            for h in hs:
                await pg.evaluate(f"location.hash={json.dumps(h)}"); await pg.wait_for_timeout(60)
                if await pg.evaluate("document.documentElement.scrollWidth>innerWidth+1"): ov.append(h)
            for sv in ['5v5', 'pp', 'pk', 'sh', 'spl', 'phy', 'fo', 'bio']:
                await pg.evaluate(f"location.hash='{PFX}stats'"); await pg.wait_for_timeout(50)
                if await pg.query_selector(f'[data-sv="{sv}"]'):
                    await pg.click(f'[data-sv="{sv}"]'); await pg.wait_for_timeout(60)
            print(w, 'pages', len(hs), 'errors', errs[:3], 'overflow', ov[:5])
        await b.close()

asyncio.run(main())
