import {useEffect,useState} from 'react'

type Entry={sequence:number;at:string;kind:string;step:string;reason:string;details:Record<string,unknown>}
type Replay={run_id:string;recorded_from_trigger:boolean;entries:Entry[]}
export function RunReplay({id,api}:{id:string;api:<T>(path:string)=>Promise<T>}){
  const [trace,setTrace]=useState<Replay|null>(null),[index,seek]=useState(0),[playing,play]=useState(false)
  const [busy,setBusy]=useState(false),[error,setError]=useState('')
  const entries=trace?.entries||[]
  useEffect(()=>{
    if(!playing)return
    if(index>=entries.length-1){play(false);return}
    const timer=setTimeout(()=>seek(index+1),800)
    return ()=>clearTimeout(timer)
  },[playing,index,entries.length])
  async function load(){
    setBusy(true);setError('')
    try{setTrace(await api<Replay>('/runs/'+id+'/replay'));seek(0);play(false)}
    catch(e){setError((e as Error).message)}finally{setBusy(false)}
  }
  function download(){
    const url=URL.createObjectURL(new Blob([JSON.stringify(trace,null,2)],{type:'application/json'}))
    const link=document.createElement('a');link.href=url;link.download='careeros-run-'+id+'.json';link.click();setTimeout(()=>URL.revokeObjectURL(url),1000)
  }
  const entry=entries[index]
  return <section className="card space"><h2>Audit replay</h2><p>Inspect the recorded actions in execution order.</p>
    <button onClick={load} disabled={busy}>{busy?'Loading journal…':trace?'Reload journal':'Open run journal'}</button>
    {error&&<p role="alert">{error}</p>}
    {trace&&!trace.recorded_from_trigger&&<p>This run predates full journal coverage.</p>}
    {entry&&<><div className="history-item"><small>Step {index+1} of {entries.length} · {new Date(entry.at).toLocaleString()} · {entry.kind}</small>
      <strong>{entry.step}</strong><p>{entry.reason}</p><pre className="readme">{JSON.stringify(entry.details,null,2)}</pre></div>
      <div className="actions"><button disabled={!index} onClick={()=>{play(false);seek(index-1)}}>Previous</button>
      <button onClick={()=>{if(!playing&&index===entries.length-1)seek(0);play(!playing)}}>{playing?'Pause':'Play replay'}</button>
      <button disabled={index===entries.length-1} onClick={()=>{play(false);seek(index+1)}}>Next</button><button onClick={download}>Download JSON</button></div></>}
  </section>
}
