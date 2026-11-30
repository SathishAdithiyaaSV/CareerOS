import {useState} from 'react'

type Entry = {id:string;stage:string|null;source:string;at:string;subject:string|null;sender:string|null;details:string[]}
export type Application = {id:string;job_id:string;company:string;title:string;status:string;timeline:Entry[]}
const names:Record<string,string> = {DISCOVERED:'Discovered',APPLIED:'Applied',INTERVIEW:'Interview',ASSESSMENT:'Online assessment (OA)',SELECTED:'Selected',REJECTED:'Rejected'}
function label(stage:string){return names[stage] || (/^[A-Z_]+$/.test(stage)?stage[0]+stage.slice(1).toLowerCase().replaceAll('_',' '):stage)}
function HistoryItem({entry}:{entry:Entry}){
  const email=entry.source==='email'
  return <div className="history-item"><strong>{entry.stage?label(entry.stage):'Recruiter update'}</strong>
    <small>{email?'Email received':'Manually recorded'} · <time dateTime={entry.at}>{new Date(entry.at).toLocaleString()}</time></small>
    {entry.subject&&<p>{entry.subject}</p>}{entry.sender&&<small>{entry.sender}</small>}
    {entry.details.length>0&&<ul>{entry.details.map((d,i)=><li key={i}>{d}</li>)}</ul>}
  </div>
}

export function ApplicationCard({app,update,untrack}:{app:Application;update:(stage:string,note:string)=>Promise<void>;untrack:()=>Promise<void>}){
  const [editing,setEditing]=useState(false),[stage,setStage]=useState('INTERVIEW'),[custom,setCustom]=useState(''),[note,setNote]=useState(''),[busy,setBusy]=useState(false),[error,setError]=useState('')
  const [latest,...older]=app.timeline
  async function submit(e:React.FormEvent){
    e.preventDefault();setBusy(true);setError('')
    try{await update(stage==='custom'?custom.trim():stage,note);setEditing(false);setNote('');setCustom('')}
    catch(e){setError((e as Error).message)}finally{setBusy(false)}
  }
  return <article className="card space"><div className="section-head"><div><h2>{app.title}</h2><p>{app.company}</p></div><span className="badge">{label(app.status)}</span></div>
    {latest&&<HistoryItem entry={latest}/>}
    {older.length>0&&<details><summary>Earlier updates ({older.length})</summary>{older.map(entry=><HistoryItem key={entry.id} entry={entry}/>)}</details>}
    <div className="actions space"><button aria-expanded={editing} onClick={()=>setEditing(!editing)}>{editing?'Close manual update':'Add stage manually'}</button>
      <button className="text-button" disabled={busy} onClick={async()=>{setBusy(true);setError('');try{await untrack()}catch(e){setError((e as Error).message)}finally{setBusy(false)}}}>Untrack</button></div>
    {editing&&<form onSubmit={submit}><label>Stage<select value={stage} onChange={e=>setStage(e.target.value)}>{Object.entries(names).map(([v,n])=><option key={v} value={v}>{n}</option>)}<option value="custom">Custom stage</option></select></label>
      {stage==='custom'&&<label>Stage name<input required maxLength={40} value={custom} onChange={e=>setCustom(e.target.value)}/></label>}
      <label>Round, schedule or other details<textarea maxLength={2000} value={note} onChange={e=>setNote(e.target.value)}/></label>
      <button className="primary" disabled={busy||(stage==='custom'&&!custom.trim())}>{busy?'Saving…':'Save manual stage'}</button></form>}
    {error&&<p role="alert" className="error">{error}</p>}</article>
}
