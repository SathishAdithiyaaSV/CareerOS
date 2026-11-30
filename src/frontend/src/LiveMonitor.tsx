import {useEffect,useState} from 'react'
import {RunReplay} from './RunReplay'

type Run={id:string;workflow_type:string;status:string;current_node:string|null;created_at:string}
type Trace={at:string;kind:string;step:string;reason:string}
type Snapshot={summary:Record<string,string>;events:Trace[]}
type Detail=Run&{error:string|null;output:unknown;events:{sequence_number:number;event_type:string;created_at:string}[]}
type Request=<T>(path:string)=>Promise<T>
const active=(r:Run)=>r.status==='RUNNING'||r.status==='PENDING'
const title=(s:string)=>s.replaceAll('_',' ').toLowerCase()
const date=(s:string)=>new Date(s).toLocaleString()

export function LiveMonitor({api}:{api:Request}){
  const [runs,setRuns]=useState<Run[]>([]),[chosen,setChosen]=useState(''),[listError,setListError]=useState(''),[loaded,setLoaded]=useState(false)
  const [view,setView]=useState<{id:string;live:Snapshot;detail:Detail}|null>(null),[error,setError]=useState('')
  const id=chosen||runs[0]?.id
  useEffect(()=>{
    let stopped=false,timer:number
    async function poll(){
      try{const rows=await api<Run[]>('/runs/monitor/recent');if(!stopped){setRuns(rows);setListError('');setLoaded(true)}}
      catch(e){if(!stopped)setListError((e as Error).message)}
      finally{if(!stopped)timer=window.setTimeout(poll,2000)}
    }
    void poll();return ()=>{stopped=true;clearTimeout(timer)}
  },[])
  useEffect(()=>{
    if(!id)return
    let stopped=false,timer:number
    setError('')
    async function poll(){
      try{
        const [live,detail]=await Promise.all([api<Snapshot>('/runs/'+id+'/live'),api<Detail>('/runs/'+id)])
        if(!stopped){setView({id,live,detail});setError('')}
      }catch(e){if(!stopped)setError((e as Error).message)}
      finally{if(!stopped)timer=window.setTimeout(poll,2000)}
    }
    void poll();return ()=>{stopped=true;clearTimeout(timer)}
  },[id])
  const current=view?.id===id?view:null
  const summary=current?.live.summary
  const observed=Boolean(summary?.at)
  const requests=Number(summary?.requests||0), priced=Number(summary?.priced||0)
  const dollars=Number(summary?.nano_usd||0)/1e9
  return <><section className="card"><div className="section-head"><h2>Live monitor</h2>
    <span className="badge">{runs.filter(active).length} queued or running</span></div>
    {(listError||error)&&<p role="alert" className="error">{listError||error} · Retrying…</p>}
    {runs.length>0?<label>Workflow<select value={chosen} onChange={e=>setChosen(e.target.value)}>
      <option value="">Follow latest active run</option>{runs.map(r=><option key={r.id} value={r.id}>{title(r.workflow_type)} · {r.status} · {date(r.created_at)}</option>)}</select></label>
      :<p>{loaded?'No workflow runs yet.':'Checking workflows…'}</p>}
    {current&&<><div className="section-head"><h3>{title(current.detail.workflow_type)}</h3><span className="badge">{active(current.detail)&&observed?'In progress':title(current.detail.status)}</span></div>
      <p>{active(current.detail)?(summary?.step||current.detail.current_node||'Waiting for worker'):current.detail.error||'Run finished'}{active(current.detail)&&summary?.reason?' · '+summary.reason:''}</p>
      <div className="metrics space"><div><span>Gemini requests</span><strong>{observed?requests:'—'}</strong></div>
      <div><span>Reported tokens</span><strong>{observed?(Number(summary?.input_tokens||0)+Number(summary?.output_tokens||0)).toLocaleString():'—'}</strong></div>
      <div><span>Estimated Gemini cost</span><strong>{!observed||requests>0&&!priced?'—':dollars?'$'+dollars.toFixed(6):'$0'}</strong>
      <small>{!observed?'No live measurements':priced<requests?`Pricing available for ${priced} of ${requests} requests`:'Standard paid-tier USD'}</small></div></div>
      <h3>Worker timeline</h3>{current.live.events.map((e,i)=><div className="history-item" key={e.at+i}><small>{date(e.at)} · {e.kind}</small><strong>{e.step}</strong><p>{e.reason}</p></div>)}
      {!observed&&<p>{active(current.detail)?'Waiting for the first worker update.':'Live telemetry is unavailable for this run.'}</p>}
      {current.detail.events.length>0&&<details><summary>Saved run events ({current.detail.events.length})</summary>{current.detail.events.map(e=><p key={e.sequence_number}>{date(e.created_at)} · {title(e.event_type)}</p>)}</details>}
      {current.detail.output!=null&&<details><summary>View result</summary><pre className="readme">{JSON.stringify(current.detail.output,null,2)}</pre></details>}
      <RunReplay key={id} id={id} api={api}/>
    </>}
  </section></>
}
