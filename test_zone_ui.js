// Offline JS unit checks with sample quotes. Run using node test_zone_ui.js.
const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
const html=fs.readFileSync(__dirname+'/index.html','utf8');
const part=(a,b)=>{const start=html.indexOf(a),end=html.indexOf(b,start);assert(start>=0&&end>start);return html.slice(start,end)};
for(const m of html.matchAll(/<script[^>]*>([\s\S]*?)<\/script>/g))new vm.Script(m[1]);
const els={},el=id=>els[id]??={style:{},value:'all',checked:false,textContent:'',innerHTML:'',selectedOptions:[{textContent:'test'}]};
const now=Date.parse('2026-12-31T10:30:00+05:30');
class Clock extends Date{static now(){return now}}
const zone={symbol:'DEMO',bias:'DEMAND',pattern:'Rally-Base-Rally',proximal:100,distal:95,ltp:105,testCount:0,sector:'Demo'};
const c=vm.createContext({Date:Clock,console,URLSearchParams,AbortController,clearTimeout,setTimeout,
 document:{getElementById:el,hidden:false},loadSectorContext(){},sfpStar(){return ''},sfpNewsBadge(){return ''},
 zoneActionHTML(){return ''},sectorContextHTML(){return ''},zoneFreshQuote(){return null},zcClose(){},zcSync(){},
 zoneIndexQuoteAt:0,msQuoteAt:0,zoneDailyQuotes:new Map(),marketStocks:[],currentZoneTF:'day',currentUniverse:'FO',
 sfpZonePageIndex:0,sfpZoneFilterKey:'',zoneScanState:{},zcEl:el,zcSeq:1,zcChart:null,zcSeries:null,
 zcTailRequest:null,zcEMA:null,zcRange:null,zcTick:null,zcClock:null,setInterval(){},sfpRegularMarketHours(){return true},
 rawZonesData:['2026-12-01','2026-12-25','2026-12-31','2026-12-31'].map((d,i)=>({...zone,confirmedDate:d,historyStale:i===3}))});
vm.runInContext(part('const CONFLUENCE_NAMES =','const confluenceCompleted')+part('const zoneDate=z','function zoneRecencyChanged')+
 part('function zoneCode(z)','function openRRCalculator')+part('function zcFollowDay','async function openZoneChart'),c);
el('zones-search').value='';el('zones-bias-filter').value='ALL';el('sfp-new-first').checked=true;
for(const [age,n] of Object.entries({today:1,week:2,month:2,latest:1,all:4})){
 el('zone-age').value=age;c.renderZonesTable();
 assert.equal(el('zones-tbody').innerHTML.split('data-zc-index').length-1,n,age);
 assert.equal(el('zones-tbody').innerHTML.split('NEW TODAY').length-1,1);
}
console.log('Date filters, saved results and NEW TODAY passed');
(async()=>{
 el('zone-chart-dialog').open=true;
 for(const tf of ['15minute','125minute','day','week','month','quarter','halfyear']){
   const stamp=tf.endsWith('minute')?1790000000:'2026-12-31';
   const rows=[{time:tf.endsWith('minute')?1780000000:'2026-11-01',close:94}];
   let draw=0;
   c.fetch=async()=>({ok:true,json:async()=>({session:'2026-12-31',active:true,running:true,asOf:now/1000,
     candles:[{time:stamp,open:100,high:120,low:94,close:111}]})});
   for(let i=0;i<2;i++){
    c.zcFollowDay(zone,rows,{_dailyDraw:()=>draw++},'',tf);
    await new Promise(r=>setImmediate(r));
    assert.equal(rows.length,2);assert.equal(rows.at(-1).close,111);
    assert.match(el('zc-day-state').textContent,/Running/);
   }
   assert.equal(draw,2);
 }
 let release;
 const empty=[{time:'2026-12-30',close:100}];
 c.fetch=()=>new Promise(r=>{release=r});
 c.zcFollowDay(zone,empty,{},'','day');c.zcSeq++;
 release({ok:true,json:async()=>({session:'2026-12-31',active:true,running:true,candles:[{time:'2026-12-31',close:111}]})});
 await new Promise(r=>setImmediate(r));assert.equal(empty.length,1);
 console.log('Chart updates for all seven timeframes, deduplication and stale-response protection passed');
})().catch(e=>{console.error(e);process.exitCode=1});

// Exercise the overview using the uploaded terminal's real segment and TF maps.
const elements={};
function element(){
 return {children:[],classList:{add(){}},setAttribute(){},appendChild(v){this.children.push(v)},replaceChildren(f){this.children=f.children}};
}
const doc={createDocumentFragment:element,createElement:element,getElementById:id=>elements[id]??=element()};
const visits=[];
const gridContext=vm.createContext({document:doc,setInterval(){},currentUniverse:'FO',currentZoneTF:'day',zcClose(){},
 showAllZones(){},fetchZones(tf){visits.push([gridContext.currentUniverse,tf])},switchUniverse(u){gridContext.currentUniverse=u;visits.push([u,gridContext.currentZoneTF])}});
const labels=part('const universeLabels=','function quoteNotice');
vm.runInContext(labels+part('const CONFLUENCE_TFS =','const confluenceCompleted')+part('function openRecentCell','function showAllZones'),gridContext);
doc.getElementById('recent-period').value='week';
vm.runInContext("recentSummary={scheduled:Object.keys(universeLabels),day:'2026-12-31',summary:{FO:{day:{unavailable:true,week:0}}}};paintRecent()",gridContext);
const buttons=elements['recent-grid'].children.filter(b=>b.type==='button');
assert.equal(buttons.length,35);
assert.equal(buttons[2].children[0].textContent,'No history');
buttons.forEach(b=>b.onclick());
assert.equal(new Set(visits.map(v=>v.join('/'))).size,35);
assert.equal(elements['zone-age'].value,'week');
console.log('All 35 overview cell actions passed');
const options=fs.readFileSync(__dirname+'/options.html','utf8').replace('__OI_DATA__','null');
for(const m of options.matchAll(/<script[^>]*>([\s\S]*?)<\/script>/g))new vm.Script(m[1]);
console.log('Standalone options scripts compiled with a mock seed');
