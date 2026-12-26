"""Exercise the new control room through the normal routes and strategy clicks."""
from __future__ import annotations

import json
import runpy
from pathlib import Path

ROOT = Path("src/aitrader/web/static")
HERE = Path("research")
URL = "http://desk.test/"
MNT = "MNT/USDT:USDT"
SID = "uni-eb93b51347"
START = 1_797_120_000_000
HOUR = 3_600_000


def check(browser):
    shadow_dir = HERE / "shadow-book"
    archive = shadow_dir / "archive.json"
    full = json.loads((archive if archive.exists() else shadow_dir / "state.json").read_text())
    project = runpy.run_path(str(shadow_dir / "compact.py"))["public_view"]
    compact = json.loads((HERE / "shadow-book/compact.json").read_text())
    autolab = json.loads((HERE / "auto/summary.json").read_text())
    context = {"generated": "2026-12-24 08:12 UTC", "now": {"coins": [
        {"coin": "MNT", "funding": 0.00125, "funding_note": "Лонги платят шортам", "long_share": 58.2},
    ]}}
    recipe = {"strategy": "external_frozen", "params": {"model": "macd_adx", "fast": 14, "adx": 20},
              "exits": {"sl": 2, "tp": 2, "tr": 3, "hold": 500}, "A": {"net": 11.2, "pf": 1.54, "dd": 7.8}}
    demo = {"coin": "MNT", "pair": MNT, "id": SID, "method": "MACD + ADX (MNT, архив)",
            "timeframe": "2h", "status": "ready", "recipe": recipe}
    position = {"enter_tag": SID, "pair": MNT, "trade_id": 20, "open_date": "2026-12-24T04:00:00Z", "is_short": True,
                "profit_abs": 26.7, "stake_amount": 125, "open_rate": 0.80, "current_rate": 0.78, "leverage": 3}
    overview = {"bot_up": True, "entries_paused": False, "open_trades": [position],
                "demo_book": {"strategies": 1, "open_positions": 1, "rows": [demo]},
                "company": {"demo": {"closed_pnl": -5_123.45, "open_pnl": 26.7, "closed": 1, "pf": 0.67}}}
    audited = {"id": 19, "pair": MNT, "strategy": SID, "side": "short", "open": START + HOUR, "close": START + 2 * HOUR,
               "pnl": -5_123.45, "reason": "stop_loss", "entry_price": .75, "weighted_exit": .79, "exit_fills": 2}
    audit = {"trades": {"19": audited, "18": {**audited, "id": 18, "strategy": "manual-" + SID, "manual": True}}}
    trade = {"trade_id": 19, "sleeve_id": SID, "pair": MNT, "is_short": True,
             "open_date": audited["open"], "close_date": audited["close"], "exit_reason": "stop_loss", "profit_abs": audited["pnl"]}
    sys = {"points": [[START, 0], [START + HOUR, 351], [START + HOUR * 2, -813], [START + 3 * HOUR, -5123.45]],
           "missing": ["SIGN"]}
    bt = {"from": START, "to": START + HOUR * 6,
          "stats": {"trades": 2, "pf": 1.5, "net": 3.9, "dd": 2.1},
          "curve": [[START, 0], [START + HOUR, -0.021], [START + 4 * HOUR, .039]],
          "segments": [{"key": "check", "from": START, "to": START + HOUR * 5, "net": 3.9, "trades": 2, "pf": 1.5, "dd": 2.1}],
          "trades": [{"t0": START, "t1": START + HOUR, "short": True, "p0": .78, "p1": .8, "ret": -.021, "why": "sl"},
                     {"t0": START + 2 * HOUR, "t1": START + 4 * HOUR, "short": False, "p0": .78, "p1": .81,
                      "ret": .06129, "why": "tp"}]}
    for r in full["strategies"]:
        if r.get("trade_history") and r.get("fwd") and not r.get("error"):
            row = {**r, "quality": {"status": "noise"}}
            break
    shadow = project({**full, "strategies": [row]})
    assert shadow["quality"] == {"live": 0, "noise": 1}
    assert shadow["strategies"] == [row]
    row["equity_curve"] = [[START, 0], [START + HOUR, row["fwd"]["ret"]]]
    native_path = HERE / "structural-v1/bybit/summary.json"
    native = json.loads(native_path.read_text()) if native_path.exists() else {"markets": {}}
    compact["wallets"]["initial_usdt"] = 1000

    def run_width(width):
        ctx = browser.new_context(viewport={"width": width, "height": 844}, is_mobile=width < 700, has_touch=width < 700)
        page = ctx.new_page()
        errors, requests = [], []
        page.on("pageerror", lambda e: errors.append(str(e)))

        def route(r):
            url = r.request.url
            requests.append(url)
            if url == URL:
                return r.fulfill(path=ROOT / "desk.html", content_type="text/html")
            if url.startswith(URL + "static/"):
                f = ROOT / url.split("/static/")[1].split("?")[0]
                return r.fulfill(path=f, content_type="text/javascript" if f.suffix == ".js" else "text/css")
            endpoints = {"/api/overview": overview, "/api/system/curve?tf=1h": sys, "/api/trades": {"closed": [trade]},
                         "/api/names": {}, "/api/cards": {"cards": []}, "/api/trade-audit": audit}
            endpoint = url[len(URL) - 1:]
            if endpoint in endpoints:
                return r.fulfill(json=endpoints[endpoint])
            if endpoint.startswith("/api/backtest?"):
                return r.fulfill(json=bt)
            public = {"shadow-book/compact.json": compact, "shadow-book/state.json": shadow, "auto/summary.json": autolab,
                      "structural-v1/bybit/summary.json": native, "context/result.json": context}
            for name, doc in public.items():
                if url.endswith("/research/" + name):
                    return r.fulfill(json=doc, headers={"Access-Control-Allow-Origin": "*"})
            if "/research/auto/evidence/" in url:
                file = HERE / "auto/evidence" / url.rsplit("/", 1)[-1]
                if file.exists():
                    return r.fulfill(path=file, content_type="application/json", headers={"Access-Control-Allow-Origin": "*"})
            return r.fulfill(status=404, json={}, headers={"Access-Control-Allow-Origin": "*"})

        def no_overflow():
            assert page.evaluate("document.documentElement.scrollWidth === innerWidth"), ("page overflow", width)
            for el in page.locator(".row-card:visible").all():
                assert el.evaluate("(e) => e.scrollWidth <= e.clientWidth + 1"), ("row overflow", width, el.inner_text())

        def navigate(name):
            page.locator(f'[data-nav="{name}"]').click()
            page.locator(f'[data-nav="{name}"][aria-current="page"]').wait_for()
            page.locator("#desk-main[aria-busy]").wait_for(state="detached")
            no_overflow()

        def close():
            page.get_by_role("button", name="Закрыть стратегию").click()
            page.locator("#strategy-dialog").wait_for(state="hidden")

        page.route("**/*", route)
        page.goto(URL, wait_until="domcontentloaded")
        page.locator("#desk-main canvas").wait_for()
        assert page.locator(".system-state").inner_text() == "Демо онлайн"
        assert not any("shadow-book/state.json" in u for u in requests)
        assert "Неполные котировки: SIGN" in page.locator("figcaption").inner_text()
        no_overflow()
        if width == 390:
            page.screenshot(path="mobile-desk-home.png")

        navigate("demo")
        if width == 390:
            page.locator("#desk-query").fill("MNT")
            page.get_by_role("button", name="Обновить данные").click()
            page.locator("#desk-main[aria-busy]").wait_for(state="detached")
            assert page.locator("#desk-query").input_value() == "MNT"
        item = page.locator(".row-card").first
        assert "MACD + ADX" in item.inner_text() and "external_frozen" not in item.inner_text()
        assert "123,45 USDT" in item.inner_text()
        item.click()
        page.locator("#strategy-dialog canvas").wait_for()
        page.get_by_role("button", name="Тесты", exact=True).click()
        page.locator("#strategy-dialog canvas").wait_for()
        page.get_by_role("button", name="Правила", exact=True).click()
        assert "Минимум ADX" in page.locator("#strategy-content").inner_text()
        assert "Стоп, ATR" in page.locator("#strategy-content").inner_text()
        assert page.locator("#strategy-dialog").evaluate("(e) => e.scrollWidth <= e.clientWidth + 1")
        if width == 390:
            page.screenshot(path="mobile-desk-strategy.png")
        close()
        page.get_by_role("button", name="Позиции", exact=True).click()
        page.locator(".row-card").first.click()
        page.get_by_role("heading", name="Открытые позиции").wait_for()
        assert "125 USDT" in page.locator("#strategy-content").inner_text()
        close()
        page.get_by_role("button", name="Рынок", exact=True).click()
        page.get_by_text("Лонги платят шортам").wait_for()
        assert "0,00125 %" in page.locator(".market-grid").inner_text()
        no_overflow()

        navigate("shadow")
        tiles = page.locator("#desk-main .value-tile").all_text_contents()
        for label, field in (("Стратегий с данными", "current"), ("Закрытых сделок", "current_closed")):
            assert any(label in value and str(compact["coverage"][field]) in "".join(value.split())
                       for value in tiles), (label, tiles)
        page.locator("#desk-query").fill(row["coin"])
        card = page.locator(f'[data-candidate*="|{row["id"]}|{row["group"]}|{row["rank"]}|"]')
        card.first.click()
        page.locator("#strategy-dialog canvas").wait_for()
        assert "Дневные точки капитала" in page.locator("#strategy-dialog").inner_text()
        close()
        page.locator('[data-shadow-mode="trades"]').click()
        page.locator("#desk-list .row-card").first.wait_for()
        assert page.locator("#desk-list .row-card .identity b").first.inner_text()
        assert page.locator("#desk-list .row-card .method").first.inner_text()
        no_overflow()
        if width == 390:
            page.screenshot(path="mobile-desk-shadow.png")

        navigate("research")
        page.locator("#desk-query").fill("MNT")
        page.locator("#desk-list .row-card").first.click()
        page.get_by_role("heading", name="Стресс-издержки").wait_for()
        assert page.locator("#strategy-dialog canvas").is_visible()
        close()
        navigate("archive")
        page.locator(".row-card").first.click()
        page.get_by_text("Исполнений выхода", exact=True).wait_for()
        assert page.locator("#strategy-dialog details[open]").count() == 1
        close()
        assert not errors, (width, errors)
        ctx.close()
    for width in (320, 375, 390, 430, 1440):
        run_width(width)
    print("New control room: overview, demo, shadow, history, exam and archive checked at 320–1440 px")


if __name__ == "__main__":
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        browser = p.chromium.launch(args=["--no-sandbox"])
        check(browser)
        browser.close()
