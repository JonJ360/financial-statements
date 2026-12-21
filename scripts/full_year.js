(function(root,factory){'use strict';if(typeof module==='object'&&module.exports)module.exports=factory();else root.FullYearIncome=factory();}(typeof globalThis!=='undefined'?globalThis:this,function(){
'use strict';
const months=['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec'];
function build(reports){
  if(reports.length!==12)throw new Error('Twelve calendar month slots are required.');
  const ordered=[],seen=new Set(),maps=reports.map(report=>report?new Map(report.income.map(row=>[row.id,row])):null);
  for(const report of reports){if(!report)continue;for(let i=0;i<report.income.length;i++){
    const row=report.income[i];if(seen.has(row.id))continue;
    const next=report.income.slice(i+1).find(candidate=>seen.has(candidate.id));
    const index=next?ordered.findIndex(candidate=>candidate.id===next.id):ordered.length;
    ordered.splice(index,0,row);seen.add(row.id);
  }}
  const available=maps.filter(Boolean).length,keys=months.map((_,i)=>`month_${i+1}`).concat('year_total');
  const rows=ordered.map(row=>{const values={};maps.forEach((map,i)=>{const source=map?.get(row.id);const value=!map?null:!source?0:source.values?.current_period;
    if(value!=null&&!Number.isFinite(Number(value)))throw new Error('Invalid monthly activity.');values[keys[i]]=value==null?null:Number(value);});
    values.year_total=keys.slice(0,12).every(key=>values[key]!=null)?keys.slice(0,12).reduce((sum,key)=>sum+values[key],0):null;
    return {...row,values,detail:[],prior_detail:[]};});
  return {rows,keys,headers:months.concat(available===12?'Year total':'Year total (incomplete)'),available,missing:months.filter((_,i)=>!maps[i])};
}
return {build,months};
}));
