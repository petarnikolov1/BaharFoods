"""Quick checks of the whole site in demo mode (no database), at phone and desktop width.

    python3 tests/smoke.py            # serves public/ on a local port in demo mode and runs every check

What it checks: no script errors; nothing wider than the screen; the three round photos are round; adding and
removing dishes and the "Виж поръчката" bar; every pop-up freezes the page behind it (wheel, touch swipe,
keyboard), keeps it frozen while another pop-up sits on top, and puts the page back where it was when closed;
Escape and the × close the top pop-up; focus goes back to the button that opened it; the order form refuses empty
details; a full demo order ends on "Поръчката е приета"; the light/dark switch is remembered; the admin pop-ups.
"""
import asyncio, functools, http.server, pathlib, re, shutil, socketserver, sys, tempfile, threading
from playwright.async_api import async_playwright

ROOT = pathlib.Path(__file__).resolve().parent.parent / 'public'
fails, passes = [], 0

def check(cond, what):
    global passes
    if cond: passes += 1
    else: fails.append(what); print('  FAIL', what)

def serve():
    tmp = pathlib.Path(tempfile.mkdtemp())
    shutil.copytree(ROOT, tmp / 'p')
    idx = tmp / 'p' / 'index.html'
    idx.write_text(re.sub(r"^const SUPABASE_URL = '.*';", "const SUPABASE_URL = '';", idx.read_text(), count=1, flags=re.M))  # demo mode
    h = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(tmp / 'p'))
    h.log_message = lambda *a: None
    srv = socketserver.TCPServer(('127.0.0.1', 0), h)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return f'http://127.0.0.1:{srv.server_address[1]}/'

async def frozen(pg, opener, sheet, label, close='x'):
    """Scroll the page, open a pop-up, try to scroll the page behind it, close it, check the page is back."""
    await pg.evaluate("window.scrollTo(0, Math.min(700, document.body.scrollHeight - innerHeight - 10))")
    y0 = await pg.evaluate("scrollY"); top0 = await pg.evaluate("document.querySelector('#menu').getBoundingClientRect().top")
    await opener(); await pg.wait_for_selector(f'#{sheet}:not([hidden])'); await pg.wait_for_timeout(150)
    vw, vh = await pg.evaluate("[innerWidth, innerHeight]")
    await pg.mouse.move(vw / 2, 30); await pg.mouse.wheel(0, 600)                       # wheel over the dark backdrop
    await pg.mouse.move(vw / 2, vh - 60); await pg.mouse.wheel(0, 600)                  # wheel over the pop-up
    await pg.evaluate("window.scrollBy(0, 400)")                                         # what a swipe ends up asking for
    await pg.keyboard.press('PageDown'); await pg.keyboard.press('End')
    await pg.wait_for_timeout(150)
    top1 = await pg.evaluate("document.querySelector('#menu').getBoundingClientRect().top")
    check(abs(top1 - top0) < 2, f'{label}: page behind stays still ({top0:.0f} → {top1:.0f})')
    if close == 'x': await pg.click(f'#{sheet} [data-close]')
    elif close == 'esc': await pg.keyboard.press('Escape')
    await pg.wait_for_timeout(150)
    check(await pg.evaluate(f"document.querySelector('#{sheet}').hidden"), f'{label}: closes ({close})')
    check(abs(await pg.evaluate("scrollY") - y0) < 2, f'{label}: page back at the same place after closing')
    check(not await pg.evaluate("document.body.classList.contains('locked')"), f'{label}: page unfrozen after closing')

async def run(b, base, name, w, h, mobile):
    print(f'— {name} {w}×{h}')
    ctx = await b.new_context(viewport={'width': w, 'height': h}, is_mobile=mobile, has_touch=mobile)
    pg = await ctx.new_page(); errs = []
    pg.on('pageerror', lambda e: errs.append(str(e)))
    await pg.goto(base); await pg.wait_for_selector('#tray .mcat'); await pg.wait_for_timeout(300)

    icons = await pg.evaluate("Promise.all([...document.querySelectorAll('link[rel~=icon], link[rel=apple-touch-icon]')].map(l => fetch(l.href).then(r => r.ok && r.headers.get('content-type').startsWith('image'))))")
    check(len(icons) >= 3 and all(icons), f'favicon and phone icon load {icons}')
    sw = await pg.evaluate("document.documentElement.scrollWidth"); check(sw <= w, f'no sideways scrolling (page {sw}px wide)')
    tops = await pg.evaluate("[...(innerWidth <= 760 ? ['#brandLogo','#callBtn','#navBtn'] : ['#brandLogo','#themeBtn','#acctBtn','#callTop'])].map(s => { const r = document.querySelector(s).getBoundingClientRect(); return Math.round(r.top + r.height / 2); })")
    check(max(tops) - min(tops) < 12, f'header on one line at {w}px {tops}')
    end = await pg.evaluate("""(() => { scrollTo(0, 1e6); const f = document.querySelector('.site-foot').getBoundingClientRect();
      const r = { gap: Math.round(innerHeight - f.bottom), page: getComputedStyle(document.documentElement).backgroundColor, body: getComputedStyle(document.body).backgroundColor, pad: parseFloat(getComputedStyle(document.querySelector('.foot-base')).paddingBottom) }; scrollTo(0, 0); return r; })()""")
    check(end['gap'] <= 1 and end['page'] in ('rgb(47, 94, 52)', 'rgb(35, 64, 42)') and end['body'] == end['page'] and end['pad'] <= 30, f'page ends with the green footer, green past it, no empty space {end}')
    plus = await pg.evaluate("""[...document.querySelectorAll('.mcat')].map(c => [...new Set([...c.querySelectorAll('[data-add]')].map(b => Math.round(b.getBoundingClientRect().right)))])""")
    check(all(len(x) <= 1 for x in plus), f'every + in a category sits in one column {plus}')
    nav = await pg.evaluate("""(() => { const h = document.querySelector('.nb-head'), f = document.querySelector('.site-foot');
      const links = [...document.querySelectorAll('.nb-nav a')];
      return { head: getComputedStyle(h).backgroundColor, foot: getComputedStyle(f).backgroundColor,
        links: links.map(a => a.textContent), targets: links.every(a => document.querySelector(a.getAttribute('href'))),
        shown: links.every(a => a.offsetWidth > 0), white: getComputedStyle(document.querySelector('#brandLogo')).filter.includes('invert'),
        cols: document.querySelectorAll('.foot-grid > div').length, staff: !!document.querySelector('.site-foot a[href="#admin"]:not([hidden])') }; })()""")
    if w > 760:
        check(nav['head'] == nav['foot'] and nav['head'] in ('rgb(47, 94, 52)', 'rgb(35, 64, 42)'), f'green top bar and footer {nav["head"]} {nav["foot"]}')
        check(nav['links'] == ['Менюто днес', 'Доставка', 'Ела на място'] and nav['targets'] and nav['shown'], f'top links shown and lead to their sections {nav["links"]}')
        check(nav['white'], f'white logo on the green bar {nav}')
    else:
        # phones: one quiet row (logo, green "Обади се", menu); the menu button opens the green screen with the links
        bar = await pg.evaluate('''(() => { const h = document.querySelector('.nb-head'), c = document.querySelector('#callBtn');
          return { h: Math.round(h.getBoundingClientRect().height), sticky: getComputedStyle(h).position, call: c.offsetWidth > 0 && c.href.startsWith('tel:'), green: getComputedStyle(c).backgroundColor,
            hidden: ['#themeBtn','#acctBtn','#callTop'].every(s => !document.querySelector(s).offsetWidth) }; })()''')
        check(bar['h'] <= 70 and bar['sticky'] == 'sticky' and bar['call'] and bar['hidden'] and bar['green'] in ('rgb(47, 94, 52)', 'rgb(154, 203, 139)'), f'phone top bar is one quiet row with the green call button {bar}')
        await pg.click('#navBtn'); await pg.wait_for_timeout(150)
        ns = await pg.evaluate('''(() => { const s = document.querySelector('#navSheet'), r = s.querySelector('.sheet-panel').getBoundingClientRect(), l = [...s.querySelectorAll('.nav-links a')];
          return { open: !s.hidden, full: r.width <= innerWidth * 0.7 && r.width >= 230 && Math.round(r.right) >= innerWidth - 1 && r.height >= innerHeight - 1, links: l.map(a => a.querySelector('b').textContent), targets: l.every(a => document.querySelector(a.getAttribute('href'))),
            phone: s.querySelector('#navPhone').href.startsWith('tel:'), acct: s.querySelector('#navAcctLabel').textContent.length > 0, theme: s.querySelector('#navThemeLabel').textContent.length > 0 }; })()''')
        check(ns['open'] and ns['full'] and ns['links'] == ['Менюто днес', 'Доставка', 'Ела на място'] and ns['targets'] and ns['phone'] and ns['acct'] and ns['theme'], f'menu button opens the green side panel (about half the screen) with links, sign-in, theme and phone {ns}')
        await pg.click('#navSheet .nav-links a[href="#terms"]'); await pg.wait_for_timeout(1800)
        moved = await pg.evaluate("[document.querySelector('#navSheet').hidden, Math.round(document.querySelector('#terms').getBoundingClientRect().top), document.body.classList.contains('locked')]")
        check(moved[0] and 40 <= moved[1] <= 140 and not moved[2], f'a menu link closes the screen and scrolls to its section under the bar {moved}')
        await pg.evaluate("scrollTo(0, 0)")
    check(nav['cols'] == 4 and not nav['staff'], f'footer in 4 parts, no staff link for customers {nav}')
    await pg.reload(); await pg.wait_for_selector('#tray .mcat'); await pg.wait_for_timeout(300)   # circles as they first show (before the phone animation)
    pics = await pg.evaluate("[...document.querySelectorAll('#heroPics > .hp')].map(b => [b.querySelector('img').naturalWidth, Math.round(b.getBoundingClientRect().width), Math.round(b.getBoundingClientRect().height)])")
    check(len(pics) == 3 and all(p[0] > 0 and abs(p[1] - p[2]) <= 1 for p in pics), f'three round photos load and are round {pics}')
    check(await pg.evaluate("!document.querySelector('#heroPics .hero-stamp')"), 'no logo stamp over the round photos')
    clock = await pg.inner_text('#heroClock')
    check(clock.startswith('Поръчки до ') and await pg.is_visible('#heroClock'), f'order clock under the title {clock!r}')
    plates = await pg.evaluate("[document.querySelectorAll('#tray .pcard').length, document.querySelectorAll('#tray .pcard > .plate').length, document.querySelectorAll('#tray .pcard > .pcard-pic').length, document.querySelectorAll('#tray .rows').length]")
    check(plates[0] > 0 and plates[0] == plates[1] + plates[2] and plates[1] > 0 and plates[3] == 0, f'every dish row has a photo or a drawn plate {plates}')
    stars = await pg.evaluate("[document.querySelectorAll('#heroStars .star').length, getComputedStyle(document.querySelector('#heroStars')).display]")
    check((stars[0] > 0 and stars[1] == 'flex') if mobile else stars[1] == 'none', f'phones: dishes to swipe under the title {stars}')
    if mobile:
        st0 = await pg.evaluate("(() => { const r = document.querySelector('#heroStars .star').getBoundingClientRect(); return r.bottom + scrollY; })()")
        check(st0 < h + 40, f'phones: first quick-add dish is on the first screen ({st0} of {h})')
        await pg.evaluate("document.querySelector('#heroStars [data-add]').click()")
        sid = await pg.evaluate("document.querySelector('#heroStars .star').dataset.star")
        check(await pg.evaluate(f"!!document.querySelector('#tray [data-dish=\"{sid}\"] [data-dec]')"), 'adding from the swipe row adds to the menu basket')
        await pg.evaluate(f"document.querySelector('#tray [data-dish=\"{sid}\"] [data-dec]').click()")
    soul = await pg.evaluate("[!document.querySelector('#soul').hidden, document.querySelectorAll('#soulQuotes li').length, !document.querySelector('#soulNote').hidden]")
    check(soul == [True, 2, True], f'"Кой готви" shows in the demo with its sample note {soul}')

    # adding a dish must not move its name or price (the place for "− 2 +" is kept)
    pos = '''(sel) => { const r = document.querySelector(sel); const n = r.querySelector('.dish-name, .pcard-name').getBoundingClientRect(), p = r.querySelector('.dish-price, .pcard-price').getBoundingClientRect(); return [Math.round(n.left), Math.round(n.width), Math.round(p.left), Math.round(p.top - r.getBoundingClientRect().top)]; }'''
    for sel in ['.pcard:has(.plate)', '.pcard:has(.pcard-pic)']:
        before = await pg.evaluate(f"({pos})('{sel}')")
        await pg.evaluate(f"document.querySelector('{sel} [data-add]').click()")
        after = await pg.evaluate(f"({pos})('{sel}')")
        check(before == after, f'{sel}: name and price stay put after adding {before} → {after}')
        await pg.evaluate(f"document.querySelector('{sel} [data-dec]').click()")

    words = await pg.evaluate("[...document.querySelectorAll('#tray [data-add]')].filter(b => b.textContent.trim() !== '+').length")
    check(words == 0, f'every add button is only "+" ({words} with words)')

    # every price on one line, and the "− 2 +" buttons inside their card, at this width and at 320px
    async def fits(tag):
        for k in range(2): await pg.evaluate("document.querySelectorAll('.pcard [data-add]').forEach(b => b.click())")
        bad = await pg.evaluate('''[...document.querySelectorAll('.pcard')].map(c => { const r = c.getBoundingClientRect(), q = c.querySelector('.qty').getBoundingClientRect(), p = c.querySelector('.pcard-price'), lh = parseFloat(getComputedStyle(p).lineHeight) || 24;
            return (q.right > r.right + 1 || q.left < r.left - 1 || q.bottom > r.bottom + 1) ? 'buttons outside ' + c.dataset.dish : (p.getBoundingClientRect().height > lh * 1.5 ? 'price on two lines ' + c.dataset.dish : ''); }).filter(Boolean)''')
        check(not bad, f'{tag}: prices on one line, buttons inside the card {bad[:3]}')
        await pg.evaluate("Object.keys(localStorage).length; document.querySelectorAll('.pcard [data-dec]').forEach(b => { b.click(); })")
        await pg.evaluate("document.querySelectorAll('.pcard [data-dec]').forEach(b => { b.click(); })")
    await fits(f'{w}px')
    if mobile:
        await pg.set_viewport_size({'width': 320, 'height': 640}); await pg.wait_for_timeout(200)
        await fits('320px'); await pg.set_viewport_size({'width': w, 'height': h}); await pg.wait_for_timeout(200)

    # basket
    check(await pg.is_hidden('#basketBar'), 'no bar while the basket is empty')
    await pg.evaluate("document.querySelector('.pcard [data-add]').click()"); await pg.evaluate("document.querySelector('.pcard:has(.plate) [data-add]').click()")
    check(await pg.is_visible('#basketBar'), '"Виж поръчката" bar shows after adding')
    check('2 порции' in await pg.inner_text('#basketCount'), 'bar counts 2 portions')
    first = await pg.evaluate("document.querySelector('.pcard:has(.plate)').dataset.dish")
    await pg.evaluate(f"document.querySelector('[data-dish=\"{first}\"] [data-dec]').click()")
    check('1 порция' in await pg.inner_text('#basketCount'), '− takes one away')
    bar = await pg.evaluate("(() => { const r = document.querySelector('#basketBar').getBoundingClientRect(); return [r.bottom, innerHeight, r.right, innerWidth, Math.round(r.width)]; })()")
    if w < 1100:
        check(abs(bar[0] - bar[1]) <= 24, f'bar sits at the bottom of the screen {bar}')
    else:   # design 2 on a computer: the basket is a yellow note at the side, the menu a taped sheet in columns
        check(bar[1] - bar[0] < 60 and bar[3] - bar[2] < 60 and bar[4] < 280, f'basket is a note in the bottom-right corner {bar}')
        items = await pg.evaluate("[...document.querySelectorAll('#basketItems li')].map(li => li.textContent)")
        check(len(items) == 1 and await pg.is_visible('.basket-title'), f'the note lists the chosen dishes {items}')
        sheet = await pg.evaluate('''(() => { const m = document.querySelector('#menu'), r = m.getBoundingClientRect(), n = document.querySelector('#basketBar').getBoundingClientRect();
            const tilted = [m, document.querySelector('#terms'), document.querySelector('#basketBar')].filter(e => getComputedStyle(e).transform !== 'none');
            return { top: getComputedStyle(m).borderTopWidth, centred: Math.abs(r.left - document.querySelector('.hero').getBoundingClientRect().left) <= 2, clear: r.right <= n.left - 8, tilted: tilted.map(e => e.id) }; })()''')
        note = await pg.evaluate("""[...document.querySelectorAll('#terms .term')].filter(r => r.querySelector('dt').getClientRects().length).map(r => [r.querySelector('dt').getBoundingClientRect().top, r.querySelector('dd').getBoundingClientRect().height])""")
        check(len(note) == 4 and all(round(d) <= 36 for _, d in note) and getattr(note, '__len__'), f'delivery note: 4 lines, each on one ruled row {note}')
        check(sheet['top'] == '10px' and sheet['centred'] and sheet['clear'] and not sheet['tilted'], f'menu sheet lines up with the page, straight and clear of the note {sheet}')
    if w < 1100:
        check(await pg.is_hidden('.basket-title') and await pg.is_hidden('#menuCall'), 'phones keep their layout (no note title, no sheet header)')

    # every customer pop-up freezes the page
    async def open_checkout(): await pg.click('#openCheckout')
    await frozen(pg, open_checkout, 'checkout', 'order form', 'x')
    await frozen(pg, open_checkout, 'checkout', 'order form', 'esc')
    async def open_auth():   # a tap, without scrolling to it first; on phones sign-in is in the menu screen
        if w <= 760: await pg.evaluate("document.querySelector('#navBtn').focus({preventScroll:true}); document.querySelector('#navBtn').click(); document.querySelector('#navAcct').click()")
        else: await pg.evaluate("document.querySelector('#acctBtn').focus({preventScroll:true}); document.querySelector('#acctBtn').click()")
    await frozen(pg, open_auth, 'authSheet', 'sign-in window', 'x')
    want = 'navBtn' if w <= 760 else 'acctBtn'
    check(await pg.evaluate("document.activeElement && document.activeElement.id") == want and await pg.evaluate("document.querySelector('#navSheet').hidden"), f'focus back on the sign-in button ({want})')

    # sign-in on top of the order form: still frozen when the top one closes
    await pg.evaluate("window.scrollTo(0, 600)"); y0 = await pg.evaluate("scrollY")
    await pg.click('#openCheckout'); await pg.wait_for_timeout(150)
    check(await pg.evaluate("document.querySelectorAll('#coAcct button').length") == 1, 'checkout: sign-in is one quiet line')
    await pg.click('#coAcct [data-acct-more]'); await pg.wait_for_selector('#coAcct [data-aumail]')
    await pg.click('#coAcct [data-aumail]'); await pg.wait_for_selector('#authSheet:not([hidden])')
    check(await pg.is_visible('#au-email'), 'email form opens from the order form')
    await pg.keyboard.press('Escape'); await pg.wait_for_timeout(100)
    check(await pg.is_visible('#checkout') and await pg.is_hidden('#authSheet'), 'Escape closes only the top window')
    check(await pg.evaluate("document.body.classList.contains('locked')"), 'page still frozen under the order form')
    await pg.mouse.wheel(0, 500); await pg.wait_for_timeout(100)
    await pg.click('#checkout [data-close]'); await pg.wait_for_timeout(150)
    check(abs(await pg.evaluate("scrollY") - y0) < 2, 'page back in place after closing both')

    # the order form refuses empty details, then a full demo order
    await pg.click('#openCheckout'); await pg.wait_for_timeout(150)
    cw = await pg.evaluate("(() => { const e = document.querySelector('#coWhen'); return [!!(e && e.getClientRects().length), e ? e.textContent : ''] })()")
    check(cw[0] and 'Поръчки до' in cw[1] and '11:00' in cw[1], f'the order form says the delivery days and the order deadline {cw}')
    for k in ['name', 'phone', 'address']:
        await pg.fill(f'#co-{k}', '')
    await pg.click('#coSend'); await pg.wait_for_timeout(200)
    check(await pg.is_hidden('#thanks'), 'empty form is not sent')
    await pg.fill('#co-name', 'Тест Тестов'); await pg.fill('#co-phone', '0888123456'); await pg.fill('#co-address', 'бул. Прага 10, ет. 2')
    await pg.fill('#co-email', 'не-е-имейл'); await pg.click('#coSend'); await pg.wait_for_timeout(200)
    check(await pg.is_hidden('#thanks') and await pg.is_visible('#co-email ~ .err'), 'a wrong email is refused with a message')
    await pg.fill('#co-email', 'test@example.com')
    await pg.click('#coSend'); await pg.wait_for_timeout(700)
    check(await pg.is_visible('#thanks'), 'demo order goes through to "Поръчката е приета"')
    code = (await pg.inner_text('#thanks .big-no')).strip()
    check(re.fullmatch(r'BF-[2-9A-HJKMNP-Z]{6}', code) is not None, f'order shown by a random code, not a number ({code})')
    fits = await pg.evaluate("(() => { const e = document.querySelector('#thanks .big-no'), p = e.parentElement.getBoundingClientRect(), r = e.getBoundingClientRect(); return r.right <= p.right + 1 && e.scrollWidth <= e.clientWidth + 1; })()")
    check(fits, 'the order code fits on the screen')
    check(await pg.evaluate("document.body.classList.contains('locked')"), 'page frozen under "Поръчката е приета"')
    await pg.click('#thanks [data-close]'); await pg.wait_for_timeout(150)
    check(not await pg.evaluate("document.body.classList.contains('locked')"), 'page unfrozen after "Поръчката е приета"')
    check(await pg.is_hidden('#basketBar'), 'basket empty after the order')
    check(await pg.is_visible('#trackPill'), 'the order bar shows the new order')
    again = await pg.evaluate("[!document.querySelector('#againBtn').hidden, document.querySelector('#againList').textContent]")
    check(again[0] and '× ' in again[1], f'"Поръчай пак същото" offers the last order {again}')
    await pg.click('#againBtn'); await pg.wait_for_selector('#checkout:not([hidden])')
    check(await pg.evaluate("document.querySelectorAll('#coLines [data-dec]').length") >= 1, '"Поръчай пак същото" fills the basket and opens the order')
    await pg.keyboard.press('Escape'); await pg.wait_for_timeout(200)
    await pg.evaluate("localStorage.removeItem('dm_cart')"); await pg.evaluate("document.querySelectorAll('#tray [data-dec]').forEach(b => b.click())"); await pg.wait_for_timeout(150)
    await pg.evaluate("document.querySelectorAll('#tray [data-dec]').forEach(b => b.click())"); await pg.wait_for_timeout(150)
    # the restaurant deletes the order: the customer's page forgets it (when they come back, and after a reload)
    await pg.evaluate('''(() => { const k = 'dm_demo_v2', db = JSON.parse(localStorage.getItem(k)), last = JSON.parse(localStorage.getItem('dm_last_order'));
        db.orders = db.orders.filter(o => o.id !== last.id); localStorage.setItem(k, JSON.stringify(db)); })()''')
    await pg.evaluate("document.dispatchEvent(new Event('visibilitychange'))"); await pg.wait_for_timeout(300)
    check(await pg.is_hidden('#trackPill') and await pg.evaluate("localStorage.getItem('dm_last_order')") is None, 'a deleted order disappears from the customer page')
    await pg.reload(); await pg.wait_for_timeout(500)
    check(await pg.is_hidden('#trackPill'), 'and stays gone after a reload')

    # design Д: the name spelled in food photos, inside the page width, never under the round photos
    hw = await pg.evaluate('''(() => { const im = [...document.querySelectorAll('#heroWord img')].filter(i => i.offsetParent), p = document.querySelector('#heroPics').getBoundingClientRect(),
        t = document.querySelector('.hero-text').getBoundingClientRect(), f = document.querySelector('#heroWord .hw-f').getBoundingClientRect();
        const apart = (a, b) => a.right <= b.left + 1 || b.right <= a.left + 1 || a.bottom <= b.top + 1 || b.bottom <= a.top + 1;
        return [im.length === 2 && im.every(i => i.complete && i.naturalWidth > 0), im.every(i => i.getBoundingClientRect().right <= innerWidth),
          im.every(i => apart(i.getBoundingClientRect(), p)), apart(t, f), document.querySelector('#heroWordTag').textContent.length > 0] })()''')
    check(all(hw), 'food-photo name (BAHAR, tagline, FOODS) shows, fits the width and stays clear of the text and the round photos')
    if w <= 760:   # phones: breathing room — full-width order button, 24px side margins, more space between dish categories
        sp = await pg.evaluate('''(() => { const b = document.querySelector('#heroGo').getBoundingClientRect(), t = document.querySelector('.hero-text').getBoundingClientRect(),
          c = [...document.querySelectorAll('.mcat')].map(e => e.getBoundingClientRect()); return [Math.round(b.width), Math.round(t.width), Math.round(t.left), c.length > 1 ? Math.round(c[1].top - c[0].bottom) : 0]; })()''')
        check(sp[0] >= sp[1] - 1 and sp[2] >= 24 and sp[3] >= 44, f'phone layout breathes: full-width button, side margins, category gaps {sp}')
    if w <= 760:   # phones: the order deadline and delivery days are not at the top; they are under Доставка (and in the order form)
        top = await pg.evaluate('''(() => { const v = (e) => !!(e && e.getClientRects().length && e.textContent.trim());
          const rows = [...document.querySelectorAll('#terms .term')].filter(r => r.querySelector('dt').getClientRects().length).map(r => r.textContent);
          return [v(document.querySelector('#menuNote.is-plain')), v(document.querySelector('#brandDays')), rows.some(t => t.includes('Дни и часове') && t.includes('11:00')), rows.some(t => t.includes('Поръчки за деня'))]; })()''')
        check(not top[0] and not top[1] and top[2] and top[3], f'phones: no deadline/days lines at the top, both shown under Доставка {top}')
    if w <= 760:   # phones: the circles turn and open into cards with the dish names; a tap orders that dish
        await pg.evaluate("document.querySelector('#heroPics').scrollIntoView({ block: 'end' })"); await pg.wait_for_timeout(900)
        early = await pg.evaluate("document.querySelector('#heroPics').classList.contains('is-cards')")
        await pg.evaluate("scrollBy(0, document.querySelector('#heroPics').getBoundingClientRect().top - innerHeight * 0.2)"); await pg.wait_for_timeout(2600)
        cards = await pg.evaluate('''(() => { const b = document.querySelector('#heroPics'), c = [...b.querySelectorAll('.hp')].map(e => e.getBoundingClientRect());
          return { on: b.classList.contains('is-cards'), wide: c.map(r => Math.round(r.width)), order: c.every((r, i) => !i || r.top >= c[i - 1].bottom + 4),
            rect: c.every(r => r.width > r.height * 1.2), names: [...b.querySelectorAll('.hp-name')].map(n => getComputedStyle(n).opacity === '1' && n.querySelector('.hp-title').textContent.length > 2 && n.querySelector('.hp-meta').textContent.length > 2 && !!n.querySelector('.hp-swash')) }; })()''')
        check(not early and cards['on'] and cards['order'] and cards['rect'] and max(cards['wide']) - min(cards['wide']) <= 1 and len(cards['names']) == 3 and all(cards['names']), f'hero circles open into three same-size cards with dish names {cards}')
        before = await pg.evaluate("Object.values(JSON.parse(localStorage.getItem('dm_cart') || '{}')).filter(v => typeof v === 'object').reduce((a, o) => a + Object.values(o).reduce((x, y) => x + y, 0), 0)")
        did = await pg.evaluate("document.querySelector('#heroPics .hp[data-dish-id]:not([data-dish-id=\"\"])').dataset.dishId")
        await pg.click(f'#heroPics .hp[data-dish-id="{did}"]'); await pg.wait_for_timeout(1100)
        got = await pg.evaluate(f'''(() => {{ const r = document.querySelector('#tray [data-dish="{did}"]').getBoundingClientRect(); const o = document.querySelector('#tray [data-dish="{did}"] .qty output');
          return [r.top >= 0 && r.bottom <= innerHeight, o ? o.textContent : null, !!document.querySelector('#tray [data-dish="{did}"].just-added')]; }})()''')
        check(got[0] and got[1] == '1' and got[2], f'tapping a hero photo goes to that dish and puts 1 in the order {got}')
        await pg.evaluate(f"document.querySelector('#tray [data-dish=\"{did}\"] [data-dec]').click()"); await pg.evaluate("scrollTo(0, 0)")
        await pg.wait_for_timeout(2800)
        back = await pg.evaluate("[document.querySelector('#heroPics').classList.contains('is-cards'), [...document.querySelectorAll('#heroPics .hp')].map(b => Math.round(b.getBoundingClientRect().width - b.getBoundingClientRect().height))]")
        check(not back[0] and all(abs(x) <= 1 for x in back[1]), f'scrolling back up turns the cards into circles again {back}')
        ph = await pg.evaluate("(() => { const h = document.querySelector('#pullHint'), r = h.getBoundingClientRect(); return [h.offsetWidth > 0, Math.round(innerWidth - r.right), h.querySelectorAll('.pull-dots i').length, Math.round(r.top + r.height / 2 - innerHeight / 2)]; })()")
        check(ph[0] and ph[1] == 0 and ph[2] == 5 and abs(ph[3]) <= 2, f'dots-and-leaf hint sits on the right edge in the middle {ph}')
        # pulling from the right edge opens the side menu
        await pg.evaluate('''(() => { const mk = (x) => new Touch({ identifier: 2, target: document.body, clientX: x, clientY: 400 });
          dispatchEvent(new TouchEvent('touchstart', { touches: [mk(innerWidth - 6)] })); dispatchEvent(new TouchEvent('touchmove', { touches: [mk(innerWidth - 30)] }));
          dispatchEvent(new TouchEvent('touchmove', { touches: [mk(innerWidth - 90)] })); dispatchEvent(new TouchEvent('touchend', { touches: [] })); })()''')
        await pg.wait_for_timeout(300)
        check(await pg.evaluate("!document.querySelector('#navSheet').hidden"), 'pulling from the right edge opens the side menu')
        br = await pg.evaluate("(() => { const s = document.querySelector('#navBranch svg'); return s ? [s.querySelectorAll('image').length, Math.round(s.getBoundingClientRect().height)] : null; })()")
        check(br and br[0] == 5 and br[1] > 80, f'the menu panel shows the green branch with photo leaves {br}')
        await pg.evaluate("document.querySelector('#navSheet .nav-x').click()"); await pg.wait_for_timeout(100)
        # no menu put up yet: the circles do not open
        await pg.evaluate("document.querySelectorAll('#heroPics .hp').forEach(b => b.dataset.dishId = ''); scrollTo(0, 0)"); await pg.wait_for_timeout(2600)
        await pg.evaluate("scrollBy(0, document.querySelector('#heroPics').getBoundingClientRect().top - innerHeight * 0.2)"); await pg.wait_for_timeout(2600)
        check(not await pg.evaluate("document.querySelector('#heroPics').classList.contains('is-cards')"), 'without a menu the circles stay circles')
        await pg.reload(); await pg.wait_for_selector('#tray .mcat'); await pg.wait_for_timeout(300)
        # the side menu closes with a swipe to the right
        await pg.click('#navBtn'); await pg.wait_for_timeout(250)
        await pg.evaluate('''(() => { const p = document.querySelector('#navSheet .sheet-panel'), r = p.getBoundingClientRect(), mk = (x) => new Touch({ identifier: 1, target: p, clientX: x, clientY: r.top + 300 });
          p.dispatchEvent(new TouchEvent('touchstart', { touches: [mk(r.left + 40)], bubbles: true }));
          p.dispatchEvent(new TouchEvent('touchmove', { touches: [mk(r.left + 90)], bubbles: true }));
          p.dispatchEvent(new TouchEvent('touchmove', { touches: [mk(r.left + 190)], bubbles: true }));
          p.dispatchEvent(new TouchEvent('touchend', { touches: [], changedTouches: [mk(r.left + 190)], bubbles: true })); })()''')
        await pg.wait_for_timeout(400)
        check(await pg.evaluate("document.querySelector('#navSheet').hidden && !document.body.classList.contains('locked')"), 'side menu closes with a swipe to the right')
    # light / dark switch
    before = await pg.evaluate("document.documentElement.dataset.theme || ''")
    await pg.evaluate("document.querySelector('#themeBtn').click()"); after = await pg.evaluate("document.documentElement.dataset.theme")
    await pg.reload(); await pg.wait_for_timeout(300)
    check(after in ('light', 'dark') and after != before and await pg.evaluate("document.documentElement.dataset.theme") == after, 'light/dark choice is remembered')
    await pg.evaluate("document.documentElement.dataset.theme = 'dark'")
    check(await pg.evaluate("getComputedStyle(document.querySelector('#site')).getPropertyValue('--paper').trim().toUpperCase()") == '#262B22', 'dark mode uses the olive page colour')
    await pg.evaluate("document.documentElement.dataset.theme = %r" % after)

    # small widths: header on one line, no sideways scrolling
    if mobile:
        await pg.set_viewport_size({'width': 320, 'height': 640}); await pg.wait_for_timeout(200)
        check(await pg.evaluate("document.documentElement.scrollWidth") <= 320, 'no sideways scrolling at 320px')
        tops = await pg.evaluate("[...(innerWidth <= 760 ? ['#brandLogo','#callBtn','#navBtn'] : ['#brandLogo','#themeBtn','#acctBtn','#callTop'])].map(s => Math.round(document.querySelector(s).getBoundingClientRect().top))")
        check(max(tops) - min(tops) < 40, f'header on one line at 320px {tops}')
        await pg.set_viewport_size({'width': w, 'height': h})

    # admin pop-ups (demo opens the admin without a login)
    await pg.goto(base + '#admin'); await pg.wait_for_timeout(500)
    async def open_dish(): await pg.evaluate("document.querySelector('#newDish').click()")
    await frozen(pg, open_dish, 'dishSheet', 'admin dish editor', 'x')
    await pg.click('#tab-orders'); await pg.wait_for_timeout(150)
    async def open_phone(): await pg.evaluate("document.querySelector('#phoneOrder').click()")
    await frozen(pg, open_phone, 'phoneSheet', 'admin phone order', 'esc')
    # admin: texts are changed only live on the site — no Текстове tab, a "✎ Редактирай текстовете" button instead
    await pg.goto(base + '#admin'); await pg.wait_for_timeout(500)
    tabs_fit = await pg.evaluate("(() => { const t = document.querySelector('#tabs .tabs') || document.querySelector('.tabs'); return [...t.querySelectorAll('.tab')].every(b => { const r = b.getBoundingClientRect(); return r.left >= -1 && r.right <= innerWidth + 1; }); })()")
    check(tabs_fit, 'all admin tabs fit on the screen')
    check(await pg.evaluate("!document.querySelector('#tab-texts') && !document.querySelector('[data-pane=texts]')") and await pg.is_visible('#admEditTexts'), 'no texts list in the admin, only the live-edit button')
    check(await pg.evaluate("!document.querySelector('#editFab')"), 'no floating red edit button on the site')

    # edit mode on the page: a pen next to each text, the editor, the page changes at once
    await pg.click('#admEditTexts'); await pg.wait_for_timeout(600)   # from the admin: back to the site, with the pens on
    pens = await pg.evaluate("document.querySelectorAll('#site .tx-pen').length")
    check(pens >= 12 and await pg.is_visible('#editBar'), f'edit mode shows a pen next to the texts ({pens})')
    hash0 = await pg.evaluate("location.hash")
    await pg.evaluate("document.querySelector('#heroGo .tx-pen').click()"); await pg.wait_for_timeout(300)
    check(await pg.is_visible('#txSheet') and await pg.input_value('#txe') == 'Поръчай обяд' and await pg.evaluate("location.hash") == hash0, 'the pen on a button opens the editor, not the button')
    await pg.fill('#txe', 'Хайде, поръчай'); await pg.click('#txeSave'); await pg.wait_for_timeout(400)
    check((await pg.evaluate("document.querySelector('#heroGo').firstChild.nodeValue")).strip() == 'Хайде, поръчай', 'the page shows the new text at once')
    check(await pg.evaluate("!!document.querySelector('#heroGo .tx-pen')"), 'the pen is back after saving')
    await pg.evaluate("document.querySelector('.pcard:has(.plate) [data-add]').click()"); await pg.evaluate("document.querySelector('#openCheckout').click()"); await pg.wait_for_timeout(400)
    await pg.fill('#co-phone', '0888 000 111')
    await pg.evaluate("document.querySelector('label[for=co-name] .tx-pen').click()"); await pg.wait_for_timeout(300)
    check(await pg.input_value('#txe') == 'Име', 'pens work inside the order form')
    await pg.fill('#txe', 'Как се казвате?'); await pg.click('#txeSave'); await pg.wait_for_timeout(400)
    check(await pg.is_visible('#checkout') and (await pg.evaluate("document.querySelector('label[for=co-name]').firstChild.nodeValue")).strip() == 'Как се казвате?', 'the order form changes while it stays open')
    check(await pg.input_value('#co-phone') == '0888 000 111', 'what was typed in the form is kept')
    await pg.evaluate("document.querySelector('label[for=co-name] .tx-pen').click()"); await pg.wait_for_timeout(300)
    await pg.click('#txeReset'); await pg.wait_for_timeout(400)
    check((await pg.evaluate("document.querySelector('label[for=co-name]').firstChild.nodeValue")).strip() == 'Име', '"Върни първоначалния текст" works from the pen too')
    await pg.keyboard.press('Escape'); await pg.evaluate("document.querySelector('.pcard:has(.plate) [data-dec]').click()")
    await pg.evaluate("document.querySelector('#heroGo .tx-pen').click()"); await pg.wait_for_timeout(300); await pg.click('#txeReset'); await pg.wait_for_timeout(300)
    await pg.click('#editDone'); await pg.wait_for_timeout(300)
    check(await pg.evaluate("document.querySelectorAll('.tx-pen').length") == 0 and await pg.is_hidden('#editBar'), '"Готово" leaves edit mode without pens')
    check((await pg.inner_text('#heroGo')).strip() == 'Поръчай обяд', 'texts are back to the originals')

    # admin: ▲ ▼ move a dish inside its category, and the site follows
    await pg.goto(base + '#admin/menu'); await pg.wait_for_timeout(400)
    cat, names = await pg.evaluate('''(() => { for (const c of document.querySelectorAll('#admDishes .adm-cat')) { const on = [...c.querySelectorAll('.adm-dish:not(.off) .info b')].map(b => b.textContent);
        if (on.length >= 2) return [c.querySelector('h4').firstChild.textContent.trim(), [...c.querySelectorAll('.adm-dish .info b')].map(b => b.textContent)]; } return [null, []]; })()''')
    first_on = await pg.evaluate(f'''[...document.querySelectorAll('#admDishes .adm-cat')].find(c => c.querySelector('h4').firstChild.textContent.trim() === {cat!r}).querySelector('.adm-dish:not(.off) [data-move][data-dir="1"]').dataset.move''')
    await pg.click(f'[data-move="{first_on}"][data-dir="1"]'); await pg.wait_for_timeout(300)
    after = await pg.evaluate(f'''[...[...document.querySelectorAll('#admDishes .adm-cat')].find(c => c.querySelector('h4').firstChild.textContent.trim() === {cat!r}).querySelectorAll('.adm-dish .info b')].map(b => b.textContent)''')
    first_name = await pg.evaluate(f"document.querySelector('.info[data-edit=\"{first_on}\"] b').textContent")
    moved = names[:]; i = names.index(first_name); moved[i], moved[i + 1] = moved[i + 1], moved[i]
    check(after == moved, f'▼ moves the dish one place down in {cat}')
    check(await pg.is_disabled(f'#admDishes .adm-cat:first-child .adm-dish:first-of-type [data-dir="-1"]'), '▲ is off for the first dish')
    await pg.goto(base + '#menu'); await pg.wait_for_timeout(400)
    site_order = await pg.evaluate(f'''(() => {{ const c = [...document.querySelectorAll('#tray .mcat')].find(x => x.querySelector('.mcat-h').textContent.trim() === {cat!r}); return c ? [...c.querySelectorAll('.pcard-name, .dish-name')].map(x => x.firstChild.textContent.trim()) : []; }})()''')
    adm_on = [n for n in after if n in site_order]
    check(sorted(site_order) == sorted(adm_on) and [n for n in after if n in site_order] == [n for n in sorted(site_order, key=after.index)], 'the site shows the new order')
    check(after.index(site_order[0]) <= after.index(site_order[-1]) if site_order else False, 'site order follows the admin order')

    # admin: the "Или ела на място" picture can be replaced
    await pg.goto(base + '#admin/settings'); await pg.wait_for_timeout(400)
    await pg.set_input_files('#s-visit', str(ROOT / 'img' / 'butche.jpg')); await pg.wait_for_timeout(500)
    await pg.set_input_files('#s-hero-0', str(ROOT / 'img' / 'sarmi.jpg')); await pg.wait_for_timeout(500)
    await pg.click('#saveSettings'); await pg.wait_for_timeout(400)
    await pg.goto(base + '#menu'); await pg.wait_for_timeout(400)
    check((await pg.get_attribute('#visitPic', 'src')).startswith('data:image/jpeg'), 'new "Или ела на място" picture shows on the site')
    await pg.goto(base + '#admin/settings'); await pg.wait_for_timeout(400)
    check((await pg.get_attribute('#s-hero .hero-slot img', 'src') or '').startswith('data:image'), 'round photo slot is saved')
    await pg.click('#s-visit-reset'); await pg.click('[data-hero-clear="0"]'); await pg.click('#saveSettings'); await pg.wait_for_timeout(300)

    await pg.goto(base); await pg.wait_for_timeout(200)
    await pg.goto(base + '#admin/orders'); await pg.wait_for_timeout(500)
    check(await pg.is_visible('[data-pane="orders"]') and await pg.evaluate("location.hash") == '#admin', 'link #admin/orders opens the Поръчки tab')
    await pg.goto(base + '#menu'); await pg.wait_for_timeout(300)
    check(await pg.is_visible('#site') and not await pg.evaluate("document.body.classList.contains('locked')"), 'leaving the admin leaves no frozen page')

    src = (ROOT / 'index.html').read_text()
    check("prompt: 'select_account'" in src, 'Google sign-in always shows the account chooser')
    check(not errs, f'no script errors {errs}')
    await ctx.close()

async def main():
    base = serve()
    async with async_playwright() as p:
        b = await p.chromium.launch()
        await run(b, base, 'phone', 390, 760, True)
        await run(b, base, 'desktop', 1280, 800, False)
        await b.close()
    print(f'\n{passes} passed, {len(fails)} failed')
    sys.exit(1 if fails else 0)

asyncio.run(main())
