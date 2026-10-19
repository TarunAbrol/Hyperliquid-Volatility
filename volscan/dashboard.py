"""Render the live scan table to a self-contained, auto-refreshing HTML page.

The page embeds all data (table + history series), so it can be opened directly from disk
(dashboard/index.html) or served with `python -m http.server` from the dashboard folder.
Every grid cell carries a sparkline of its stop distance history and opens a full chart on click.
"""
import html
import json
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

from . import mtf as mtf_mod
from .config import (BREAKEVEN_WR, BREAKEVEN_WR_MAKER, MTF_TFS, NOTIONAL_USD, REWARD_RISK, STOP_PCT,
                     TARGET_PCT, TIMEFRAMES)

ROOT = Path(__file__).resolve().parent.parent
OUT_DIR = ROOT / "dashboard"

BAND_COLOR = {
    "TOO_HOT": "#7f1d1d",
    "TIGHT": "#9a3412",
    "SWEET": "#166534",
    "SLOW": "#1e3a8a",
    "DEAD": "#374151",
    "NA": "#111827",
}

CSS = """
:root{--bg:#0b0f17;--panel:#111827;--line:#1f2937;--text:#e5e7eb;--muted:#9ca3af;--accent:#22c55e;--ink:#f3f4f6}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--text);font:14px/1.45 system-ui,Segoe UI,Roboto,sans-serif}
header{display:flex;flex-wrap:wrap;gap:12px 24px;align-items:baseline;padding:16px 20px;border-bottom:1px solid var(--line)}
h1{font-size:18px;margin:0}.muted{color:var(--muted)}
main{display:grid;grid-template-columns:minmax(0,1fr) 360px;gap:16px;padding:16px 20px}
@media(max-width:1000px){main{grid-template-columns:1fr}}
.panel{background:var(--panel);border:1px solid var(--line);border-radius:10px;padding:14px 16px}
.panel h2{font-size:14px;margin:0 0 10px;text-transform:uppercase;letter-spacing:.06em;color:var(--muted)}
table{border-collapse:separate;border-spacing:3px;width:100%}
th{font-weight:600;color:var(--muted);font-size:12px;padding:4px 6px;text-align:center}
td{padding:5px 6px 3px;text-align:center;border-radius:6px;font-variant-numeric:tabular-nums;min-width:62px}
td.cell{cursor:pointer}td.cell:hover{filter:brightness(1.25)}
td.coin{text-align:left;font-weight:600;background:transparent}
td.home{outline:2px solid #fbbf24;outline-offset:-2px}
td .sub{display:block;font-size:11px;opacity:.75}
td svg.spark{display:block;margin:3px auto 0;width:64px;height:16px}
.legend span{display:inline-block;padding:2px 8px;border-radius:5px;margin:0 6px 6px 0;font-size:12px}
.list td{text-align:left;background:transparent;padding:3px 6px;min-width:0}
.alert{font-size:12px;border-bottom:1px solid var(--line);padding:5px 0;color:var(--muted)}
.overall{display:grid;grid-template-columns:repeat(auto-fit,minmax(180px,1fr));gap:10px}
.overall .mini{background:#0d1320;border:1px solid var(--line);border-radius:8px;padding:8px 10px 4px}
.overall .mini .lbl{font-size:12px;color:var(--muted);display:flex;justify-content:space-between}
.overall .mini svg{width:100%;height:70px;display:block}
#modal{position:fixed;inset:0;background:rgba(0,0,0,.65);display:none;align-items:center;justify-content:center;z-index:10}
#modal.open{display:flex}
#modal .box{background:var(--panel);border:1px solid var(--line);border-radius:12px;padding:16px 18px;width:min(900px,96vw);max-height:94vh;overflow:auto}
#modal h3{margin:0 0 4px;font-size:16px}#modal .stats{font-size:12px;color:var(--muted);margin-bottom:10px}
#modal .stats b{color:var(--text)}
#modal svg{width:100%;height:260px;display:block}#modal svg.small{height:150px}
#modal .ct{font-size:12px;color:var(--muted);margin:10px 0 2px}
#modal .close{float:right;cursor:pointer;color:var(--muted);font-size:20px;line-height:1}
.tip{position:absolute;pointer-events:none;background:#000c;color:#fff;font-size:12px;padding:4px 7px;border-radius:5px;display:none;white-space:nowrap}
.notice{margin:12px 20px 0;padding:10px 14px;border:1px solid #b45309;background:#422006;color:#fde68a;border-radius:8px;font-size:13px}
.mtf-ctl{display:flex;flex-wrap:wrap;gap:6px;align-items:center;margin-bottom:8px}
.mtf-row{display:grid;grid-template-columns:170px minmax(0,1fr);gap:10px;align-items:center;margin-top:6px}
@media(max-width:700px){.mtf-row{grid-template-columns:1fr}}
.mtf-meta{font-size:12px;line-height:1.6;color:var(--muted)}.mtf-meta b{color:var(--text)}.mtf-meta .tfname{display:block;font-size:14px;font-weight:600;color:var(--text)}
svg.mtf{width:100%;height:120px;display:block;cursor:grab;background:#0d1320;border:1px solid var(--line);border-radius:8px;touch-action:pan-y}
.btn.on{background:#374151;border-color:#6b7280}
.btn{background:#1f2937;color:var(--text);border:1px solid #374151;border-radius:6px;padding:4px 10px;font-size:12px;cursor:pointer}
.btn:hover{background:#374151}
#ov{position:fixed;inset:0;background:rgba(5,8,14,.78);display:none;align-items:center;justify-content:center;z-index:20}
.ovbox{background:var(--panel);border:1px solid var(--line);border-radius:12px;padding:18px 22px;width:min(460px,92vw);text-align:center}
.ovtrack{height:8px;background:#1f2937;border-radius:4px;margin-top:12px;overflow:hidden}
#ovbar{height:100%;width:0;background:var(--accent);transition:width .4s}
"""

JS = r"""
(function(){
const S = JSON.parse(document.getElementById('series-data').textContent);
const BANDS = [[0,1.5,'#7f1d1d','TOO_HOT'],[1.5,2.5,'#9a3412','TIGHT'],[2.5,6,'#166534','SWEET'],[6,12,'#1e3a8a','SLOW'],[12,1e9,'#374151','DEAD']];
const fmtT = ms => { const d=new Date(ms); return d.toISOString().slice(5,16).replace('T',' '); };
const NS='http://www.w3.org/2000/svg';
function el(n,a){const e=document.createElementNS(NS,n);for(const k in a)e.setAttribute(k,a[k]);return e;}

// Generic single-series line chart. opts: {ylog, bands, ref, yticks, fmt}
function chart(svg, t, y, opts){
  while(svg.firstChild) svg.removeChild(svg.firstChild);
  const W=svg.clientWidth||800, H=svg.clientHeight||260, L=44, R=56, T=10, B=24;
  const pts = t.map((tt,i)=>[tt,y[i]]).filter(p=>p[1]!=null && isFinite(p[1]));
  if(!pts.length) return;
  const xs=pts.map(p=>p[0]), ys=pts.map(p=>p[1]);
  const x0=Math.min(...xs), x1=Math.max(...xs);
  let lo=Math.min(...ys), hi=Math.max(...ys);
  if(opts.ylog){ lo=Math.max(0.2,lo*0.8); hi=hi*1.25; } else { const pad=(hi-lo)*0.15||0.1; lo=Math.max(0,lo-pad); hi=hi+pad; }
  if(opts.ref!=null){ lo=Math.min(lo,opts.ref*0.9); hi=Math.max(hi,opts.ref*1.1); }
  const sx = v => L + (v-x0)/((x1-x0)||1)*(W-L-R);
  const sy = v => { const f=opts.ylog?(Math.log(v)-Math.log(lo))/(Math.log(hi)-Math.log(lo)):(v-lo)/(hi-lo); return T+(1-f)*(H-T-B); };
  if(opts.bands){ for(const [a,b,c] of BANDS){ const ya=sy(Math.max(a,lo)), yb=sy(Math.min(b,hi)); if(yb<ya) svg.appendChild(el('rect',{x:L,y:yb,width:W-L-R,height:ya-yb,fill:c,opacity:.28})); } }
  const mini = W < 420;
  const ticks = mini ? [] : (opts.yticks || []);
  for(const v of ticks){ if(v<lo||v>hi) continue; const yy=sy(v);
    svg.appendChild(el('line',{x1:L,x2:W-R,y1:yy,y2:yy,stroke:'#374151','stroke-width':1,'stroke-dasharray':'2 3'}));
    const tx=el('text',{x:L-6,y:yy+4,'text-anchor':'end',fill:'#9ca3af','font-size':'11'}); tx.textContent=opts.fmt?opts.fmt(v):v; svg.appendChild(tx); }
  if(opts.ref!=null){ const yy=sy(opts.ref); svg.appendChild(el('line',{x1:L,x2:W-R,y1:yy,y2:yy,stroke:'#fbbf24','stroke-width':1.5,'stroke-dasharray':'4 3'}));
    if(mini){ const tx=el('text',{x:L-6,y:yy+4,'text-anchor':'end',fill:'#9ca3af','font-size':'11'}); tx.textContent=opts.fmt?opts.fmt(opts.ref):opts.ref; svg.appendChild(tx); } }
  const n=mini?1:4; for(let i=0;i<=n;i++){ const v=x0+(x1-x0)*i/n; const tx=el('text',{x:sx(v),y:H-6,'text-anchor':i==0?'start':i==n?'end':'middle',fill:'#9ca3af','font-size':'11'}); tx.textContent=fmtT(v); svg.appendChild(tx); }
  const d=pts.map((p,i)=>(i?'L':'M')+sx(p[0]).toFixed(1)+' '+sy(p[1]).toFixed(1)).join(' ');
  svg.appendChild(el('path',{d,fill:'none',stroke:'#e5e7eb','stroke-width':2,'stroke-linejoin':'round'}));
  const last=pts[pts.length-1];
  svg.appendChild(el('circle',{cx:sx(last[0]),cy:sy(last[1]),r:4,fill:'#e5e7eb',stroke:'#111827','stroke-width':2}));
  const lt=el('text',{x:sx(last[0])+8,y:sy(last[1])+4,fill:'#f3f4f6','font-size':'12','font-weight':'600'}); lt.textContent=(opts.fmt?opts.fmt(last[1]):last[1]); svg.appendChild(lt);
  // hover crosshair + tooltip
  const cross=el('line',{x1:0,x2:0,y1:T,y2:H-B,stroke:'#9ca3af','stroke-width':1,opacity:0}); svg.appendChild(cross);
  const dot=el('circle',{r:4,fill:'#fbbf24',opacity:0}); svg.appendChild(dot);
  const tip=document.getElementById('tip');
  svg.onmousemove=e=>{ const r=svg.getBoundingClientRect(); const mx=e.clientX-r.left; let bi=0,bd=1e18;
    pts.forEach((p,i)=>{const d=Math.abs(sx(p[0])-mx); if(d<bd){bd=d;bi=i;}}); const p=pts[bi];
    cross.setAttribute('x1',sx(p[0])); cross.setAttribute('x2',sx(p[0])); cross.setAttribute('opacity',.8);
    dot.setAttribute('cx',sx(p[0])); dot.setAttribute('cy',sy(p[1])); dot.setAttribute('opacity',1);
    tip.style.display='block'; tip.style.left=(e.pageX+12)+'px'; tip.style.top=(e.pageY-28)+'px';
    tip.textContent=fmtT(p[0])+'  '+(opts.fmt?opts.fmt(p[1]):p[1])+(opts.unit||''); };
  svg.onmouseleave=()=>{cross.setAttribute('opacity',0);dot.setAttribute('opacity',0);tip.style.display='none';};
}
const bandOf = k => (BANDS.find(b=>k>=b[0]&&k<b[1])||BANDS[4])[3];
function openCell(key){
  const s=S[key]; if(!s) return; const [coin,tf]=key.split('|');
  const m=document.getElementById('modal'); m.classList.add('open');
  const kNow=s.k[s.k.length-1], rNow=s.r[s.r.length-1];
  document.getElementById('m-title').textContent=coin+' '+tf+'  ·  stop distance history';
  const STOP=+document.body.dataset.stop||1.5;
  document.getElementById('m-stats').innerHTML='now <b>'+kNow.toFixed(1)+' ATR</b> ('+bandOf(kNow)+')  ·  ATR now <b>'+(STOP/kNow).toFixed(2)+'%</b>  ·  normal ATR <b>'+s.med.toFixed(2)+'%</b>  ·  volatility vs normal <b>'+rNow.toFixed(2)+'x</b>  ·  window '+fmtT(s.t[0])+' → '+fmtT(s.t[s.t.length-1])+' UTC';
  requestAnimationFrame(()=>{
    chart(document.getElementById('m-k'), s.t, s.k, {ylog:true,bands:true,yticks:[0.5,1,1.5,2.5,4,6,12,20,40],fmt:v=>(+v).toFixed(1),unit:' ATR'});
    chart(document.getElementById('m-r'), s.t, s.r, {ylog:false,ref:1,yticks:[0.5,1,1.5,2,3],fmt:v=>(+v).toFixed(2),unit:'x normal'});
  });
}
function closeModal(){document.getElementById('modal').classList.remove('open');}
window.openCell=openCell; window.closeModal=closeModal;
document.addEventListener('keydown',e=>{if(e.key==='Escape')closeModal();});
document.querySelectorAll('td.cell').forEach(td=>td.addEventListener('click',()=>openCell(td.dataset.key)));
document.getElementById('modal').addEventListener('click',e=>{if(e.target.id==='modal')closeModal();});
// overall volatility: median across coins of ATR-vs-normal, per timeframe
(function(){
  const byTf={};
  for(const key in S){ const tf=key.split('|')[1]; (byTf[tf]=byTf[tf]||[]).push(S[key]); }
  for(const tf in byTf){
    const svg=document.getElementById('ov-'+tf); if(!svg) continue;
    const acc={}; for(const s of byTf[tf]) s.t.forEach((t,i)=>{ if(s.r[i]!=null)(acc[t]=acc[t]||[]).push(s.r[i]); });
    const ts=Object.keys(acc).map(Number).sort((a,b)=>a-b);
    const med=ts.map(t=>{const a=acc[t].slice().sort((x,y)=>x-y); return a[Math.floor(a.length/2)];});
    requestAnimationFrame(()=>chart(svg, ts, med, {ylog:false,ref:1,yticks:[0.5,1,1.5,2],fmt:v=>(+v).toFixed(2),unit:'x normal'}));
    const lbl=document.getElementById('ovv-'+tf); if(lbl&&med.length) lbl.textContent=med[med.length-1].toFixed(2)+'x';
  }
})();
})();
"""


MTF_JS = r"""
(function(){
const el=document.getElementById('mtf-data'); if(!el) return;
let M=null; try{ M=JSON.parse(el.textContent||'null'); }catch(e){ return; } if(!M||!M.tfs) return;
const ORDER=['15m','1h','4h','1d','1w'];
const ZC={TOO_HOT:'#7f1d1d',TIGHT:'#9a3412',SWEET:'#166534',SLOW:'#1e3a8a',DEAD:'#374151'};
const DAY=86400000, DEF={'15m':7*DAY,'1h':30*DAY,'4h':120*DAY,'1d':365*DAY,'1w':Infinity};
const NS='http://www.w3.org/2000/svg'; const mk=(n,a)=>{const e=document.createElementNS(NS,n);for(const k in a)e.setAttribute(k,a[k]);return e;};
const fmtD=ms=>new Date(ms).toISOString().slice(0,10), fmtDT=ms=>new Date(ms).toISOString().slice(0,16).replace('T',' ');
const bandOf=a=>{for(const z of M.zones){ if(a>=z.lo && (z.hi==null||a<z.hi)) return z.name;} return 'NA';};
const tip=document.getElementById('tip'); const charts=[]; const L=46,R=14,T=8,B=20;
for(const tf of ORDER){ const d=M.tfs[tf], svg=document.getElementById('mtf-'+tf); if(!d||!svg) continue;
  const t=d.t.map(o=>d.t0+o*d.step), v=d.atr, s=v.slice().sort((a,b)=>a-b), med=s[Math.floor(s.length/2)];
  const full=t[t.length-1]-t[0]+d.step;
  const c={tf,t,v,med,svg,step:d.step,full,start0:t[0],end:t[t.length-1]+d.step,span:Math.min(DEF[tf],full)};
  charts.push(c);
  const now=v[v.length-1], meta=document.getElementById('mtf-now-'+tf);
  if(meta) meta.innerHTML='ATR <b>'+now.toFixed(2)+'%</b><br>stop = <b>'+(M.stop_pct/now).toFixed(1)+' ATR</b> <span class="pill" style="background:'+ZC[bandOf(now)]+'">'+bandOf(now)+'</span><br><b>'+(now/med).toFixed(2)+'x</b> its median';
  wire(c); draw(c);
}
function niceStep(raw){ const p=Math.pow(10,Math.floor(Math.log10(raw))); const m=raw/p; return (m<1.5?1:m<3.5?2:m<7.5?5:10)*p; }
function lowerBound(arr,x){ let lo=0,hi=arr.length; while(lo<hi){ const m=(lo+hi)>>1; if(arr[m]<x) lo=m+1; else hi=m; } return lo; }
function draw(c){ const svg=c.svg; while(svg.firstChild) svg.removeChild(svg.firstChild);
  const W=svg.clientWidth||900, H=svg.clientHeight||120, x0=c.end-c.span, x1=c.end;
  const i0=Math.max(0,lowerBound(c.t,x0)-1), i1=Math.min(c.t.length,lowerBound(c.t,x1)+1);
  const ti=c.t.slice(i0,i1), vi=c.v.slice(i0,i1);
  if(!vi.length){ const tx=mk('text',{x:W/2,y:H/2,'text-anchor':'middle',fill:'#9ca3af','font-size':'12'}); tx.textContent='no data in this range'; svg.appendChild(tx); c.scale=null; return; }
  let vmax=0; for(const y of vi) if(y>vmax) vmax=y; const hi=Math.max(vmax,c.med*1.05)*1.12, lo=0;
  const sx=x=>L+(x-x0)/(x1-x0)*(W-L-R), sy=y=>T+(1-(y-lo)/(hi-lo))*(H-T-B);
  for(const z of M.zones){ const zl=Math.max(z.lo,lo), zh=Math.min(z.hi==null?hi:z.hi,hi); if(zh<=zl) continue; svg.appendChild(mk('rect',{x:L,y:sy(zh),width:W-L-R,height:sy(zl)-sy(zh),fill:ZC[z.name],opacity:.26})); }
  const st=niceStep(hi/3); for(let yv=st; yv<hi; yv+=st){ const yy=sy(yv); svg.appendChild(mk('line',{x1:L,x2:W-R,y1:yy,y2:yy,stroke:'#374151','stroke-dasharray':'2 3'})); const tx=mk('text',{x:L-6,y:yy+4,'text-anchor':'end',fill:'#9ca3af','font-size':'11'}); tx.textContent=yv.toFixed(yv<1?2:1)+'%'; svg.appendChild(tx); }
  const ym=sy(c.med); svg.appendChild(mk('line',{x1:L,x2:W-R,y1:ym,y2:ym,stroke:'#fbbf24','stroke-width':1.2,'stroke-dasharray':'4 3'}));
  const n=Math.min(6,Math.max(2,Math.floor((W-L-R)/150))); for(let i=0;i<=n;i++){ const xv=x0+(x1-x0)*i/n; const tx=mk('text',{x:sx(xv),y:H-5,'text-anchor':i==0?'start':i==n?'end':'middle',fill:'#9ca3af','font-size':'11'}); tx.textContent=(c.span<=3*DAY?fmtDT(xv):fmtD(xv)); svg.appendChild(tx); }
  let d=''; for(let i=0;i<ti.length;i++){ const X=Math.min(W-R,Math.max(L,sx(ti[i]))); d+=(i?'L':'M')+X.toFixed(1)+' '+sy(vi[i]).toFixed(1)+' '; }
  svg.appendChild(mk('path',{d,fill:'none',stroke:'#e5e7eb','stroke-width':1.5,'stroke-linejoin':'round'}));
  const li=c.t.length-1; if(c.t[li]>=x0&&c.t[li]<=x1) svg.appendChild(mk('circle',{cx:sx(c.t[li]),cy:sy(c.v[li]),r:3.5,fill:'#e5e7eb'}));
  c.scale={sx,sy,i0,i1}; c.cross=mk('line',{x1:0,x2:0,y1:T,y2:H-B,stroke:'#9ca3af',opacity:0}); svg.appendChild(c.cross);
  c.dot=mk('circle',{r:4,fill:'#fbbf24',opacity:0}); svg.appendChild(c.dot);
}
function clampEnd(c,end){ const maxEnd=c.t[c.t.length-1]+c.step, minEnd=c.start0+Math.min(c.span,c.full); return Math.max(minEnd,Math.min(maxEnd,end)); }
function wire(c){ const svg=c.svg; let drag=null, moved=false;
  svg.addEventListener('mousedown',e=>{ drag={x:e.clientX,end:c.end}; moved=false; svg.style.cursor='grabbing'; e.preventDefault(); });
  window.addEventListener('mousemove',e=>{ if(!drag) return; const W=svg.clientWidth||900; const dx=e.clientX-drag.x; if(Math.abs(dx)>2) moved=true; c.end=clampEnd(c,drag.end-dx/(W-L-R)*c.span); draw(c); });
  window.addEventListener('mouseup',()=>{ if(drag){ drag=null; svg.style.cursor='grab'; } });
  svg.addEventListener('wheel',e=>{ e.preventDefault(); const r=svg.getBoundingClientRect(); const fx=Math.min(1,Math.max(0,(e.clientX-r.left-L)/(r.width-L-R))); const tcur=c.end-c.span+fx*c.span; const f=e.deltaY>0?1.25:0.8; c.span=Math.max(c.step*30,Math.min(c.full,c.span*f)); c.end=clampEnd(c,tcur+(1-fx)*c.span); draw(c); },{passive:false});
  svg.addEventListener('dblclick',()=>{ c.span=Math.min(DEF[c.tf],c.full); c.end=c.t[c.t.length-1]+c.step; draw(c); });
  svg.addEventListener('mousemove',e=>{ if(drag||!c.scale) return; const r=svg.getBoundingClientRect(); const mx=e.clientX-r.left; let bi=-1,bd=1e18; for(let i=c.scale.i0;i<c.scale.i1;i++){ const dd=Math.abs(c.scale.sx(c.t[i])-mx); if(dd<bd){bd=dd;bi=i;} } if(bi<0) return;
    const X=c.scale.sx(c.t[bi]),Y=c.scale.sy(c.v[bi]); c.cross.setAttribute('x1',X);c.cross.setAttribute('x2',X);c.cross.setAttribute('opacity',.8); c.dot.setAttribute('cx',X);c.dot.setAttribute('cy',Y);c.dot.setAttribute('opacity',1);
    tip.style.display='block'; tip.style.left=(e.pageX+12)+'px'; tip.style.top=(e.pageY-30)+'px'; tip.textContent=fmtDT(c.t[bi])+'  ATR '+c.v[bi].toFixed(2)+'%  ·  stop = '+(M.stop_pct/c.v[bi]).toFixed(1)+' ATR  ·  '+bandOf(c.v[bi]); });
  svg.addEventListener('mouseleave',()=>{ if(c.cross){ c.cross.setAttribute('opacity',0); c.dot.setAttribute('opacity',0);} tip.style.display='none'; });
  let t0=null; svg.addEventListener('touchstart',e=>{ t0={x:e.touches[0].clientX,end:c.end}; },{passive:true});
  svg.addEventListener('touchmove',e=>{ if(!t0) return; const W=svg.clientWidth||900; c.end=clampEnd(c,t0.end-(e.touches[0].clientX-t0.x)/(W-L-R)*c.span); draw(c); },{passive:true});
  svg.addEventListener('touchend',()=>{ t0=null; });
}
document.querySelectorAll('[data-mtf-span]').forEach(b=>b.addEventListener('click',()=>{ const s=b.dataset.mtfSpan; for(const c of charts){ c.span=(s==='all')?c.full:Math.min(c.full,(+s)*DAY); c.end=c.t[c.t.length-1]+c.step; draw(c); } document.querySelectorAll('[data-mtf-span]').forEach(x=>x.classList.toggle('on',x===b)); }));
window.addEventListener('resize',()=>charts.forEach(draw));
})();
"""


def _mtf_panel(m: dict | None) -> str:
    if not m or not m.get("tfs"):
        return ""
    labels = m.get("labels", {})
    rows = "".join(
        f"<div class='mtf-row'><div class='mtf-meta'><span class='tfname'>{labels.get(tf, tf)}</span>"
        f"<span id='mtf-now-{tf}'></span></div><svg id='mtf-{tf}' class='mtf'></svg></div>"
        for tf, _ in MTF_TFS if tf in m["tfs"]
    )
    buttons = "".join(
        f"<button class='btn' data-mtf-span='{s}'>{l}</button>"
        for s, l in [("7", "1w"), ("30", "1m"), ("90", "3m"), ("180", "6m"), ("365", "1y"), ("1095", "3y"), ("all", "all")]
    )
    updated = (m.get("updated") or "")[:16].replace("T", " ")
    return (f"<section class='panel'><h2>{html.escape(str(m.get('coin', '')))} volatility by timeframe, ATR as % of price</h2>"
            f"<div class='mtf-ctl'>{buttons}<span class='muted' style='font-size:12px;margin-left:6px'>drag to scroll back in time · "
            f"wheel to zoom · double-click to reset · shaded = how a {m.get('stop_pct', STOP_PCT)}% stop fits that timeframe "
            f"(green = SWEET) · dashed = median of the full history · data to {updated} UTC</span></div>{rows}</section>")


def _spark(s: dict | None) -> str:
    """Tiny inline SVG line of stop_in_atr with the SWEET zone shaded. Linear y, clipped at 12."""
    if not s or len(s.get("k", [])) < 2:
        return ""
    ks = [min(12.0, max(0.0, k)) for k in s["k"]]
    W, H = 64, 16
    n = len(ks)
    hi = max(8.0, max(ks))
    pts = " ".join(f"{i / (n - 1) * W:.1f},{H - k / hi * (H - 1):.1f}" for i, k in enumerate(ks))
    y_sweet_top = H - 6 / hi * (H - 1)
    y_sweet_bot = H - 2.5 / hi * (H - 1)
    return (f'<svg class="spark" viewBox="0 0 {W} {H}" preserveAspectRatio="none">'
            f'<rect x="0" y="{y_sweet_top:.1f}" width="{W}" height="{y_sweet_bot - y_sweet_top:.1f}" fill="#22c55e" opacity=".22"/>'
            f'<polyline points="{pts}" fill="none" stroke="#e5e7eb" stroke-width="1.3" vector-effect="non-scaling-stroke"/></svg>')


def _cell(row: pd.Series | None, s: dict | None) -> str:
    if row is None or pd.isna(row.get("stop_in_atr", float("nan"))):
        return '<td style="background:#111827" class="muted">–</td>'
    band = row["band"]
    classes = "cell" + (" home" if row.get("is_home", False) else "")
    star = " ★" if row.get("tradeable", False) else ""
    stale = bool(row.get("stale", False))
    dim = "opacity:.4;" if stale else ""
    title = (f"{row['coin']} {row['tf']}: {band}{' (STALE, from last full scan)' if stale else ''}\n"
             f"ATR now {row['atr_pct_now']:.2f}% ({row['atr_ratio_now_vs_med']:.2f}x median)\n"
             f"bars with range>={STOP_PCT}%: {row['bar_range_ge_stop_pct']:.0f}%\n"
             f"hunt rate {row['hunt_rate_pct']:.0f}%  trend win {row['trend_win_pct']:.0f}%\n"
             f"median bars to resolve {row['ft_med_bars']:.0f}\n"
             f"history in SWEET {row['sweet_hist_pct']:.0f}%\nclick for history chart")
    return (f'<td class="{classes}" data-key="{row["coin"]}|{row["tf"]}" '
            f'style="{dim}background:{BAND_COLOR.get(band, "#111827")}" '
            f'title="{html.escape(title)}">{row["stop_in_atr"]:.1f}{star}'
            f'<span class="sub">{row["atr_ratio_now_vs_med"]:.2f}x</span>{_spark(s)}</td>')


HOSTED_JS = r"""
(function(){
const UPDATED = Date.parse(document.body.dataset.updated || '') || 0;
const N_CHUNKS = +document.body.dataset.chunks, STALE_S = +document.body.dataset.stale;
let refreshing = false;
function ageLabel(){ const el=document.getElementById('age'); if(!el) return;
  if(!UPDATED){ el.textContent='no live data yet'; return; }
  const m=Math.floor((Date.now()-UPDATED)/60000); el.textContent='updated '+(m<1?'just now':m+' min ago'); }
async function refreshNow(){
  if(refreshing) return; refreshing=true;
  const ov=document.getElementById('ov'), bar=document.getElementById('ovbar'), msg=document.getElementById('ovmsg');
  ov.style.display='flex';
  try{
    for(let i=0;i<N_CHUNKS;i++){
      msg.textContent='Fetching live candles from Hyperliquid… chunk '+(i+1)+' of '+N_CHUNKS;
      bar.style.width=Math.round(i/N_CHUNKS*100)+'%';
      const r=await fetch('/api/refresh?chunk='+i,{cache:'no-store'}); const j=await r.json();
      if(j.error){ msg.textContent='Refresh failed: '+j.error; bar.style.background='#ef4444'; refreshing=false; document.getElementById('ovclose').style.display='inline-block'; return; }
      if(j.done){ bar.style.width='100%'; document.open(); document.write(j.html); document.close(); return; }
    }
  }catch(e){ msg.textContent='Refresh failed: '+e; refreshing=false; document.getElementById('ovclose').style.display='inline-block'; }
}
function closeOverlay(){ const ov=document.getElementById('ov'); ov.style.display='none'; document.getElementById('ovbar').style.width='0'; document.getElementById('ovbar').style.background=''; document.getElementById('ovclose').style.display='none'; }
window.closeOverlay=closeOverlay;
ageLabel(); setInterval(ageLabel, 30000);
const AUTO = document.body.dataset.auto !== '0';
if(AUTO && (!UPDATED || Date.now()-UPDATED > STALE_S*1000)) refreshNow();
if(AUTO) setInterval(()=>{ if(Date.now()-UPDATED > STALE_S*1000) refreshNow(); }, 60000);
window.refreshNow=refreshNow;
})();
"""


def render(table: pd.DataFrame, alerts: list[str], series: dict | None = None,
           tfs=TIMEFRAMES, refresh_s: int = 60, hosted: bool = False, updated: str | None = None,
           n_chunks: int = 4, stale_s: int = 300, notice: str | None = None,
           auto_refresh: bool = True, mtf: dict | None = None) -> str:
    series = series or {}
    mtf_json = json.dumps(mtf, separators=(",", ":")).replace("</", "<\\/") if mtf else "null"
    mtf_panel = _mtf_panel(mtf)
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    if hosted and updated:
        now = datetime.fromisoformat(updated).strftime("%Y-%m-%d %H:%M UTC")
    idx = {(r.coin, r.tf): pd.Series(r._asdict()) for r in table.itertuples(index=False)}
    coins = sorted(table["coin"].unique())

    grid = ["<table><thead><tr><th style='text-align:left'>coin</th>"]
    grid += [f"<th>{tf}</th>" for tf in tfs]
    grid.append("<th>24h vol $M</th></tr></thead><tbody>")
    for c in coins:
        vol = next((r for (cc, _), r in idx.items() if cc == c), None)
        volm = f"{vol['day_ntl_vlm'] / 1e6:.1f}" if vol is not None and not pd.isna(vol.get("day_ntl_vlm", float('nan'))) else "–"
        grid.append(f"<tr><td class='coin'>{c}</td>")
        grid += [_cell(idx.get((c, tf)), series.get(f"{c}|{tf}")) for tf in tfs]
        grid.append(f"<td class='muted' style='background:transparent'>{volm}</td></tr>")
    grid.append("</tbody></table>")

    trade = table[table["tradeable"] == True].sort_values("fitness", ascending=False)  # noqa: E712
    trade_rows = "".join(
        f"<tr><td><b>{r.coin}</b> {r.tf}</td><td>{r.stop_in_atr:.1f} ATR</td>"
        f"<td>{r.atr_pct_now:.2f}%</td><td>{r.fitness:.0f}</td></tr>"
        for r in trade.itertuples(index=False)
    ) or "<tr><td class='muted'>nothing is SWEET on its home timeframe right now</td></tr>"

    one_h = table[table["tf"] == "1h"].sort_values("atr_ratio_now_vs_med", ascending=False)
    regime_rows = "".join(
        f"<tr><td><b>{r.coin}</b></td><td>{r.atr_ratio_now_vs_med:.2f}x</td>"
        f"<td class='muted'>{'expanding' if r.atr_ratio_now_vs_med >= 1 else 'compressed'}</td></tr>"
        for r in one_h.itertuples(index=False)
    )

    alert_html = "".join(f"<div class='alert'>{html.escape(a)}</div>" for a in alerts) or "<div class='muted'>no alerts yet</div>"
    legend = "".join(f"<span style='background:{col}'>{b}</span>" for b, col in BAND_COLOR.items() if b != "NA")
    overall = "".join(
        f"<div class='mini'><div class='lbl'><span>{tf}</span><span id='ovv-{tf}'></span></div><svg id='ov-{tf}'></svg></div>"
        for tf in tfs if any(k.endswith("|" + tf) for k in series)
    )
    series_json = json.dumps(series, separators=(",", ":")).replace("</", "<\\/")

    if hosted:
        head_extra = ""
        body_attrs = (f' data-updated="{html.escape(updated or "")}" data-chunks="{n_chunks}" '
                      f'data-stale="{stale_s}" data-auto="{1 if auto_refresh else 0}"')
        status = (f'<span class="muted" id="age"></span>'
                  f'<span class="muted">data as of {now}</span>'
                  f'<button class="btn" onclick="refreshNow()">Refresh now</button>'
                  f'<span class="muted" style="font-size:12px">auto-refreshes when older than {stale_s // 60} min</span>')
        banner = f'<div class="notice">{html.escape(notice)}</div>' if notice else ""
        overlay = (banner + '<div id="ov"><div class="ovbox"><div id="ovmsg">Refreshing…</div>'
                   '<div class="ovtrack"><div id="ovbar"></div></div>'
                   '<div class="muted" style="font-size:12px;margin-top:8px">about 30–60 seconds; the page updates by itself</div>'
                   '<button id="ovclose" class="btn" style="display:none;margin-top:10px" onclick="closeOverlay()">Close</button></div></div>')
        alerts_panel = ""
        extra_js = HOSTED_JS
    else:
        head_extra = f'<meta http-equiv="refresh" content="{refresh_s}">'
        body_attrs = ""
        status = f'<span class="muted">updated {now} · page refreshes every {refresh_s}s</span>'
        overlay = ""
        alerts_panel = f'<section class="panel"><h2>Recent alerts</h2>{alert_html}</section>'
        extra_js = ""

    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
{head_extra}
<title>Volatility List</title><style>{CSS}</style></head><body{body_attrs} data-stop="{STOP_PCT}">
<header><h1>Volatility List</h1>
<span class="muted">rules: {STOP_PCT}% stop / {TARGET_PCT}% target (R:R {REWARD_RISK}), ${NOTIONAL_USD:,} notional · break-even win rate {BREAKEVEN_WR:.0f}% taker, {BREAKEVEN_WR_MAKER:.0f}% maker</span>
{status}</header>
{overlay}
<main>
<div style="display:flex;flex-direction:column;gap:16px;min-width:0">
{mtf_panel}
<section class="panel"><h2>Overall volatility vs normal, median of all coins (1.0 = normal, dashed)</h2>
<div class="overall">{overall}</div></section>
<section class="panel"><h2>Stop distance in ATRs, per coin and timeframe</h2>
<div class="legend">{legend}<span style="outline:2px solid #fbbf24;background:transparent">home TF (≥40% of history SWEET)</span><span style="background:transparent">★ tradeable now</span></div>
<div class="muted" style="font-size:12px;margin-bottom:8px">Big number = how many current ATRs fit inside the {STOP_PCT}% stop. Small number = current ATR vs its multi-month median (below 1 = volatility compressed). Sparkline = recent history of the big number, green strip = SWEET zone. Click a cell for the full chart.</div>
{''.join(grid)}
</section></div>
<aside style="display:flex;flex-direction:column;gap:16px">
<section class="panel"><h2>Tradeable now</h2><table class="list">{trade_rows}</table></section>
<section class="panel"><h2>Regime (1h ATR vs median)</h2><table class="list">{regime_rows}</table></section>
{alerts_panel}
</aside></main>
<div id="modal"><div class="box"><span class="close" onclick="closeModal()">×</span>
<h3 id="m-title"></h3><div class="stats" id="m-stats"></div>
<div class="ct">Stop distance in ATRs (log scale, shaded = bands)</div><svg id="m-k"></svg>
<div class="ct">Volatility vs this coin's normal (ATR now / multi-month median ATR, dashed = normal)</div><svg id="m-r" class="small"></svg>
</div></div>
<div id="tip" class="tip"></div>
<script id="series-data" type="application/json">{series_json}</script>
<script id="mtf-data" type="application/json">{mtf_json}</script>
<script>{JS}</script>
<script>{MTF_JS}</script>
<script>{extra_js}</script>
</body></html>"""


def write(table: pd.DataFrame, alerts: list[str], series: dict | None = None, mtf: dict | None = None) -> Path:
    OUT_DIR.mkdir(exist_ok=True)
    if mtf is None:
        mtf = mtf_mod.load_local()
    (OUT_DIR / "index.html").write_text(render(table, alerts, series, mtf=mtf), encoding="utf-8")
    state = {"updated": datetime.now(timezone.utc).isoformat(), "rows": json.loads(table.to_json(orient="records"))}
    (OUT_DIR / "state.json").write_text(json.dumps(state), encoding="utf-8")
    return OUT_DIR / "index.html"
