// Fill for days when none of the project rain gauges reported.
// Rain comes from NOAA daily summaries (GHCN-Daily, NCEI), nearest suitable gauge first, scaled to the
// USGS Flow and Rain Gauge (12118400) by the ratio of their totals on shared days, WY2004 to WY2016.
// From WY2017 on the USGS gauge reads well below its neighbours, so the earlier ratio is used.
// Morning readings (observation time before noon) are assigned to the day before, like CoCoRaHS on the other pages.
// NOAA's feed gives no observation time for CoCoRaHS gauges, so stations read in the morning are marked am:true.
window.RainFill=(()=>{
  const NCEI='https://www.ncei.noaa.gov/access/services/data/v1?dataset=daily-summaries&dataTypes=PRCP&format=json&units=standard&includeAttributes=true';
  const STATIONS=[
    {id:'USC00454486',name:'Landsburg (NOAA USC00454486)',short:'Landsburg',mi:2.5,scale:0.791},
    {id:'US1WAKG0070',name:'Auburn 8.2 SE (CoCoRaHS WA-KG-70)',short:'WA-KG-70',mi:7.3,scale:0.987,am:true},
    {id:'USC00456295',name:'Palmer 3 ESE (NOAA USC00456295)',short:'Palmer',mi:8.2,scale:0.552}];
  const addDays=(s,n)=>{const d=new Date(s+'T12:00:00Z');d.setUTCDate(d.getUTCDate()+n);return d.toISOString().slice(0,10)};
  // returns Map(day -> {v: scaled inches, raw: reported inches, src: station short name})
  async function load(s,e){
    const r=await fetch(`${NCEI}&stations=${STATIONS.map(x=>x.id).join(',')}&startDate=${s}&endDate=${addDays(e,1)}`);
    if(!r.ok)throw new Error(`NOAA returned ${r.status}.`);
    const rows=await r.json(),by={},am=new Set(STATIONS.filter(x=>x.am).map(x=>x.id));
    rows.forEach(x=>{const v=x.PRCP;if(v==null||v===''||isNaN(+v))return;
      const a=String(x.PRCP_ATTRIBUTES||'').split(','),q=a[1]||'',t=a[3]||'';if(q)return; // skip values that failed NOAA quality checks
      const day=(t?+t<1200:am.has(x.STATION))?addDays(x.DATE,-1):x.DATE;if(day<s||day>e)return;
      (by[x.STATION]||(by[x.STATION]=new Map())).set(day,+v)});
    const out=new Map();
    for(let d=s;d<=e;d=addDays(d,1)){const st=STATIONS.find(x=>by[x.id]&&by[x.id].has(d));
      if(st){const raw=by[st.id].get(d);out.set(d,{v:+(raw*st.scale).toFixed(3),raw,src:st.short})}}
    out.raw=by; // reported values by station id, before scaling
    return out;
  }
  const NOTE='Days when none of the gauges reported are filled from the NOAA Landsburg gauge (2.5 mi away), or Auburn 8.2 SE (CoCoRaHS WA-KG-70) or Palmer 3 ESE when Landsburg has no reading, scaled to the USGS Flow and Rain Gauge by the ratio of their totals from WY2004 to WY2016 (Landsburg × 0.79).';
  // Daily average of the project gauges, as on the Rainfall and Flow Analysis page: USGS 12118400, Landsburg x 0.791,
  // Ravensdale Weather (RAV_WS), CoCoRaHS WA-KG-298 and WA-KG-328 (morning readings to the day before), then the fill
  // on days with none. Returns Map(day -> inches). Relative paths assume a page in site/.
  async function dailyAverage(s,e){
    const API='https://api.waterdata.usgs.gov/ogcapi/v1/collections/daily/items';
    const COCO='https://data.cocorahs.org/export/exportreports.aspx?dtf=1&Format=CSV&ReportDateType=reportdate&TimesInGMT=False&ReportType=Daily';
    const pages=async url=>{let out=[];while(url){const r=await fetch(url);if(!r.ok)throw new Error('USGS returned '+r.status);const j=await r.json();out=out.concat(j.features||[]);const n=(j.links||[]).find(l=>l.rel==='next');url=n?n.href:null}return out};
    const mdy=x=>`${+x.slice(5,7)}/${+x.slice(8,10)}/${x.slice(0,4)}`;
    const coco=st=>fetch(`${COCO}&Station=${st}&StartDate=${mdy(s)}&EndDate=${mdy(addDays(e,1))}`).then(r=>r.ok?r.text():'').catch(()=>'');
    const [Pf,rav,c1,c2,F]=await Promise.all([pages(`${API}?monitoring_location_id=USGS-12118400&parameter_code=00045&statistic_id=00006&time=${s}/${e}&skipGeometry=true&properties=time,value&limit=50000&f=json`),
      fetch('data/rav_ws_daily.csv').then(r=>r.ok?r.text():'').catch(()=>''),coco('WA-KG-298'),coco('WA-KG-328'),load(s,e).catch(()=>null)]);
    const R=new Map(),add=(d,v)=>{if(d<s||d>e)return;(R.get(d)||R.set(d,[]).get(d)).push(v)};
    Pf.forEach(f=>{if(f.properties.value!=null)add(f.properties.time.slice(0,10),+f.properties.value)});
    const LS=F&&F.raw&&F.raw.USC00454486;if(LS)LS.forEach((v,d)=>add(d,+(v*STATIONS[0].scale).toFixed(3)));
    if(rav)rav.trim().split(/\r?\n/).slice(1).forEach(l=>{const c=l.split(',');if(c[1]!==''&&c[1]!=null&&!isNaN(+c[1]))add(c[0],+c[1])});
    [c1,c2].forEach(t=>{if(!t)return;const L=t.trim().split(/\r?\n/);const h=L.shift().split(',').map(x=>x.trim());const io=h.indexOf('ObservationDate'),ia=h.indexOf('TotalPrecipAmt');
      L.forEach(l=>{const c=l.split(',').map(x=>x.trim());let a=c[ia];if(a==='T')a='0';a=parseFloat(a);if(isNaN(a)||a<0)return;add(addDays(c[io],-1),a)})});
    const out=new Map();for(let d=s;d<=e;d=addDays(d,1)){const v=R.get(d),f=!v&&F&&F.get(d);if(v)out.set(d,v.reduce((a,b)=>a+b,0)/v.length);else if(f)out.set(d,f.v)}
    return out;
  }
  return {load,dailyAverage,STATIONS,NOTE};
})();
