// Clark Springs (City of Kent) diversion from the Rock Creek basin, just above the USGS gauge.
// Calendar-year values: known (Kent Water System Plan 2019, Table 4-4), documented average or estimated.
// Water year N = 75% of calendar year N + 25% of calendar year N-1.
window.ClarkDiv=(function(){
const AF=3.06889,CFS=724;
const KNOWN={2011:1375.9,2012:1340.8,2013:1297.8,2014:1347.3,2015:1188.3,2016:1146.2};
const f0=v=>Math.round(v).toLocaleString();
const kAvg=Object.values(KNOWN).reduce((a,b)=>a+b,0)/6*AF;
const thisYear=new Date().getFullYear();
const C=[];for(let y=1955;y<=thisYear+1;y++){const Y=C;
  if(KNOWN[y])Y.push({y,af:KNOWN[y]*AF,mg:KNOWN[y],cat:'known',lo:null,hi:null,how:'Kent Water System Plan (2019), Table 4-4'});
  else if(y<1966)Y.push({y,af:0.25*CFS,cat:'est',lo:0,hi:0.5*CFS,how:'0 to 0.5 cfs before 1966 (NOAA Fisheries); midpoint used'});
  else if(y<1986)Y.push({y,af:6.2*CFS,cat:'est',lo:4.9*CFS,hi:7.6*CFS,how:'Assumed equal to the 1986 to 1997 average'});
  else if(y<=1997)Y.push({y,af:6.2*CFS,cat:'doc',lo:4.9*CFS,hi:7.6*CFS,how:'1986 to 1997 average, 6.2 cfs (range 4.9 to 7.6 cfs), NOAA Fisheries'});
  else if(y<2011)Y.push({y,af:Math.min(6.2*CFS,4950),cat:'est',lo:4.9*CFS,hi:4950,how:'1986 to 1997 average, within the 4,950 acre-ft a year limit'});
  else Y.push({y,af:kAvg,cat:'est',lo:Math.min(...Object.values(KNOWN))*AF,hi:4950,how:'2011 to 2016 average'});
}
// water year N = 75% of calendar year N (Jan to Sep) + 25% of calendar year N-1 (Oct to Dec)
const RANK={known:0,doc:1,est:2};
const Y=[];for(let i=1;i<C.length;i++){const a=C[i],b=C[i-1],lo=o=>o.lo==null?o.af:o.lo,hi=o=>o.hi==null?o.af:o.hi;
  const cat=RANK[a.cat]>=RANK[b.cat]?a.cat:b.cat;
  Y.push({y:a.y,af:.75*a.af+.25*b.af,cat,lo:cat==='known'?null:.75*lo(a)+.25*lo(b),hi:cat==='known'?null:.75*hi(a)+.25*hi(b),cy:a,cp:b,
    how:`75% of ${a.y} (${f0(a.af)}) + 25% of ${b.y} (${f0(b.af)})`})}

const BY=new Map(Y.map(o=>[o.y,o]));
// acre-ft diverted in water year wy (null before WY1956)
const wy=w=>{const o=BY.get(w);return o?o.af:null};
// average cfs added in a given month (equal split of the water-year volume over 12 months); m is 1..12, calendar year y
const monthCfs=(y,m)=>{const w=m>=10?y+1:y,v=wy(w);if(v==null)return 0;const days=new Date(Date.UTC(y,m,0)).getUTCDate();return v/12/1.98347/days};
return {AF,CFS,KNOWN,C,Y,wy,monthCfs};
})();
