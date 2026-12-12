// Start every numeric horizontal axis on a labelled tick, so the left end of the scale shows its value
// (otherwise the y-axis 0 sits alone in the corner and reads like the start of the horizontal scale).
(function(){
  if(!window.Plotly)return;
  function snap(el){
    const fl=el&&el._fullLayout;if(!fl||el._axSnap)return;const up={};
    Object.keys(fl).filter(k=>/^xaxis\d*$/.test(k)).forEach(k=>{
      const ax=fl[k];if(ax.type!=='linear'||!ax.range)return;
      const d=+ax.dtick,t0=+ax.tick0||0;if(!(d>0))return;
      const a=Math.min(ax.range[0],ax.range[1]),lo=t0+Math.floor((a-t0)/d+1e-9)*d;
      if(a-lo>1e-6*d){up[k+'.range']=[lo,Math.max(ax.range[0],ax.range[1])];up[k+'.dtick']=d;up[k+'.tick0']=t0}
    });
    if(Object.keys(up).length){el._axSnap=true;Plotly.relayout(el,up).finally(()=>{el._axSnap=false})}
  }
  const wrap=f=>function(gd,...a){const el=typeof gd==='string'?document.getElementById(gd):gd;
    return Promise.resolve(f.call(Plotly,gd,...a)).then(r=>{try{snap(el)}catch(e){}return r})};
  Plotly.newPlot=wrap(Plotly.newPlot);Plotly.react=wrap(Plotly.react);
})();
