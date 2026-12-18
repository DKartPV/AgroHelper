'use strict';
const $=id=>document.getElementById(id);
let source, opts, last, timer, seq=0
function notify(s,bad=false){
  clearTimeout(timer);$('status').hidden=false;$('status').className=bad?'bad':'';$('status').textContent=s
  timer=setTimeout(()=>$('status').hidden=true,6500)
}
const message=e=>notify(e.message,true)
function num(x,d=3){return x.toLocaleString('ru-RU',{minimumFractionDigits:d,maximumFractionDigits:d})}
const date=s=>s.split('-').reverse().join('.')
const period=s=>s.slice(0,4)+' · '+(s.endsWith('dec')?'14 декабря '+(Number(s.slice(0,4))-1):'1 марта '+s.slice(0,4))
async function request(path,data,raw=false){
  const res=await fetch('/api/'+path,data===undefined?{}:{method:'POST',headers:{'X-Agro-Local':'1','Content-Type':raw?'text/csv':'application/json'},body:raw?data:JSON.stringify(data)})
  if(!res.ok){const obj=await res.json().catch(()=>({}));throw Error(obj.error||'Ошибка сервера. Проверьте данные.')}
  return raw?res.blob():res.json()
}
function regions(){
  const old=$('region').value || 'Воронеж'
  const list=opts.pairs.filter(p=>p[0]===$('crop').value).map(p=>p[1])
  $('region').replaceChildren(...list.map(x=>new Option(x,x)))
  if(list.includes(old))$('region').value=old
}
function node(tag,s,css){
  const e=document.createElement(tag);e.textContent=s
  if(css)e.className=css
  return e
}
function invalidate(){
  seq++;last=null;$('save').disabled=true;$('save').textContent='Сохранить в журнал'
  $('method').textContent='Оценка урожайности';$('estimate').textContent='—';$('date').textContent='Нажмите «Рассчитать»'
  $('details').replaceChildren(node('h2','Параметры изменились'),node('p','Выполните новый расчёт, чтобы увидеть его оценку и ошибки модели.'))
}
function render(r){
  $('method').textContent=({field:'Оценка поля',rotation:'С учётом предшественника',area:'С учётом площади',base:'Региональный ориентир'})[r.mode]
  $('estimate').textContent=num(r.estimate,2)+' т/га'
  $('date').textContent=r.crop+' · '+r.region+' · '+r.season
  const d=$('details'),v=r.validation,grid=node('div','','metric')
  d.replaceChildren(node('h2','Проверка по культуре за 2024 год'))
  for(const [name,value] of [['R²',num(v.R2)],['MAE',num(v.MAE)],['Полей',v.n]]){
    const c=node('div',name);c.append(node('b',value));grid.append(c)
  }
  d.append(grid)
  if(r.low!=null)d.append(node('p','Диапазон по прошлым ошибкам — '+num(r.low,2)+'–'+num(r.high,2)+' т/га. В 2024 году в него попали '+num(100*r.observed_2024,1)+'% полей этой культуры.'))

  if(r.mode!=='base')d.append(node('p','Ориентир региона — '+num(r.reference,2)+' т/га. Аналогов в полевом обучении — '+r.peers+'.'))
  for(const s of r.notes)d.append(node('p',s))
  const more=node('details','');more.append(node('summary','Срок, источники и ошибки'))
  more.append(node('p','Оценка на '+date(r.as_of)+'. Погода по '+date(r.weather_end)+'. Сезонов ЕМИСС в обучении по этой паре — '+r.sources+'.'))
  more.append(node('p','Ширина диапазона рассчитана по 80-му процентилю ошибок на отложенных группах 2023 года. Покрытие будущего урожая не гарантировано.'))
  more.append(node('p','MAE — средняя абсолютная ошибка. Для этой культуры у 10% полей в 2024 она по модулю была около '+num(v.p90,2)+' или больше. R² по всем культурам '+num(r.overall.R2)+'. Проверка следующих сезонов отсутствует.'))
  if(r.experimental!==null)more.append(node('p','С поправкой на статистику страны — '+num(r.experimental,2)+' т/га. Этот вариант выделен после сравнения на тесте. В журнале он хранится отдельно от основного результата.'))
  d.append(more);$('save').disabled=false
}
async function calculate(){
  const it=++seq
  const input=Object.fromEntries(['crop','region','area','period','previous'].map(k=>[k,$(k).value]))
  if(source){
    const same=Object.keys(input).every(k=>input[k]===String(source.inputs[k]))
    $('linked').textContent=same?'Расчёт по карточке поля':'Отдельный сценарий без привязки к полю'
    if(same) Object.assign(input,source.inputs,{field_id:source.field_id})
  }
  try{
    const r=await request('forecast',input);if(it!==seq)return
    last=input;render(r)
  }catch(e){if(it===seq){invalidate();message(e)}}
}
$('calc').addEventListener('submit',e=>{e.preventDefault();calculate()})
$('calc').addEventListener('input',invalidate)
$('crop').addEventListener('change',regions)
$('save').onclick=async()=>{
  if(!last)return
  $('save').disabled=true
  try{const result=await request('save',last);notify('Запись № '+result.id+' сохранена');$('save').textContent='Сохранено в журнале'}catch(e){message(e);$('save').disabled=false}
}
$('batchGo').onclick=async()=>{
  const file=$('upload').files[0]
  if(!file)return notify('Выберите таблицу CSV.',true)
  try{
    const blob=await request('batch',file,true);const a=document.createElement('a')
    a.href=URL.createObjectURL(blob);a.download='agro_forecast.csv';a.click();setTimeout(()=>URL.revokeObjectURL(a.href),30000)
  }catch(e){message(e)}
}
async function historyView(){
  const d=$('entries');d.replaceChildren()
  const records=await request('history')
  if(!records.length){const td=node('td','Сохранённых расчётов пока нет.');td.colSpan=7;const tr=node('tr','');tr.append(td);d.append(tr)}
  for(const r of records){
    const tr=node('tr','')
    for(const text of [r.id,period(r.period),[r.crop,r.region,r.previous].filter(Boolean).join(' · '),r.area??'—',num(r.estimate)])tr.append(node('td',text))
    if(r.field_id){
      const link=node('a',' · Поле '+r.field)
      link.href='/field/'+r.field_id
      tr.children[2].append(link)
    }
    const entry=node('td',r.actual===null?'—':num(r.actual))
    if(r.actual===null&&r.season<=new Date().getFullYear()){
      const btn=node('button','Внести')
      btn.onclick=async()=>{
        const s=prompt('Подтверждённая урожайность в т/га. После сохранения значение нельзя изменить.')
        if(!s||!s.trim())return
        if(!confirm('Сохранить '+s+' т/га для расчёта № '+r.id+'?'))return
        try{await request('actual/'+r.id,{actual:s});await historyView()}catch(e){message(e)}
      };entry.replaceChildren(btn)
    }
    tr.append(entry,node('td',r.actual===null?'—':num(r.estimate-r.actual)));d.append(tr)
  }
}
for(const btn of document.querySelectorAll('nav button')){
  btn.onclick=()=>{
    for(const b of document.querySelectorAll('nav button')){b.classList.toggle('on',b===btn);$(b.dataset.page).hidden=b!==btn}
    if(btn.dataset.page==='history')historyView().catch(message)
  }
}
async function init(){
  opts=await request('options')
  $('version').textContent='АгроПомощник · '+opts.version
  for(const c of opts.crops)$('crop').add(new Option(c,c))
  $('crop').value='Соя';regions()
  for(const p of opts.periods)$('period').add(new Option(period(p),p))
  for(const c of opts.predecessors)$('previous').add(new Option(c,c))
  if($('linked')){
    source=JSON.parse($('linked').dataset.source)
    const p=source.inputs
    $('crop').value=p.crop
    regions()
    if(!Array.from($('previous').options).some(o=>o.value===p.previous))
      $('previous').add(new Option(p.previous==='unknown'?'Не указан':p.previous,p.previous))
    for(const k of Object.keys(p)){
      $(k).value=p[k]
      if($(k).value!==String(p[k]))throw Error('Проверьте параметры поля')
    }
  }
  await calculate()
}
init().catch(message)
