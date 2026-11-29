import {useState} from 'react'

type Entry={title:string;dates:string;subtitle:string;detail:string;url:string;bullets:string[]}
type Details={headline:string;phone:string;contact_email:string|null;github_url:string;linkedin_url:string;coursework:string;projects:Entry[];achievements:Entry[];leadership:Entry[]}
type Skill={skill_name:string;proficiency:string|null;evidence:Record<string,unknown>}
export type Profile={email:string;name:string|null;graduation_year:number|null;education:{entries?:Entry[]};experience:Entry[];preferences:Record<string,unknown>;skills:Skill[];resume_details:Details}
const blank=():Entry=>({title:'',dates:'',subtitle:'',detail:'',url:'',bullets:[]})
type Field=[keyof Omit<Entry,'bullets'>,string]
function Entries({label,rows,fields,update}:{label:string;rows:Entry[];fields:Field[];update:(rows:Entry[])=>void}){
  function change(index:number,key:keyof Entry,value:string|string[]){update(rows.map((r,i)=>i===index?{...r,[key]:value}:r))}
  return <section className="card space"><h2>{label}</h2>{rows.map((row,i)=><fieldset key={i}><legend>{row.title || 'New entry'}</legend>
    {fields.map(([key,name])=><label key={key}>{name}<input type={key==='url'?'url':'text'} value={row[key]||''} onChange={e=>change(i,key,e.target.value)}/></label>)}
    <label>Bullet points (one per line)<textarea rows={3} value={(row.bullets||[]).join('\n')} onChange={e=>change(i,'bullets',e.target.value.split('\n'))}/></label>
    <button type="button" className="text-button" onClick={()=>update(rows.filter((_,n)=>i!==n))}>Remove entry</button></fieldset>)}
    <button type="button" className="secondary" onClick={()=>update([...rows,blank()])}>Add entry</button></section>
}
export function ResumeProfile({initial,onSave}:{initial:Profile;onSave:(p:Profile)=>Promise<void>}){
  const [p,set]=useState(initial),[saving,setSaving]=useState(false)
  const [groups,setGroups]=useState(()=>{
    const values=new Map<string,string[]>()
    for(const skill of initial.skills){const key=String(skill.evidence.resume_group || 'Skills');values.set(key,[...(values.get(key)||[]),skill.skill_name])}
    return [...values].map(([name,skills])=>({name,text:skills.join(', ')}))
  })
  const d=p.resume_details
  const detail=(key:keyof Details,value:string|Entry[])=>set({...p,resume_details:{...d,[key]:value}})
  const contacts:Array<[keyof Pick<Details,'headline'|'phone'|'contact_email'|'github_url'|'linkedin_url'>,string,string]>=[
    ['headline','Headline or institution','text'],['phone','Phone','tel'],['contact_email','Résumé email','email'],['github_url','GitHub URL','url'],['linkedin_url','LinkedIn URL','url']]
  return <form onSubmit={async e=>{e.preventDefault();setSaving(true)
    const skills=new Map<string,Skill>()
    for(const g of groups)for(const raw of g.text.split(',')){const name=raw.trim();if(!name)continue
      const old=p.skills.find(s=>s.skill_name.toLowerCase()===name.toLowerCase())
      skills.set(name.toLowerCase(),{skill_name:name,proficiency:old?.proficiency??null,evidence:{...old?.evidence,resume_group:g.name.trim()||'Skills'}})}
    try{await onSave({...p,skills:[...skills.values()]})}finally{setSaving(false)}
  }}>
  <section className="card"><h2>Résumé contact details</h2><p>Signed in as {p.email}</p>
    <label>Name<input value={p.name||''} onChange={e=>set({...p,name:e.target.value})}/></label>
    {contacts.map(([key,label,type])=><label key={key}>{label}<input type={type} value={d[key]??p.email} onChange={e=>detail(key,e.target.value)}/></label>)}
    <label>Graduation year<input type="number" min={1900} max={2200} value={p.graduation_year??''} onChange={e=>set({...p,graduation_year:e.target.value?Number(e.target.value):null})}/></label></section>
  <Entries label="Education" rows={p.education.entries||[]} fields={ [['title','Institution'],['subtitle','Degree'],['dates','Dates'],['detail','Grade or distinction']] } update={entries=>set({...p,education:{...p.education,entries}})}/>
  <Entries label="Experience" rows={p.experience} fields={ [['title','Organization'],['subtitle','Role'],['dates','Dates'],['detail','Location']] } update={experience=>set({...p,experience})}/>
  <Entries label="Portfolio projects" rows={d.projects} fields={ [['title','Project'],['url','Repository URL'],['subtitle','Technologies'],['dates','Dates']] } update={v=>detail('projects',v)}/>
  <section className="card space"><h2>Technical skills</h2>{groups.map((g,i)=><fieldset key={i}><label>Category<input value={g.name} onChange={e=>setGroups(groups.map((x,j)=>j===i?{...x,name:e.target.value}:x))}/></label>
    <label>Skills (comma separated)<textarea value={g.text} onChange={e=>setGroups(groups.map((x,j)=>j===i?{...x,text:e.target.value}:x))}/></label>
    <button type="button" className="text-button" onClick={()=>setGroups(groups.filter((_,j)=>i!==j))}>Remove category</button></fieldset>)}
    <button type="button" className="secondary" onClick={()=>setGroups([...groups,{name:'',text:''}])}>Add category</button>
    <label>Relevant coursework<textarea value={d.coursework} onChange={e=>detail('coursework',e.target.value)}/></label></section>
  <Entries label="Achievements" rows={d.achievements} fields={ [['title','Achievement'],['dates','Year']] } update={v=>detail('achievements',v)}/>
  <Entries label="Leadership and extracurricular" rows={d.leadership} fields={ [['title','Activity'],['dates','Dates']] } update={v=>detail('leadership',v)}/>
  <button className="primary space" disabled={saving}>{saving?'Saving…':'Save profile'}</button></form>
}
