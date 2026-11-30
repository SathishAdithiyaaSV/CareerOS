import {useEffect, useRef, useState} from 'react'

import {Icon} from './Icon'

type Prep = {status:string;current_node:string|null;error:string|null;output:{resume_id?:string;projects?:string[];skill_matches?:{title:string;required:string[];total:number}[]}|null}
type Props = {jobId:string;token:string;onTracked:()=>void}
const phases = [
  {label:'Track', nodes:['Application tracked']},
  {label:'Analyze role', nodes:['Analyzing job description']},
  {label:'Match projects', nodes:['Matching GitHub projects']},
  {label:'Build résumé', nodes:['Writing tailored project bullets','Compiling tailored résumé']},
]

export function OpportunityPrep({jobId,token,onTracked}:Props){
  const [run,setRun]=useState<Prep|null>(null),[resume,setResume]=useState(''),[attempt,setAttempt]=useState(0)
  const [error,setError]=useState('')
  const submission=useRef<{jobId:string;token:string;attempt:number;result:Promise<{run_id:string;resume_id?:string}>}|null>(null)
  useEffect(()=>{
    const controller=new AbortController()
    let timer:number
    const call=async(path:string,method='GET')=>{
      const r=await fetch('/api/v1'+path,{method,signal:method==='GET'?controller.signal:undefined,headers:{Authorization:'Bearer '+token}})
      if(!r.ok)throw new Error((await r.json()).detail || 'Could not load preparation.')
      return r.json()
    }
    const fail=(e:Error)=>{if(!controller.signal.aborted)setError(e.message)}
    setError('');setRun(null);setResume('')
    if(!submission.current || submission.current.jobId!==jobId || submission.current.token!==token || submission.current.attempt!==attempt){
      submission.current={jobId,token,attempt,result:call('/jobs/'+jobId+'/interest','POST')}
    }
    void submission.current.result.then(({run_id,resume_id})=>{
      if(controller.signal.aborted)return
      onTracked()
      const poll=async()=>{
        const next:Prep=await call('/runs/'+run_id)
        setRun(next)
        if(next.status==='COMPLETED')setResume(resume_id || next.output?.resume_id || '')
        else if(next.status==='PENDING'||next.status==='RUNNING')timer=window.setTimeout(()=>void poll().catch(fail),1000)
      }
      return poll()
    }).catch(fail)
    return ()=>{controller.abort();window.clearTimeout(timer)}
  },[jobId,token,attempt])
  const ready=run?.status==='COMPLETED'
  const failed=run?.status==='FAILED'||run?.status==='CANCELLED'||Boolean(error)
  const queued=run?.status==='PENDING'&&run.current_node==='Application tracked'
  const stage=ready?phases.length:queued?-1:Math.max(0,phases.findIndex(p=>p.nodes.includes(run?.current_node || '')))
  const headline=error || run?.error || (failed?'Preparation stopped':ready?'Your résumé is ready':queued?'Tracked · waiting for a worker':run?.current_node || 'Tracking application…')
  return <section className="prep" aria-label="Résumé preparation" data-state={failed?'failed':ready?'ready':queued?'queued':'working'}>
    <div className="prep-heading">
      <span className="prep-symbol"><Icon name={failed?'Close':ready?'Check':'Spark'}/></span>
      <div><h3>Résumé preparation</h3><p role="status">{headline}</p></div>
    </div>
    <ol className="timeline" aria-label="Preparation progress">{phases.map((phase,i)=><li key={phase.label}
      className={i<stage||queued&&i===0?'done':!queued&&i===stage?'current':''} aria-current={!queued&&i===stage?'step':undefined}>
      <span className="rail" aria-hidden="true"/>{phase.label}
    </li>)}</ol>
    {(failed||error)&&<button onClick={()=>setAttempt(a=>a+1)}>Retry preparation</button>}
    {run?.output?.skill_matches?.map(match=><p key={match.title}><strong>{match.title}</strong> · {match.required.length ? `${match.required.length}/${match.total} JD skills · ${match.required.join(', ')}` : 'Selected by closest project evidence'}</p>)}
    {!run?.output?.skill_matches?.length&&run?.output?.projects&&<p>{run.output.projects.length?'Selected projects: '+run.output.projects.join(', '):'No matching projects found in the synced repositories.'}</p>}
    {resume&&<LatexEditor initialId={resume} token={token}/>}
  </section>
}

function LatexEditor({initialId,token}:{initialId:string;token:string}){
  const [id,setId]=useState(initialId),[source,setSource]=useState(''),[saved,setSaved]=useState('')
  const [preview,setPreview]=useState(''),[compiled,setCompiled]=useState(''),[message,setMessage]=useState(''),[saving,setSaving]=useState(false)
  async function request(id:string,action:string,tex?:string,signal?:AbortSignal){
    const r=await fetch('/api/v1/resumes/'+id+'/'+action,{method:tex===undefined?'GET':'POST',
      headers:{Authorization:'Bearer '+token,'Content-Type':'application/json'},signal,body:tex===undefined?undefined:JSON.stringify({tex})})
    if(!r.ok)throw new Error((await r.json()).detail || 'Could not compile résumé.')
    return r
  }
  useEffect(()=>{
    const c=new AbortController()
    void Promise.all([request(initialId,'source',undefined,c.signal).then(r=>r.text()),
      request(initialId,'download',undefined,c.signal).then(r=>r.blob())]).then(([tex,pdf])=>{
        if(c.signal.aborted)return
        setId(initialId);setSource(tex);setSaved(tex);setCompiled(tex);setPreview(URL.createObjectURL(pdf))
    }).catch(e=>{if(!c.signal.aborted)setMessage(e.message)})
    return ()=>c.abort()
  },[initialId,token])
  useEffect(()=>()=>{if(preview)URL.revokeObjectURL(preview)},[preview])
  useEffect(()=>{
    if(!source || source===compiled)return
    const c=new AbortController()
    const timer=window.setTimeout(()=>{
      setMessage('Compiling preview…')
      void request(id,'preview',source,c.signal).then(r=>r.blob()).then(blob=>{
        if(c.signal.aborted)return
        setPreview(URL.createObjectURL(blob));setCompiled(source);setMessage('Preview updated.')
      }).catch(e=>{if(!c.signal.aborted)setMessage(e.message)})
    },1000)
    return ()=>{window.clearTimeout(timer);c.abort()}
  },[id,source,compiled])
  async function save(){
    setSaving(true)
    try{const next=await (await request(id,'versions',source)).json();setId(next.id);setSaved(source);setMessage('Version saved.')}
    catch(e){setMessage((e as Error).message)}finally{setSaving(false)}
  }
  return <div><h3>Tailored résumé</h3><div className="editor-grid">
    <label>LaTeX source<textarea spellCheck={false} value={source} disabled={saving} onChange={e=>setSource(e.target.value)}/></label>
    {preview&&<iframe title="Compiled résumé preview" src={preview}/>}</div>
    <div className="actions"><button disabled={saving||source===saved||source!==compiled} onClick={()=>void save()}>Save version</button>
    {preview && source===compiled && <a download="resume.pdf" href={preview}>Download PDF</a>}</div><p role="status">{message}</p></div>
}
