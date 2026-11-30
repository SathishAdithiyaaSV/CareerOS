import {useState} from 'react'
import {Icon} from './Icon'
import './landing.css'

const stages=['Projects','Résumé','Interview'] as const
const features=[
  {icon:'Projects',title:'Find your strongest evidence',text:'Connect GitHub. CareerOS reads your project READMEs and matches demonstrated skills to each job description.'},
  {icon:'Resumes',title:'Make the résumé yours',text:'Choose a role to generate a tailored draft. Edit the LaTeX, preview your changes, and download the PDF.'},
  {icon:'Calendar',title:'Keep up with every round',text:'Connect Gmail to track recruiter updates, interview dates, and assessment links alongside your applications.'},
] as const

function ApplicationPreview(){
  const [stage,setStage]=useState<typeof stages[number]>('Résumé')
  return <section className="landing-preview" aria-label="Interactive example application">
    <div className="sample-top"><span className="sample-light"/> Application preview</div>
    <div className="file-scene">
      <div className="folder-back" aria-hidden="true"/>
      <div className="sheet-under" aria-hidden="true"/>
      <div className="sample-sheet" key={stage} aria-live="polite">
        <div className="paper-meta"><span>APPLICATION FILE</span><Icon name={stage==='Résumé'?'Resumes':stage==='Interview'?'Calendar':'Projects'}/></div>
        <h2>Backend Engineer</h2><div className="paper-rule"/>
        <strong>{stage==='Résumé'?'Selected project':stage==='Projects'?'Repository evidence':'Technical interview'}</strong>
        <h3>{stage==='Interview'?'Systems design · Round 1':'Distributed task queue'}</h3>
        <p>{stage==='Résumé'?'Built a Python worker that retries failed jobs and records task progress in PostgreSQL.':stage==='Projects'?'README skills matched to the role: Python, PostgreSQL, and background jobs.':'Tuesday, 2:30–3:30 PM IST. The recruiter’s invitation includes a video meeting link.'}</p>
      </div>
      <div className="folder-front" aria-hidden="true"><span>CareerOS</span><i/></div>
    </div>
    <div className="preview-choices" role="group" aria-label="Preview a stage">{stages.map(s=><button key={s} aria-pressed={s===stage} onClick={()=>setStage(s)}>{s}</button>)}</div>
  </section>
}

export function Landing(){
  return <div className="landing"><div className="landing-inner">
    <header className="landing-head"><span className="brand"><span className="mark">C</span>CareerOS</span>
      <div><a className="workflow-link" href="#workflow">How it works</a><a className="login-link" href="#sign-in">Sign in <span aria-hidden="true">↗</span></a></div></header>
    <main><section className="landing-hero"><div className="landing-copy">
      <h1>Your work.<br/><em>Your next role.</em></h1>
      <p>Turn your GitHub projects into tailored résumés. Follow each application from the first job posting to the next interview in one local workspace.</p>
      <a className="landing-cta" href="#register">Create your workspace <span aria-hidden="true">→</span></a>
    </div><ApplicationPreview/></section>
    <section id="workflow" className="landing-workflow"><h2>How it works</h2><div className="feature-grid">
      {features.map(f=><article key={f.title}><Icon name={f.icon}/><h3>{f.title}</h3><p>{f.text}</p></article>)}
    </div></section></main>
  </div></div>
}
