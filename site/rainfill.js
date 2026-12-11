// Fill for days when none of the project rain gauges reported.
// Rain comes from NOAA daily summaries (GHCN-Daily, NCEI), nearest suitable gauge first, scaled to the
// USGS Flow and Rain Gauge (12118400) by the ratio of their totals on shared days, WY2004 to WY2016.
// From WY2017 on the USGS gauge reads well below its neighbours, so the earlier ratio is used.
// Morning readings (observation time before noon) are assigned to the day before, like CoCoRaHS on the other pages.
window.RainFill=(()=>{
  const NCEI='https://www.ncei.noaa.gov/access/services/data/v1?dataset=daily-summaries&dataTypes=PRCP&format=json&units=standard&includeAttributes=true';
  const STATIONS=[
    {id:'USC00454486',name:'Landsburg (NOAA USC00454486)',short:'Landsburg',mi:2.5,scale:0.791},
    {id:'US1WAKG0070',name:'Auburn 8.2 SE (CoCoRaHS WA-KG-70)',short:'WA-KG-70',mi:7.3,scale:0.987},
    {id:'USC00456295',name:'Palmer 3 ESE (NOAA USC00456295)',short:'Palmer',mi:8.2,scale:0.552}];
  const addDays=(s,n)=>{const d=new Date(s+'T12:00:00Z');d.setUTCDate(d.getUTCDate()+n);return d.toISOString().slice(0,10)};
  // returns Map(day -> {v: scaled inches, raw: reported inches, src: station short name})
  async function load(s,e){
    const r=await fetch(`${NCEI}&stations=${STATIONS.map(x=>x.id).join(',')}&startDate=${s}&endDate=${addDays(e,1)}`);
    if(!r.ok)throw new Error(`NOAA returned ${r.status}.`);
    const rows=await r.json(),by={};
    rows.forEach(x=>{const v=x.PRCP;if(v==null||v===''||isNaN(+v))return;
      const a=String(x.PRCP_ATTRIBUTES||'').split(','),q=a[1]||'',t=a[3]||'';if(q)return; // skip values that failed NOAA quality checks
      const day=t&&+t<1200?addDays(x.DATE,-1):x.DATE;if(day<s||day>e)return;
      (by[x.STATION]||(by[x.STATION]=new Map())).set(day,+v)});
    const out=new Map();
    for(let d=s;d<=e;d=addDays(d,1)){const st=STATIONS.find(x=>by[x.id]&&by[x.id].has(d));
      if(st){const raw=by[st.id].get(d);out.set(d,{v:+(raw*st.scale).toFixed(3),raw,src:st.short})}}
    out.raw=by; // reported values by station id, before scaling
    return out;
  }
  const NOTE='Days when none of the gauges reported are filled from the NOAA Landsburg gauge (2.5 mi away), or Auburn 8.2 SE (CoCoRaHS WA-KG-70) or Palmer 3 ESE when Landsburg has no reading, scaled to the USGS Flow and Rain Gauge by the ratio of their totals from WY2004 to WY2016 (Landsburg × 0.79).';
  return {load,STATIONS,NOTE};
})();
