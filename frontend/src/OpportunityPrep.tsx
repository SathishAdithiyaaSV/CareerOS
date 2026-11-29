import {useEffect, useState} from 'react'

type Prep = {status:string;current_node:string|null;error:string|null;output:{resume_id?:string;projects?:string[];skill_matches?:{title:string;required:string[];total:number}[]}|null}
type Props = {jobId:string;token:string;onTracked:()=>void}
const steps=['Application tracked','Analyzing job description','Matching GitHub projects','Writing tailored project bullets','Compiling tailored résumé','Ready']

export function OpportunityPrep({jobId,token,onTracked}:Props){
  const [run,setRun]=useState<Prep|null>(null),[resume,setResume]=useState(''),[attempt,setAttempt]=useState(0)
  const [error,setError]=useState('')
  useEffect(()=>{
    const controller=new AbortController()
    let timer:number
    const call=async(path:string,method='GET')=>{
      const r=await fetch('/api/v1'+path,{method,signal:controller.signal,headers:{Authorization:'Bearer '+token}})
      if(!r.ok)throw new Error((await r.json()).detail || 'Could not load preparation.')
      return r.json()
    }
    const fail=(e:Error)=>{if(!controller.signal.aborted)setError(e.message)}
    setError('');setRun(null)
    void call('/jobs/'+jobId+'/interest','POST').then(({run_id,resume_id})=>{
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
  const stage=steps.indexOf(run?.current_node || steps[0])
  const failed=run?.status==='FAILED'||run?.status==='CANCELLED'
  return <section className="prep"><ol aria-label="Preparation progress">{steps.map((s,i)=><li key={s} className={i<=stage?'reached':''} aria-current={i===stage?'step':undefined}>{s}</li>)}</ol>
    <p role="status">{error || run?.error || (failed?'Preparation stopped.':run?.current_node || 'Tracking application…')}</p>
    {(failed||error)&&<button onClick={()=>setAttempt(a=>a+1)}>Retry preparation</button>}
    {run?.output?.skill_matches?.map(match=><p key={match.title}><strong>{match.title}</strong> · {match.required.length}/{match.total} JD skills: {match.required.join(', ')}</p>)}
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
