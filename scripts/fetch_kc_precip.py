"""Download daily precipitation for King County's Ravensdale Weather Station (RAV_WS).

King County's Hydrologic Information Center has no API and does not allow browser
requests from other sites, so this replays its Multi-Parameter Data form (the same way
the Snoqualmie flows site does) and writes site/data/rav_ws_daily.csv for the pages.

Columns: date, precip_in, flag  (E = estimate, W = warning, P = provisional, S = snow or ice)
"""
import csv, io, json, sys, time
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo
import requests
from bs4 import BeautifulSoup

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "site" / "data"
URL = "https://green2.kingcounty.gov/hydrology/DataDownload.aspx"
P = "ctl00$kcMasterPagePlaceHolder$"
SITE_ID, SITE_CODE = "2279", "RAV_WS"
TZ = ZoneInfo("America/Los_Angeles")


def req(s, method, **kw):
    for attempt in range(5):
        try:
            r = s.request(method, URL, timeout=120, **kw)
            if r.status_code >= 500: raise requests.HTTPError(f"HTTP {r.status_code}")
            r.raise_for_status(); return r
        except (requests.ConnectionError, requests.Timeout, requests.HTTPError) as e:
            if attempt == 4: raise
            print(f"  retry ({e})", flush=True); time.sleep(5 * 2 ** attempt)


def fields(html):
    soup = BeautifulSoup(html, "html.parser")
    form = next(f for f in soup.find_all("form") if (f.get("action") or "").endswith("DataDownload.aspx"))
    out = {}
    for el in form.find_all(["input", "select"]):
        n = el.get("name")
        if not n or el.get("type") in ("submit", "checkbox", "button", "image"): continue
        if el.name == "select":
            o = el.find("option", selected=True) or el.find("option"); out[n] = o.get("value") if o else ""
        else: out[n] = el.get("value", "")
    return soup, out


def main():
    s = requests.Session(); s.headers["User-Agent"] = "ravens-corner-site/1.0 (daily rainfall; github actions)"
    _, f = fields(req(s, "GET").text)
    f[P + "SiteDropDownList"] = SITE_ID; f["__EVENTTARGET"] = P + "SiteDropDownList"
    soup, f = fields(req(s, "POST", data=f).text)
    box = None
    for cb in soup.find_all("input", type="checkbox"):
        lab = soup.find("label", attrs={"for": cb.get("id")})
        if lab and "precipitation" in lab.get_text().lower(): box = cb.get("name")
    if not box: sys.exit("RAV_WS has no Precipitation parameter")
    f[box] = "on"; f["__EVENTTARGET"] = box
    _, f = fields(req(s, "POST", data=f).text)
    today = datetime.now(TZ).date()
    f.update({box: "on", "__EVENTTARGET": "", P + "IntervalDropDownList": "daily",
              P + "startDate": "2000-01-01", P + "endDate": today.isoformat(), P + "DownloadContinuousDataUI": "Download Data"})
    r = req(s, "POST", data=f)
    if "html" in r.headers.get("content-type", ""): sys.exit("King County returned a page instead of data")
    rows = []
    rd = csv.reader(io.StringIO(r.content.decode("cp1252", errors="replace"))); next(rd, None)
    for rec in rd:
        if len(rec) < 3 or rec[0].strip() != SITE_CODE or not rec[2].strip(): continue
        try:
            d = datetime.strptime(rec[1].strip().split(" ")[0], "%m/%d/%Y").date(); v = float(rec[2])
        except ValueError: continue
        rows.append((d.isoformat(), round(v, 3), (rec[3].strip() if len(rec) > 3 else "")))
    rows.sort()
    OUT.mkdir(parents=True, exist_ok=True)
    with open(OUT / "rav_ws_daily.csv", "w", newline="") as fh:
        w = csv.writer(fh); w.writerow(["date", "precip_in", "flag"]); w.writerows(rows)
    (OUT / "rav_ws_meta.json").write_text(json.dumps({"site": SITE_CODE, "name": "Ravensdale Weather Station",
        "lat": 47.35422, "lon": -121.98984, "first": rows[0][0] if rows else None, "last": rows[-1][0] if rows else None,
        "days": len(rows), "downloaded": datetime.now(TZ).isoformat(timespec="minutes")}))
    print(f"RAV_WS: {len(rows)} days, {rows[0][0] if rows else '-'} to {rows[-1][0] if rows else '-'}")


if __name__ == "__main__":
    main()
