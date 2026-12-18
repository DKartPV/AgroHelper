'use strict'
const jobs=document.querySelector('#jobs')
const buttons=jobs.querySelectorAll('button')
function busy(value){
  buttons.forEach(b=>b.disabled=value)
}
async function waitForJob(){
  try{
    const response=await fetch('/api/etl')
    if(!response.ok)throw Error()
    const {job}=await response.json()
    if(job.state==='running')setTimeout(waitForJob,2000)
    else location.reload()
  }catch{
    jobs.querySelector('strong').textContent='Нет связи с сервером. Обновите страницу.'
  }
}
for(const button of buttons)button.onclick=async()=>{
  if(button.value==='apply'&&!confirm('Запустить ETL для четырёх настроенных файлов с публикацией в PostgreSQL?'))return
  busy(true)
  try{
    const r=await fetch('/api/etl',{method:'POST',headers:{'X-Agro-Local':'1','Content-Type':'application/json'},body:JSON.stringify({action:button.value})})
    if(!r.ok&&r.status!==409)throw Error()
    location.reload()
  }catch{
    busy(false)
    jobs.querySelector('strong').textContent='Запуск не подтверждён. Проверьте соединение.'
  }
}
if(jobs.dataset.state==='running'){busy(true);waitForJob()}
