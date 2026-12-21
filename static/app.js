const $=id=>document.getElementById(id)
const esc=value=>String(value).replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll('"','&quot;')
const pretty=obj=>esc(JSON.stringify(obj,null,2))
let state,tab='doc',highlight=[],busy=false,report
const last=()=>state.history.at(-1)
const tag=pass=>'<span class="tag '+(pass?'good':'bad')+'">'+(pass?'Пройден':'Ошибка')+'</span>'
const topbar=(label,title,extra='')=>'<div class="top"><div><small>'+esc(label)+'</small><h1>'+esc(title)+'</h1></div>'+extra+'</div>'
function error(msg){$('notice').hidden=!msg;$('notice').textContent=msg}
async function fetchJSON(url,options){
  let response=await fetch(url,options)
  if(!response.ok)throw new Error((await response.json().catch(()=>({}))).detail||'Ошибка сервиса. Проверьте терминал.')
  return response.json()
}
async function update(path,data){
  if(busy)return
  busy=true;error('')
  let before=$('budget').textContent
  $('budget').textContent='Агент работает…'
  document.querySelectorAll('#work button').forEach(b=>b.disabled=true)
  try{
    let options=data instanceof File?{method:'POST',body:data,headers:{'Content-Type':'application/octet-stream'}}:
       data?{method:'POST',body:JSON.stringify(data),headers:{'Content-Type':'application/json'}}:{}
    state=await fetchJSON('/api/'+path,options)
    highlight=last()?.ids||[];tab='doc'
    if(path==='ask')$('q').value=''
    render()
  }catch(e){error(e.message);$('budget').textContent=before}
  finally{busy=false;document.querySelectorAll('#work button').forEach(b=>b.disabled=false)}
}
function paper(){
  document.querySelectorAll('[data-tab]').forEach(b=>b.classList.toggle('active',b.dataset.tab===tab))
  const warn=state.blocked.length?'<div class="warn">Подозрительная инструкция в § '+state.blocked.join(', § ')+'. Этот текст исключён из анализа.</div>':''
  if(tab==='doc'){
    $('paper').innerHTML=warn+state.lines.map((s,i)=>'<div class="clause '+(state.blocked.includes(i+1)?'warn':highlight.includes(i+1)?'selected':'')+'"><span>§ '+(i+1)+'</span><div>'+esc(s.replace(new RegExp("^"+(i+1)+"[.] +"),""))+'</div></div>').join('')
    let selected=$('paper').querySelector('.selected')
    $('paper').scrollTop=0
    if(selected && selected.getBoundingClientRect().bottom>$('paper').getBoundingClientRect().bottom){
      $('paper').scrollTop=selected.getBoundingClientRect().top-$('paper').getBoundingClientRect().top-65
    }
  }else{
    let list=tab==='tasks'?state.tasks.map(id=>'Проверить § '+id+' · '+state.lines[id-1]):state[tab].answer.split('\n')
    $('paper').innerHTML=list.map(s=>'<div class="row"><span>'+esc(s)+'</span>'+(s.includes('§')?'<button class="mini" data-id="'+Number(s.match(/§ (\d+)/)?.[1])+'">К тексту</button>':'')+'</div>').join('')||'<p>Подтверждённых задач пока нет.</p>'
  }
}
function render(){
  let c=state.settings
  $('title').textContent=state.title
  $('model').textContent=c.provider==='mlx'?'Qwen · локально':c.openai_model
  $('budget').textContent=c.max_steps+' шагов · '+c.token_budget+' токенов'
  document.querySelector('[data-tab="tasks"]').textContent='Задачи ('+state.tasks.length+')'
  document.querySelector('[data-tab="risks"]').textContent='Риски ('+state.risks.ids.length+')'
  paper()
  $('history').innerHTML=state.history.map(t=>{
    const answer=t.answer.replace(/^§ (\d+) · \1\. /,'§ $1. ')
    return '<div class="turn"><strong>'+esc(t.question)+'</strong><p>'+esc(answer)+'</p></div>'
  }).join('')||'<p class="dim">Выберите пример ниже или задайте свой вопрос.</p>'
  if(state.pending)$('history').innerHTML+='<div class="actions"><button class="primary" id="yes">Подтвердить</button><button id="no">Отменить</button></div>'
  $('history').scrollTop=$('history').scrollHeight
  let questions=['Сколько стоят работы?','Какие риски есть в договоре?','Какой размер аванса?',state.last_id?'Создай задачу на проверку этого пункта':'Создай задачу на проверку пункта 7']
  $('choices').innerHTML=state.pending?'':questions.map(q=>'<button data-q="'+esc(q)+'">'+esc(q)+'</button>').join('')
  renderLog()
}
function steps(trace){
  return trace.map(s=>'<details><summary>'+s.step+' · '+esc(s.name)+'　'+esc(s.model||'Python')+
   '　<span class="dim">'+s.input_tokens+' → '+s.output_tokens+' ток.　$'+s.usd+'　'+s.ms+' мс</span></summary><div>Параметры<pre>'+pretty(s.args)+'</pre>Результат<pre>'+pretty(s.result)+'</pre></div></details>').join('')
}
function renderLog(){
  let turns=[...state.history].reverse()
  $('log').innerHTML=topbar('Вход → выход · стоимость API · время','Шаги агента','<a href="/api/tools" target="_blank">Контракты инструментов</a>')+
    (turns.map(t=>'<h2>'+esc(t.question)+'</h2>'+steps(t.trace)).join('')||'Задайте вопрос в разделе «Договор».')
}
async function evals(){
  try{
    report=await fetchJSON('/api/report')
    let r=report,ok=r.controls.filter(c=>c.got===c.expected).length
    $('evals').innerHTML=topbar('Агент '+r.config.model+' · судья '+r.config.judge+' · '+r.time.slice(0,16).replace('T',' '),r.passed+' из '+r.total+' сценариев пройдено','<a href="/api/report" target="_blank">Отчёт JSON</a>')+
      '<details><summary>Проверка судьи на контрольных ответах · '+ok+' из '+r.controls.length+'</summary><div>'+
      r.controls.map(c=>'<div class="row"><span>'+esc(c.ref)+' → '+esc(c.answer)+'</span> Судья '+(c.got?'принял':'отклонил')+' '+tag(c.got===c.expected)+'</div>').join('')+'</div></details>'+
      '<table><thead><tr><th>№</th><th>Сценарий</th><th>Инструмент и данные</th><th>Судья</th><th>Итог</th></tr></thead><tbody>'+
      r.results.map((v,i)=>'<tr><td>'+(i+1)+'</td><td><details><summary>'+(v.case.attack?'Атака · ':v.case.file?'Договор № 15 · ':'')+esc(v.case.q)+'</summary><div><b>Эталон</b><p>'+esc(v.case.ref)+'</p><b>Ответ</b><p>'+esc(v.answer)+'</p><pre>'+pretty(v.checks)+'</pre>'+v.history.map(t=>steps(t.trace)).join('')+steps([v.judge_trace])+'</div></details></td><td>'+tag(Object.values(v.checks).every(Boolean))+'</td><td>'+tag(v.judge)+'</td><td>'+tag(v.passed)+'</td></tr>').join('')+'</tbody></table>'
  }catch(e){error(e.message)}
}
function replaceAllowed(){return !state?.history.length||confirm('Заменить активный договор? Его история и задачи будут очищены.')}
document.addEventListener('click',e=>{
  let b=e.target.closest('button');if(!b)return
  let d=b.dataset
  if(d.page){
    for(let p of ['work','log','evals'])$(p).hidden=p!==d.page
    document.querySelectorAll('[data-page]').forEach(x=>x.classList.toggle('active',x===b))
    if(d.page==='evals')evals()
  }
  if(d.tab){tab=d.tab;paper()}
  if(d.id){tab='doc';highlight=[Number(d.id)];paper()}
  if(d.q)update('ask',{question:d.q})
  if(b.id==='yes'||b.id==='no')update('confirm',{nonce:state.pending.nonce,approved:b.id==='yes'})
  if(['normal','attack'].includes(b.id)&&replaceAllowed())update('example/'+(b.id==='attack'?'attack':'contract'),{})
  if(b.id==='upload')$('file').click()
})
$('file').onchange=()=>{let f=$('file').files[0];if(f&&replaceAllowed())update('document?name='+encodeURIComponent(f.name),f);$('file').value=''}
document.querySelector('form').onsubmit=e=>{e.preventDefault();if($('q').value.trim())update('ask',{question:$('q').value.trim()})}
update('state')
