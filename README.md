# Rock Creek flow and rainfall

A one-page web app that downloads daily (or 15-minute) streamflow and rainfall for a USGS gauge
from the [USGS Water Data API](https://api.waterdata.usgs.gov/) and shows them together, with a
water-year summary and CSV/Excel downloads. It is set up for **USGS 12118400, Rock Creek at
Highway 516 near Ravensdale, WA**, for the Ravens Corner floodplain study, but any USGS site
number works.

* `site/index.html` is the map (home page) and `site/flow.html` is the flow and rainfall app. `site/recharge.html` estimates groundwater recharge by water year from the four-gauge rainfall and plots annual runoff against recharge. It runs in the browser and calls the USGS API directly,
  so there is no server or build step. It also works opened straight from disk.
* `site/highflow.html` (Rainfall and Flow Analysis) has **New**, **Open**, **Save** and **Summary report** buttons, like the
  Kindred Hydro infiltration workbook. Save writes a `.rainflow.json` project file with the inputs, the data period and
  the results (summary and every storm). Open restores them and re-runs the analysis on data up to the saved date, so
  the results match; *Use the latest data* extends it to today. The summary report downloads as an HTML file with the
  inputs, results, both charts and the storm table. The current project is also kept in the browser automatically.
* `.github/workflows/pages.yml` publishes `site/` to GitHub Pages on every push to `main`.

## Publish on GitHub Pages

1. Make the repository public (Settings → General → Danger Zone → Change visibility),
   unless your plan allows Pages on private repositories.
2. Settings → Pages → *Build and deployment* → Source: **GitHub Actions**.
3. Re-run the *Publish to GitHub Pages* workflow (Actions tab), or push any change.

## Data notes

* Flow: parameter `00060`, daily mean (`00003`) or instantaneous 15-minute values.
* Rain: parameter `00045`, daily sum (`00006`) or 15-minute increments. The rain gauge record
  starts in WY 2004 and has long gaps, mostly 2021 to 2025.
* Days when none of the four project rain gauges reported (815 days since October 2003) are filled from NOAA
  Landsburg (USC00454486, 2.5 mi away) scaled by 0.791, or Auburn 8.2 SE (CoCoRaHS WA-KG-70) x 0.987 and
  Palmer 3 ESE x 0.552 when Landsburg has no reading (`site/rainfill.js`). WA-KG-70 is read about 7 AM,
  so each reading counts for the day before. Each scale is the ratio of USGS
  12118400 rain to that gauge on shared days, WY2004 to WY2016; the USGS gauge reads lower relative to
  Landsburg from WY2017 on.
* Values USGS has not yet approved are flagged *Provisional* in the downloads.
* An optional free USGS API key (pasted in the page, kept in that browser only) raises the
  anonymous rate limit.
