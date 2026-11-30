import {ResumeProfile,type Profile} from './ResumeProfile'
import React, { useEffect, useState } from 'react'
import { createRoot } from 'react-dom/client'
import './style.css'
import {Landing} from './Landing'
import {Icon,pages} from './Icon'
import {Calendar,type CalendarEvent} from './Calendar'
import {OpportunityPrep} from './OpportunityPrep'

type Job = {id:string; company:string; title:string; location:string|null; application_url:string; source:string}
import {ApplicationCard,type Application} from './ApplicationTracker'
type Run = {id:string; workflow_type:string; status:string; created_at:string; output:unknown; error:string|null}
type Project = {id:string; title:string; description:string|null; repository_id:string|null}
type Evidence = {id:string; text:string}
type Resume = {id:string; job_id:string; version:number; checksum:string}
type Repository = {id:string;full_name:string;description:string|null;readme_text:string|null;readme_path:string|null;readme_sha:string|null;last_scanned_at:string}
type MailAccount = {connected:boolean;email:string|null;auto_sync:boolean;cloud_analysis_enabled:boolean;last_sync_at:string|null}
type RecruitmentEmail = {id:string; sender:string|null; subject:string|null; received_at:string|null; application_id:string|null; company:string|null; title:string|null; event:string|null; bucket:'matched'|'unmatched'|'unanalyzed'}

function App() {
  const [token, setToken] = useState(sessionStorage.getItem('careeros-token') || '')
  const [email,setEmail]=useState(''), [password,setPassword]=useState(''), [name,setName]=useState('')
  const [publicRoute,setPublicRoute]=useState(window.location.hash)
  const register=publicRoute==='#register'
  const [page,setPage]=useState('Overview')
  useEffect(()=>{
    const navigate=()=>{setPublicRoute(window.location.hash);setPassword('');setError('')}
    window.addEventListener('hashchange',navigate)
    return ()=>window.removeEventListener('hashchange',navigate)
  },[])
  const [events,setEvents]=useState<CalendarEvent[]>([]),[calendarLoading,setCalendarLoading]=useState(true)
  const [jobs,setJobs]=useState<Job[]>([]), [apps,setApps]=useState<Application[]>([]), [runs,setRuns]=useState<Run[]>([])
  const [profile,setProfile]=useState<Profile|null>(null)
  const [jobLink,setJobLink]=useState(''), [error,setError]=useState(''), [notice,setNotice]=useState('')
  const [projects,setProjects]=useState<Project[]>([]), [resumes,setResumes]=useState<Resume[]>([])
  const [projectTitle,setProjectTitle]=useState(''), [projectDescription,setProjectDescription]=useState(''), [selectedProject,setSelectedProject]=useState(''), [evidence,setEvidence]=useState<Evidence[]>([]), [fact,setFact]=useState('')
  const [targetJob,setTargetJob]=useState(''), [selectedProjects,setSelectedProjects]=useState<string[]>([])
  const [github,setGithub]=useState<{connected:boolean;login:string|null}>({connected:false,login:null})
  const [repositories,setRepositories]=useState<Repository[]>([])
  const [monitoring,setMonitoring]=useState<{enabled:boolean;pending_runs:number;job_boards:string[];github_daily:boolean}>({enabled:true,pending_runs:0,job_boards:[],github_daily:false})
  const [hourlyJobs,setHourlyJobs]=useState(false), [githubDaily,setGithubDaily]=useState(false)
  const [interestedJob,setInterestedJob]=useState('')
  const [mail,setMail]=useState<MailAccount>({connected:false,email:null,auto_sync:false,cloud_analysis_enabled:false,last_sync_at:null}), [messages,setMessages]=useState<RecruitmentEmail[]>([])
  const [scanSubmitting,setScanSubmitting]=useState(false)
  const [mailSyncSubmitting,setMailSyncSubmitting]=useState(false)

  const [refreshing,setRefreshing]=useState(false),[submitting,setSubmitting]=useState(false)
  const [discoverSubmitting,setDiscoverSubmitting]=useState(false),[linkSubmitting,setLinkSubmitting]=useState(false)

  const [writes,setWrites]=useState(0)
  async function api<T>(path:string, options:RequestInit = {}):Promise<T> {
    const writing=Boolean(options.method && options.method!=='GET')
    if(writing)setWrites(n=>n+1)
    try {
    const response = await fetch('/api/v1'+path,{...options,headers:{'Content-Type':'application/json',...(token ? {Authorization:`Bearer ${token}`} : {}),...options.headers}})
    if (response.status===401 && token && sessionStorage.getItem('careeros-token')===token) {
      sessionStorage.removeItem('careeros-token'); history.replaceState(null,'','#sign-in');setPublicRoute('#sign-in'); setToken(''); throw new Error('Your session expired. Sign in again.')
    }
    if (!response.ok) { const body=await response.json().catch(()=>({})); throw new Error(typeof body.detail==='string'?body.detail:`Request failed (${response.status})`) }
    if (response.status === 204) return undefined as T
    return await response.json()
    } finally { if(writing)setWrites(n=>n-1) }
  }
  async function refresh() {
    if(page==='Calendar')void api<CalendarEvent[]>('/calendar').then(setEvents).catch(e=>setError(e.message))
    try { const [j,a,r,p,pr,re,gh,repo,monitor,ma,mr]=await Promise.all([api<Job[]>('/jobs'),api<Application[]>('/applications'),api<Run[]>('/runs'),api<Profile>('/profile'),api<Project[]>('/projects'),api<Resume[]>('/resumes'),api<{connected:boolean;login:string|null}>('/profile/github'),api<Repository[]>('/projects/repositories'),api<{enabled:boolean;pending_runs:number;job_boards:string[];github_daily:boolean}>('/monitoring/config'),api<MailAccount>('/email/account'),api<RecruitmentEmail[]>('/email/messages')]); setJobs(j);setApps(a);setRuns(r);setProfile(p);setProjects(pr);setResumes(re);setGithub(gh);setRepositories(repo);setMonitoring(monitor);setHourlyJobs(monitor.job_boards.length>0);setGithubDaily(monitor.github_daily);setMail(ma);setMessages(mr);setError('') } catch(e){setError((e as Error).message)}
  }
  const lastDiscovery=runs.find(r=>r.workflow_type==='job_discovery')
  const discoveryResult=lastDiscovery?.output as {processed?:number;failed_boards?:string[]} | null
  const discovering=runs.some(r=>r.workflow_type==='job_discovery'&&['PENDING','RUNNING'].includes(r.status))
  useEffect(()=>{
    if(!token || page!=='Opportunities' || !discovering)return
    const timer=window.setInterval(()=>void refresh(),3000)
    return ()=>window.clearInterval(timer)
  },[token,page,discovering])
  useEffect(()=>{if(token) void refresh()},[token])
  useEffect(()=>{if(token && selectedProject) api<{evidence:Evidence[]}>(`/projects/${selectedProject}`).then(result=>setEvidence(result.evidence)).catch(e=>setError((e as Error).message));else setEvidence([])},[token,selectedProject])
  useEffect(()=>{
    if(!token || page!=='Projects') return
    let active=true
    const poll=()=>{void Promise.all([api<Run[]>('/runs'),api<Project[]>('/projects'),api<Repository[]>('/projects/repositories'),api<{connected:boolean;login:string|null}>('/profile/github')]).then(([nextRuns,nextProjects,nextRepositories,nextGithub])=>{if(active){setRuns(nextRuns);setProjects(nextProjects);setRepositories(nextRepositories);setGithub(nextGithub)}}).catch(e=>{if(active)setError((e as Error).message)})}
    poll()
    const timer=window.setInterval(poll,3000)
    return ()=>{active=false;window.clearInterval(timer)}
  },[token,page])
  useEffect(()=>{
    if(!token || page!=='Email') return
    let active=true
    const poll=()=>{void Promise.all([api<Run[]>('/runs'),api<MailAccount>('/email/account'),api<RecruitmentEmail[]>('/email/messages')]).then(([nextRuns,nextMail,nextReviews])=>{if(active){setRuns(nextRuns);setMail(nextMail);setMessages(nextReviews)}}).catch(e=>{if(active)setError((e as Error).message)})}
    poll()
    const timer=window.setInterval(poll,3000)
    return ()=>{active=false;window.clearInterval(timer)}
  },[token,page])
  useEffect(()=>{
    if(!token || page!=='Applications')return
    let active=true
    const load=()=>void api<Application[]>('/applications').then(rows=>{if(active)setApps(rows)}).catch(e=>{if(active)setError((e as Error).message)})
    load()
    const timer=window.setInterval(load,5000)
    return ()=>{active=false;window.clearInterval(timer)}
  },[token,page])
  useEffect(()=>{
    if(!token || page!=='Calendar')return
    let active=true
    let timer:number
    setEvents([]);setCalendarLoading(true)
    const load=async()=>{
      try{const data=await api<CalendarEvent[]>('/calendar');if(active)setEvents(data)}
      catch(e){if(active)setError((e as Error).message)}
      finally{if(active){setCalendarLoading(false);timer=window.setTimeout(load,5000)}}
    }
    void load()
    return ()=>{active=false;window.clearTimeout(timer)}
  },[token,page])
  async function authenticate(e:React.FormEvent) {e.preventDefault();setSubmitting(true);try{const result=await api<{access_token:string}>(register?'/auth/register':'/auth/login',{method:'POST',body:JSON.stringify(register?{email,password,name:name || null}:{email,password})});sessionStorage.setItem('careeros-token',result.access_token);history.replaceState(null,'',location.pathname+location.search);setPublicRoute('');setPage('Overview');setToken(result.access_token);setPassword('');setError('')}catch(e){setError((e as Error).message)}finally{setSubmitting(false)}}
  async function action(fn:()=>Promise<unknown>, success:string){try{setError('');await fn();setNotice(success);await refresh()}catch(e){setError((e as Error).message)}}
  async function download(id:string, format:'download'|'source') {try{const response=await fetch(`/api/v1/resumes/${id}/${format}`,{headers:{Authorization:`Bearer ${token}`}});if(!response.ok)throw new Error(`Download failed (${response.status})`);const url=URL.createObjectURL(await response.blob());const link=document.createElement('a');link.href=url;link.download=format==='source'?'resume.tex':'resume.pdf';link.click();URL.revokeObjectURL(url)}catch(e){setError((e as Error).message)}}
  if(!token && !register && publicRoute!=='#sign-in')return <Landing/>
  if(!token) return <main className="auth"><div className="auth-card"><a className="brand" href="#" aria-label="CareerOS home"><span className="mark">C</span> CareerOS</a><h1>{register?'Create your account':'Sign in'}</h1><form onSubmit={authenticate}>{register&&<label>Name<input value={name} onChange={e=>setName(e.target.value)} autoComplete="name"/></label>}<label>Email<input type="email" required value={email} onChange={e=>setEmail(e.target.value)} autoComplete="email"/></label><label>Password<input type="password" required minLength={register?12:1} value={password} onChange={e=>setPassword(e.target.value)} autoComplete={register?'new-password':'current-password'}/></label>{error&&<p className="error" role="alert">{error}</p>}<button className="primary" disabled={submitting} aria-busy={submitting}>{submitting?'Please wait…':register?'Create account':'Sign in'}</button></form><a className="text-button" href={register?'#sign-in':'#register'}>{register?'Already have an account? Sign in':'New here? Create an account'}</a></div></main>
  const activeApps=apps.filter(a=>!['REJECTED','WITHDRAWN','EXPIRED','ACCEPTED','SELECTED'].includes(a.status))
  const scanRuns=runs.filter(r=>r.workflow_type==='github_scan')
  const pendingScans=scanRuns.filter(r=>['PENDING','RUNNING'].includes(r.status))
  const latestScan=scanRuns[0]
  const reconnectGitHub=github.connected && latestScan?.error?.startsWith('Reconnect GitHub')
  const scanSummary=latestScan?.output as {indexed?:number;index_failed?:number}|null
  const mailRuns=runs.filter(r=>r.workflow_type==='gmail_sync')
  const pendingMail=mailRuns.filter(r=>['PENDING','RUNNING'].includes(r.status))
  const latestMail=mailRuns[0]
  return <div className="shell">{writes>0&&<div className="request-progress" role="status" aria-label="Request in progress"/>}<aside><div className="brand"><span className="mark">C</span> CareerOS</div><nav aria-label="Workspace">{pages.map(n=><button key={n} aria-current={page===n?'page':undefined} className={page===n?'selected':''} onClick={()=>{setPage(n);setNotice('')}}><Icon name={n}/>{n}</button>)}</nav><div className="sidebar-bottom"><strong>{profile?.name || profile?.email}</strong><button className="text-button" onClick={()=>{sessionStorage.removeItem('careeros-token');setToken('')}}>Sign out</button></div></aside><main className="content"><header><div><h1>{page}</h1></div><button className="secondary refresh" aria-busy={refreshing} disabled={refreshing} onClick={()=>{setRefreshing(true);void refresh().finally(()=>setRefreshing(false))}}><Icon name="Refresh"/>{refreshing?'Refreshing…':'Refresh'}</button></header>{error&&<div className="banner error" role="alert">{error}</div>}{notice&&<div className="banner" role="status">{notice}</div>}
  {page==='Overview'&&<><div className="metrics"><div><span>Opportunities</span><strong>{jobs.length}</strong><small>Saved from job boards</small></div><div><span>Active applications</span><strong>{activeApps.length}</strong><small>In your pipeline</small></div><div><span>Recent runs</span><strong>{runs.length}</strong><small>Discovery activity</small></div></div><div><section className="card"><div className="section-head"><div><h2>Recent opportunities</h2><p>Explore roles from your connected boards.</p></div><button className="text-button" onClick={()=>setPage('Opportunities')}>View all</button></div>{jobs.slice(0,4).map(j=><div className="row" key={j.id}><div><strong>{j.title}</strong><p>{j.company} · {j.location || 'Location not specified'}</p></div><span className="badge">{j.source}</span></div>)}{!jobs.length&&<p className="empty">No opportunities yet. Use Discover jobs in Opportunities to begin.</p>}</section></div></>}
  {page==='Opportunities'&&<><div className="tools-grid"><section className="card"><h2>Discover jobs</h2><p>Search Google Careers and public boards from Stripe, Palantir, and OpenAI.</p>
    <button className="primary" disabled={discovering||discoverSubmitting} aria-busy={discovering||discoverSubmitting} onClick={()=>{setDiscoverSubmitting(true);void action(()=>api('/jobs/discover',{method:'POST',body:'{}'}),'Discovery requested.').finally(()=>setDiscoverSubmitting(false))}}>{discovering||discoverSubmitting?'Discovering…':'Discover jobs'}</button>
    <p role="status">{discovering?'Checking company career sites…':lastDiscovery?.error || (discoveryResult?.processed!=null?`Last scan processed ${discoveryResult.processed} postings.`:'')}
      {Boolean(discoveryResult?.failed_boards?.length) && ' Some sources were unavailable. See Activity for details.'}</p></section>
    <section className="card space"><h2>Track a job link</h2><form className="inline" onSubmit={e=>{
      e.preventDefault();setLinkSubmitting(true);void action(async()=>{await api('/jobs/track-link',{method:'POST',body:JSON.stringify({url:jobLink.trim()})});setJobLink('');setPage('Applications')},'Job added to your tracker.').finally(()=>setLinkSubmitting(false))
    }}><input type="url" required aria-label="Job posting URL" placeholder="Paste a job posting URL" value={jobLink} onChange={e=>setJobLink(e.target.value)}/><button className="primary" disabled={linkSubmitting} aria-busy={linkSubmitting}>{linkSubmitting?'Tracking…':'Track job'}</button></form></section></div><section className="card space"><div className="section-head"><h2>All opportunities</h2><span className="badge">{jobs.length} {jobs.length===1?'role':'roles'}</span></div>{jobs.map(j=><div key={j.id} className="opportunity"><div className="row"><div><strong><a href={j.application_url} target="_blank" rel="noreferrer">{j.title}</a></strong><p>{j.company} · {j.location || 'Location not specified'}</p></div>
    <button className="interest" aria-expanded={interestedJob===j.id} onClick={()=>setInterestedJob(interestedJob===j.id?'':j.id)}><Icon name={interestedJob===j.id?'Close':'Spark'}/>{interestedJob===j.id?'Close details':'I’m interested'}</button></div>
    {interestedJob===j.id&&<OpportunityPrep jobId={j.id} token={token} onTracked={()=>void refresh()}/>}</div>)}{!jobs.length&&<p className="empty">No opportunities found yet.</p>}</section></>}
  {page==='Calendar'&&<Calendar events={events} loading={calendarLoading}/>}
  {page==='Applications'&&<>{apps.map(app=><ApplicationCard key={app.id} app={app}
    update={async(status,note)=>{const next=await api<Application>(`/applications/${app.id}`,{method:'PATCH',body:JSON.stringify({status,note,manual:true,confirmed:true})});setApps(prev=>prev.map(a=>a.id===app.id?{...a,status:next.status}:a));await refresh()}}
    untrack={async()=>{await api(`/applications/${app.id}`,{method:'DELETE'});setApps(prev=>prev.filter(a=>a.id!==app.id))}}/>)}
    {!apps.length&&<p className="empty">No tracked applications yet. Choose “I’m interested” on an opportunity.</p>}</>}
  {page==='Projects'&&<><section className="card space"><h2>GitHub connection</h2><p>{github.connected?`Connected as ${github.login}. Repository sync and skill indexing start automatically when you connect.`:'Connect GitHub to extract skills from your public repository READMEs with Gemini and save their embeddings locally.'}</p>{github.connected&&!reconnectGitHub?<button className="secondary" onClick={()=>void action(()=>api('/profile/github',{method:'DELETE'}),'Local connection removed. Revoke access on GitHub separately.')}>Disconnect</button>:<button className="secondary" onClick={()=>{const popup=window.open('about:blank','_blank');if(!popup){setError('Allow pop-ups to connect GitHub.');return}void api<{authorization_url:string}>('/profile/github/connect',{method:'POST'}).then(result=>{popup.location.href=result.authorization_url;setNotice('Complete consent in the new window. Sync starts automatically. ')}).catch(e=>{popup.close();setError((e as Error).message)})}}>{reconnectGitHub?'Reconnect GitHub':'Connect GitHub'}</button>}</section><div className="grid space"><section className="card"><h2>Add a project</h2><form onSubmit={e=>{e.preventDefault();void action(async()=>{await api('/projects',{method:'POST',body:JSON.stringify({title:projectTitle,description:projectDescription || null})});setProjectTitle('');setProjectDescription('')},'Project saved.')}}><label>Project name<input required maxLength={200} value={projectTitle} onChange={e=>setProjectTitle(e.target.value)}/></label><label>Description<input value={projectDescription} onChange={e=>setProjectDescription(e.target.value)}/></label><button className="primary">Add project</button></form></section><section className="card"><h2>Confirmed evidence</h2><p>Select a project and add exact statements you want to use on a resume.</p><label>Project<select value={selectedProject} onChange={e=>setSelectedProject(e.target.value)}><option value="">Select a project</option>{projects.map(p=><option key={p.id} value={p.id}>{p.title}</option>)}</select></label>{selectedProject&&<><ul>{evidence.map(item=><li key={item.id}>{item.text}</li>)}</ul><form onSubmit={e=>{e.preventDefault();void action(async()=>{await api(`/projects/${selectedProject}/evidence`,{method:'POST',body:JSON.stringify({text:fact})});setFact('');const result=await api<{evidence:Evidence[]}>(`/projects/${selectedProject}`);setEvidence(result.evidence)},'Evidence saved.')}}><label>Confirmed statement<input required maxLength={500} value={fact} onChange={e=>setFact(e.target.value)}/></label><button className="primary">Add evidence</button></form></>}</section></div></>}
  {page==='Resumes'&&<><section className="card"><h2>Create a resume</h2><p>Choose a target job and up to four projects. Content uses your exact saved statements; automated tailoring is not yet available.</p><form onSubmit={e=>{e.preventDefault();void action(()=>api(`/resumes/generate/${targetJob}`,{method:'POST',body:JSON.stringify({project_ids:selectedProjects})}),'Resume generation queued. Refresh Activity to check progress.')}}><label>Target job<select required value={targetJob} onChange={e=>setTargetJob(e.target.value)}><option value="">Select a job</option>{jobs.map(j=><option key={j.id} value={j.id}>{j.title} · {j.company}</option>)}</select></label><fieldset><legend>Projects (select 1–4)</legend>{projects.map(project=><label className="check" key={project.id}><input type="checkbox" checked={selectedProjects.includes(project.id)} disabled={!selectedProjects.includes(project.id)&&selectedProjects.length>=4} onChange={e=>setSelectedProjects(e.target.checked?[...selectedProjects,project.id]:selectedProjects.filter(id=>id!==project.id))}/>{project.title}</label>)}</fieldset><button className="primary" disabled={!targetJob||!selectedProjects.length}>Generate resume</button></form></section><section className="card space"><h2>Saved versions</h2>{resumes.map(resume=>{const job=jobs.find(j=>j.id===resume.job_id);return <div className="row" key={resume.id}><div><strong>{job?.title || 'Job'} · version {resume.version}</strong><p>{job?.company}</p></div><div className="actions"><button className="secondary" onClick={()=>void download(resume.id,'download')}>PDF</button><button className="secondary" onClick={()=>void download(resume.id,'source')}>LaTeX</button></div></div>})}{!resumes.length&&<p className="empty">No resumes generated yet.</p>}</section></>}
  {page==='Profile'&&profile&&<ResumeProfile key={profile.email} initial={profile} onSave={p=>action(()=>api('/profile',{method:'PUT',body:JSON.stringify(p)}),'Profile saved. Prepared résumés will use these details.')}/>}
  {page==='Activity'&&<><section className="card"><h2>Recent runs</h2>{runs.map(r=><div className="row" key={r.id}><div><strong>{r.workflow_type.replaceAll('_',' ')}</strong><p>{new Date(r.created_at).toLocaleString()}</p>{r.error&&<p className="error">{r.error}</p>}{r.output!=null&&<details><summary>View result</summary><pre className="readme">{JSON.stringify(r.output,null,2)}</pre></details>}</div><span className="badge">{r.status.replaceAll('_',' ')}</span></div>)}{!runs.length&&<p className="empty">No activity yet.</p>}</section></>}
  {page==='Projects'&&<section className="card space"><div className="section-head"><div><h2>Your projects</h2><p>GitHub repositories appear here as projects. Confirm individual facts before using them in resumes.</p></div><span className="badge">{projects.length} projects</span></div>{projects.map(project=><div className="row" key={project.id}><div><strong>{project.title}</strong><p>{project.description || 'No description yet'}</p></div><span className="badge">{project.repository_id?'GitHub':'Manual'}</span></div>)}{!projects.length&&<p className="empty">No projects yet. Connect GitHub to import repositories, or add a project above.</p>}</section>}
  {page==='Projects'&&github.connected&&<section className="card space"><div className="section-head"><div><h2>GitHub repositories</h2><p>Scans up to 500 owned public, non-fork, active repositories. README content is untrusted source material.</p></div><button className="secondary" disabled={scanSubmitting||pendingScans.length>0} onClick={()=>{setScanSubmitting(true);void action(()=>api('/projects/scan',{method:'POST'}),'GitHub sync requested. This page updates automatically.').finally(()=>setScanSubmitting(false))}}>{scanSubmitting||pendingScans.length?'Syncing…':'Sync GitHub'}</button></div><div className="sync-status" role="status" aria-live="polite">{pendingScans.length?<><span className="spinner" aria-hidden="true"/> Syncing or queued · {pendingScans.length} {pendingScans.length===1?'run':'runs'} pending. Fetching READMEs and indexing project skills.</>:latestScan?<>{latestScan.status==='COMPLETED'?'Last sync completed':'Last sync: '+latestScan.status.replaceAll('_',' ')}{scanSummary?.indexed!=null && ' · '+scanSummary.indexed+' repositories indexed'}{Boolean(scanSummary?.index_failed) && ' · '+scanSummary?.index_failed+' indexing failures (sync again to retry)'}{latestScan.error&&' · '+latestScan.error}</>:'No GitHub sync started yet.'}</div>{repositories.map(repo=><details className="row" key={repo.id}><summary><strong>{repo.full_name}</strong> · {repo.description || 'No description'}</summary><p>Scanned {new Date(repo.last_scanned_at).toLocaleString()} · {repo.readme_path || 'No README'} {repo.readme_sha&&`· ${repo.readme_sha.slice(0,12)}`}</p>{repo.readme_text&&<pre className="readme">{repo.readme_text}</pre>}{repo.readme_text&&<button className="secondary" onClick={()=>void action(()=>api(`/projects/repositories/${repo.id}/analyze`,{method:'POST'}),'README analysis queued. Review suggestions in Activity.')}>Analyze README with Gemini</button>}</details>)}{!repositories.length&&<p className="empty">No repositories scanned yet.</p>}</section>}
  {page==='Email'&&<>
    <section className="card"><h2>Gmail</h2>
      <p>Only new inbox messages classified locally as job related are eligible for matching. Automatic matching shares the message and your application list with Gemini.</p>
      {mail.connected?<><p>{mail.email}</p><div className="actions">
        <button className="secondary" onClick={()=>{
          const enable=!(mail.cloud_analysis_enabled && mail.auto_sync)
          void action(()=>api('/email/account',{method:'PATCH',body:JSON.stringify({auto_sync:enable,cloud_analysis_enabled:enable})}),enable?'Automatic matching enabled.':'Automatic matching paused.')
        }}>{mail.cloud_analysis_enabled && mail.auto_sync?'Pause automatic matching':'Enable automatic matching'}</button>
        {latestMail?.error?.includes('history expired')&&<button onClick={()=>{if(window.confirm('Skip the expired Gmail history and resume from now?'))void action(()=>api('/email/start-from-now',{method:'POST'}),'Gmail checkpoint reset.')}}>Resume from now</button>}
        {latestMail?.status==='FAILED'&&<button disabled={mailSyncSubmitting || pendingMail.length>0} onClick={()=>{setMailSyncSubmitting(true);void action(()=>api('/email/sync',{method:'POST'}),'Sync queued.').finally(()=>setMailSyncSubmitting(false))}}>Retry sync</button>}
        <button className="text-button" onClick={()=>void action(()=>api('/email/account',{method:'DELETE'}),'Gmail disconnected.')}>Disconnect</button>
      </div><p role="status">{pendingMail.length?'Syncing new messages…':latestMail?.error || (mail.last_sync_at?'Last synced '+new Date(mail.last_sync_at).toLocaleString()+(mail.auto_sync?' · Checks every minute':''):'Waiting for first sync')}</p></>:<button className="primary" onClick={()=>{const popup=window.open('about:blank','_blank');if(!popup){setError('Allow pop-ups to connect Gmail.');return}void api<{authorization_url:string}>('/email/connect',{method:'POST'}).then(result=>{popup.location.href=result.authorization_url;setNotice('Complete Gmail consent in the new window, then refresh.')}).catch(e=>{popup.close();setError((e as Error).message)})}}>Connect Gmail</button>}</section>
    {(['matched','unmatched','unanalyzed'] as const).map(bucket=>{
      const items=messages.filter(m=>m.bucket===bucket)
      if(bucket==='unanalyzed'&&!items.length)return null
      return <section className="card space" key={bucket}><h2>{{matched:'Application emails',unmatched:'Unmatched recruitment emails',unanalyzed:'Previously received without a match decision'}[bucket]}</h2>
        {items.map(m=><article className="row" key={m.id}><div><strong>{m.subject || '(No subject)'}</strong>
          <p>{[m.company,m.title,m.event?.replaceAll('_',' ')].filter(Boolean).join(' · ')}</p>
          <small>{m.sender} {m.received_at && ' · '+new Date(m.received_at).toLocaleString()}</small>
        </div></article>)}
        {items.length===0&&<p>No {bucket} emails yet.</p>}
      </section>
    })}
  </>}
  {page==='Overview'&&<section className="card space"><div className="section-head"><div><h2>Background work {monitoring.enabled?'enabled':'stopped'}</h2><p>{monitoring.pending_runs} pending or active runs. Stopping requests cancellation; workers acknowledge it at a checkpoint.</p></div><button className="secondary" onClick={()=>void action(()=>api(monitoring.enabled?'/monitoring/kill-switch':'/monitoring/resume',{method:'POST'}),monitoring.enabled?'Stop requested. Check Activity for acknowledgements.':'Background work resumed.')}>{monitoring.enabled?'Stop background work':'Resume background work'}</button></div></section>}
  {page==='Overview'&&<section className="card space"><h2>Monitoring schedule</h2><p>Opt in to hourly career-site discovery and daily GitHub scans. The worker and scheduler must be running.</p><form onSubmit={e=>{e.preventDefault();void action(()=>api('/monitoring/config',{method:'PATCH',body:JSON.stringify({catalog_enabled:hourlyJobs,github_daily:githubDaily})}),'Monitoring schedule saved.')}}><label className="check"><input type="checkbox" checked={hourlyJobs} onChange={e=>setHourlyJobs(e.target.checked)}/>Discover company jobs hourly</label><label className="check"><input type="checkbox" checked={githubDaily} onChange={e=>setGithubDaily(e.target.checked)}/>Scan connected GitHub daily</label><button className="primary">Save schedule</button></form></section>}
  </main></div>
}

createRoot(document.getElementById('root')!).render(<React.StrictMode><App/></React.StrictMode>)
