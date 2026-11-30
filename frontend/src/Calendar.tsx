import {useState} from 'react'

export type CalendarEvent = {
  id:string; kind:'interview'|'assessment'; day:string; when:string; round_name:string|null
  url:string|null; company:string|null; title:string|null
}
const weekdays=['Mon','Tue','Wed','Thu','Fri','Sat','Sun']
function dayKey(d:Date){
  return [d.getFullYear(),String(d.getMonth()+1).padStart(2,'0'),String(d.getDate()).padStart(2,'0')].join('-')
}
export function Calendar({events,loading}:{events:CalendarEvent[];loading:boolean}){
  const today=new Date()
  const next=events.find(e=>e.day>=dayKey(today))
  const [chosenMonth,setMonth]=useState<Date|null>(null)
  const initialDay=next?new Date(next.day+'T12:00:00'):today
  const month=chosenMonth ?? new Date(initialDay.getFullYear(),initialDay.getMonth(),1)
  const [selected,setSelected]=useState('')
  const monthKey=dayKey(month).slice(0,7)
  const monthEvents=events.filter(e=>e.day.startsWith(monthKey))
  const visible=monthEvents.filter(e=>!selected || selected===e.day)
  const offset=(month.getDay()+6)%7
  const days=new Date(month.getFullYear(),month.getMonth()+1,0).getDate()
  function move(by:number){
    setMonth(new Date(month.getFullYear(),month.getMonth()+by,1));setSelected('')
  }
  return <><section className="card"><div className="section-head">
    <h2 aria-live="polite">{month.toLocaleDateString(undefined,{month:'long',year:'numeric'})}</h2>
    <div className="actions"><button aria-label="Previous month" onClick={()=>move(-1)}>‹</button>
    <button onClick={()=>{setMonth(new Date(today.getFullYear(),today.getMonth(),1));setSelected(dayKey(today))}}>Today</button>
    <button aria-label="Next month" onClick={()=>move(1)}>›</button></div></div>
    <div className="month-grid">{weekdays.map(d=><strong key={d}>{d}</strong>)}
    {Array.from({length:offset},(_,i)=><span key={'blank'+i}/>)}
    {Array.from({length:days},(_,i)=>{
      const date=new Date(month.getFullYear(),month.getMonth(),i+1),key=dayKey(date)
      const count=monthEvents.filter(e=>e.day===key).length
      return <button key={key} aria-current={key===dayKey(today)?'date':undefined} aria-pressed={key===selected}
        aria-label={date.toLocaleDateString(undefined,{dateStyle:'full'})+', '+count+' events'}
        onClick={()=>setSelected(selected===key?'':key)}>{i+1}{count>0&&<span>{count}</span>}</button>
    })}</div></section>
    <section className="card space"><div className="section-head"><h2>{selected?new Date(selected+'T12:00:00').toLocaleDateString(undefined,{month:'long',day:'numeric'}):'Month agenda'}</h2>
    {next&&!next.day.startsWith(monthKey)&&<button onClick={()=>{const date=new Date(next.day+'T12:00:00');setMonth(new Date(date.getFullYear(),date.getMonth(),1));setSelected(next.day)}}>Next scheduled event</button>}
    {selected&&<button onClick={()=>setSelected('')}>Show full month</button>}</div>
    {visible.map(e=><article className="row" key={e.id}><div><small>{e.day} · {e.kind==='assessment'?'Online assessment':'Interview'}</small>
    <h3>{[e.company,e.round_name || e.title].filter(Boolean).join(' · ') || 'Recruitment event'}</h3>
    {e.round_name&&e.title&&<p>{e.title}</p>}<p>{e.when}</p></div>
    {e.url&&<a className="secondary" href={e.url} target="_blank" rel="noreferrer">{e.kind==='assessment'?'Open assessment':'Join meeting'} ↗</a>}</article>)}
    {!visible.length&&<p className="empty" role="status">{loading?'Loading events…':'No interviews or assessments scheduled for this '+(selected?'day.':'month.')}</p>}</section></>
}
