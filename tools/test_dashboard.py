"""Browser test of out/dashboard.html (headless Chromium via Playwright).
Checks every tab, search, filters, sliders, evidence drawer, Fit check, CSV exports, Data health,
and that the scores the page computes equal out/company_master.csv.
Usage: python tools/test_dashboard.py [chrome_path]"""
import asyncio
import csv
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "out")
CHROME = sys.argv[1] if len(sys.argv) > 1 else None
results = []


def ok(name, cond, detail=""):
    results.append({"test": name, "result": "PASS" if cond else "FAIL", "detail": str(detail)[:300]})


async def main():
    from playwright.async_api import async_playwright
    master = list(csv.DictReader(open(os.path.join(OUT, "company_master.csv"), encoding="utf-8")))
    reap = list(csv.DictReader(open(os.path.join(OUT, "reapproach.csv"), encoding="utf-8")))
    shots = os.path.join(OUT, "dq", "dashboard_screens")
    os.makedirs(shots, exist_ok=True)
    async with async_playwright() as p:
        kw = {"args": ["--no-sandbox"]}
        if CHROME:
            kw["executable_path"] = CHROME
        b = await p.chromium.launch(**kw)
        ctx = await b.new_context(viewport={"width": 1440, "height": 1000}, accept_downloads=True)
        pg = await ctx.new_page()
        errs = []
        pg.on("pageerror", lambda e: errs.append(str(e)))
        pg.on("console", lambda m: errs.append(m.text) if m.type == "error" else None)
        await pg.goto("file://" + os.path.join(OUT, "dashboard.html"))
        await pg.wait_for_timeout(1500)
        # figures match master
        js = await pg.evaluate("() => D.companies.map(c => [c.n, c.s, Math.round(c.cf*1000)/1000, c.r])")
        mm = {m["name"]: m for m in master}
        diffs = [(n, s, mm[n]["score"]) for n, s, cf, r in js if n in mm and abs(s - float(mm[n]["score"])) > 0.05]
        ok("page scores = company_master.csv scores", not diffs and len(js) == len(master), f"{len(diffs)} differ; n={len(js)}/{len(master)}")
        rdiff = [(n, r, mm[n]["rank"]) for n, s, cf, r in js if n in mm and r != int(mm[n]["rank"])]
        ok("page ranks = company_master.csv ranks", not rdiff, f"{len(rdiff)} differ, e.g. {rdiff[:3]}")
        kpi = await pg.inner_text("#rank-kpis")
        lapsed = sum(1 for m in master if m["mit_status"].startswith("Lapsed"))
        ok("KPI 'came for previous batch' equals master", str(lapsed) in kpi, kpi.replace("\n", " | "))
        await pg.screenshot(path=os.path.join(shots, "1_ranking.png"))
        # search
        await pg.fill("#q", "walmart"); await pg.wait_for_timeout(300)
        names = await pg.eval_on_selector_all("#rank-tbl tbody tr td:nth-child(2) b", "els => els.map(e => e.textContent)")
        ok("search finds Walmart", any("Walmart" in n for n in names), names[:3])
        await pg.fill("#q", "")
        # status filter
        await pg.select_option("#f-status", "Lapsed"); await pg.wait_for_timeout(300)
        chips = await pg.eval_on_selector_all("#rank-tbl tbody tr td:nth-child(5)", "els => els.map(e => e.textContent)")
        ok("status filter shows only Lapsed", chips and all("Lapsed" in c for c in chips), f"{len(chips)} rows")
        cnt = await pg.inner_text("#rank-count")
        ok("Lapsed filter count = master count", f"of {lapsed}" in cnt.replace(",", ""), cnt)
        await pg.select_option("#f-status", "")
        # peer filter
        await pg.select_option("#f-peer", "VIT"); await pg.wait_for_timeout(300)
        cnt = await pg.inner_text("#rank-count")
        vit = sum(1 for m in master if "VIT" in (m["peer_colleges"] or "").split("; "))
        ok("peer-college filter count = master", f"of {vit:,}" in cnt, f"{cnt} vs {vit}")
        await pg.select_option("#f-peer", "")
        # sliders: change and reset, source data unchanged
        before = await pg.evaluate("() => JSON.stringify(D.companies.slice(0,50).map(c => c.comp))")
        top_before = await pg.evaluate("() => [...D.companies].sort((a,b)=>a.r-b.r).slice(0, 20).map(c => c.n).join('|')")
        await pg.click("#wdet summary")
        await pg.eval_on_selector("input[data-k=peer_demand]", "e => { e.value = 0; e.dispatchEvent(new Event('input', {bubbles:true})); }")
        await pg.eval_on_selector("input[data-k=compensation]", "e => { e.value = 0; e.dispatchEvent(new Event('input', {bubbles:true})); }")
        await pg.wait_for_timeout(300)
        top_after = await pg.evaluate("() => [...D.companies].sort((a,b)=>a.r-b.r).slice(0, 20).map(c => c.n).join('|')")
        ok("moving sliders changes the ranking (top 20)", top_before != top_after, f"{top_before[:60]} -> {top_after[:60]}")
        after = await pg.evaluate("() => JSON.stringify(D.companies.slice(0,50).map(c => c.comp))")
        ok("sliders do not change underlying component data", before == after)
        await pg.click("#wreset"); await pg.wait_for_timeout(300)
        top_reset = await pg.evaluate("() => [...D.companies].sort((a,b)=>a.r-b.r).slice(0, 20).map(c => c.n).join('|')")
        ok("reset restores configured ranking", top_reset == top_before, top_reset)
        # missing-data mode switch
        await pg.check("input[name=mm][value=ignore]"); await pg.wait_for_timeout(300)
        n_ign = await pg.evaluate("() => D.companies.filter(c => c.r >= 1).length")
        n_zero = await pg.evaluate("() => D.companies.filter(c => !Object.values(c.comp).some(v => v != null)).length")
        ok("missing = ignore keeps every company in the ranking", n_ign == len(master), f"{n_ign} ranked; {n_zero} with no data at all sit at the bottom")
        await pg.check("input[name=mm][value=neutral]"); await pg.wait_for_timeout(300)
        # export ranking CSV
        async with pg.expect_download() as d:
            await pg.click("#exp-rank")
        dl = await d.value
        path = await dl.path()
        rows = list(csv.DictReader(open(path, encoding="utf-8-sig")))
        ok("ranking CSV export has all companies", len(rows) == len(master), len(rows))
        em = {r["company"]: r["score"] for r in rows}
        bad = [n for n in em if n in mm and abs(float(em[n]) - float(mm[n]["score"])) > 0.05]
        ok("exported scores = company_master.csv", not bad, bad[:3])
        # evidence drawer
        await pg.fill("#q", "rubrik"); await pg.wait_for_timeout(300)
        await pg.click("#rank-tbl tbody tr.click >> nth=0"); await pg.wait_for_timeout(400)
        dr = await pg.inner_text("#dbody")
        ok("evidence drawer shows verified external fact with source", "verified" in dr and "Revenue growth" in dr, dr[:200])
        ok("evidence drawer shows peer rows and MIT drives sections", "peer colleges" in dr.lower() and "mit drives" in dr.lower())
        await pg.screenshot(path=os.path.join(shots, "2_evidence.png"))
        await pg.keyboard.press("Escape"); await pg.fill("#q", "")
        # tabs
        for t in ["hit", "prof", "fit", "reap", "health"]:
            await pg.click(f"#tabs button[data-t={t}]"); await pg.wait_for_timeout(500)
            vis = await pg.is_visible(f"#s-{t}")
            ok(f"tab '{t}' renders", vis)
            await pg.screenshot(path=os.path.join(shots, f"3_{t}.png"), full_page=True)
            if t == "hit":
                n = await pg.eval_on_selector_all("#hit-tbl tbody tr", "e => e.length")
                hit = json.load(open(os.path.join(OUT, "college_profiles.json")))["hit"]
                ok("hit table rows = missing list in profiles", n == min(200, hit["missing_multi_peer_total"]), f"{n}")
                async with pg.expect_download() as d:
                    await pg.click("#exp-hit")
                ok("hit CSV export downloads", (await d.value) is not None)
            if t == "prof":
                n = await pg.eval_on_selector_all("#prof-all tbody tr", "e => e.length")
                prof = json.load(open(os.path.join(OUT, "college_profiles.json")))["groups"]
                ok("college overview lists every group", n == len(prof), f"{n} vs {len(prof)}")
            if t == "reap":
                n = await pg.eval_on_selector_all("#reap-tbl tbody tr", "e => e.length")
                ok("re-approach rows = reapproach.csv", n == len(reap), f"{n} vs {len(reap)}")
                async with pg.expect_download() as d:
                    await pg.click("#exp-reap")
                p2 = await (await d.value).path()
                ok("re-approach CSV export rows", len(list(csv.DictReader(open(p2, encoding="utf-8-sig")))) == len(reap))
            if t == "fit":
                await pg.fill("#fx-name", "Rapido"); await pg.dispatch_event("#fx-name", "change")
                await pg.fill("#fx-ctc", "18"); await pg.select_option("#fx-active", "yes")
                await pg.click("#fx-run"); await pg.wait_for_timeout(300)
                out = await pg.inner_text("#fit-out")
                ok("Fit check returns a score and verdict", "/ 100" in out and ("priority" in out.lower() or "worth" in out.lower()), out[:120])
                await pg.click("#fx-save"); await pg.wait_for_timeout(200)
                async with pg.expect_download() as d:
                    await pg.click("#fx-export")
                p3 = await (await d.value).path()
                txt = open(p3, encoding="utf-8").read()
                ok("Fit check export is in the external-facts format", txt.startswith("company,field,value,source,fetched_at"), txt[:80])
            if t == "health":
                n1 = await pg.eval_on_selector_all("#h-review tbody tr", "e => e.length")
                n2 = await pg.eval_on_selector_all("#h-dq tbody tr", "e => e.length")
                n3 = await pg.eval_on_selector_all("#h-pcov tbody tr", "e => e.length")
                ok("Data health shows identity review, exceptions and peer coverage", n1 > 0 and n2 > 0 and n3 >= 10, f"{n1}/{n2}/{n3}")
        ok("no JavaScript errors", not errs, errs[:3])
        await b.close()
    with open(os.path.join(OUT, "dq", "dashboard_tests.json"), "w") as f:
        json.dump(results, f, indent=1)
    fails = [r for r in results if r["result"] == "FAIL"]
    for r in results:
        print(r["result"], "-", r["test"], "|", r["detail"][:100])
    print(f"{len(results)} tests, {len(fails)} failed")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
