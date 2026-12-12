import {useState,useEffect,useRef,type FormEvent} from 'react'
import {createRoot} from 'react-dom/client'
import {createUserWithEmailAndPassword,sendEmailVerification,sendPasswordResetEmail,signInWithEmailAndPassword,signOut,type Auth} from 'firebase/auth'
import {connect,api,me,type Session} from './api'
import {accountError,authFailure,restoreWorkspace,saveAndRefresh,type Mode} from './account'
import './styles.css'
import SwarmStage from './SwarmStage'
import {sample} from './sample'
import Buyer from './Buyer'
import Supplier from './Supplier'

function Brand(){return <span className="sam-brand"><svg width="31" height="31" viewBox="0 0 32 32" fill="none" aria-hidden="true"><path d="M25 7H12a5 5 0 0 0 0 10h8a4 4 0 0 1 0 8H6" stroke="currentColor" strokeWidth="5" strokeLinecap="round"/><circle cx="25" cy="7" r="4" fill="#e69341"/></svg>Samanvaya</span>}
function Login({auth,ready}:{auth:Auth,ready:()=>void}){
  const [mode,setMode]=useState<Mode>(auth.currentUser?'verify':'login')
  const [email,setEmail]=useState(auth.currentUser?.email??'')
  const [password,setPassword]=useState('')
  const [notice,setNotice]=useState('')
  const [busy,setBusy]=useState(false)
  const generation=useRef(0)
  const heading=useRef<HTMLHeadingElement>(null)
  const [compact,setCompact]=useState(()=>matchMedia('(max-width:850px)').matches)

  useEffect(()=>{
    const media=matchMedia('(max-width:850px)')
    const resize=()=>setCompact(media.matches)
    media.addEventListener('change',resize)
    return ()=>media.removeEventListener('change',resize)
  },[])
  useEffect(()=>{if(generation.current)heading.current?.focus()},[mode])

  function change(next:Mode){
    generation.current++
    setNotice('')
    setPassword('')
    setMode(next)
  }
  async function back(){
    if(mode==='verify'){
      setBusy(true)
      try{await signOut(auth)}
      catch{setNotice('Unable to sign out. Please try again.');return}
      finally{setBusy(false)}
    }
    change('login')
  }
  async function submit(e:FormEvent){
    e.preventDefault()
    if(busy)return
    const request=generation.current
    const current=()=>request===generation.current
    let step:Mode|'delivery'=mode
    setBusy(true)
    setNotice('')
    try{
      if(mode==='reset'){
        await sendPasswordResetEmail(auth,email.trim())
        if(current())setNotice('Check your inbox for a password reset link.')
        return
      }
      if(mode==='verify'){
        const user=auth.currentUser!
        await user.reload()
        if(!user.emailVerified){setNotice('Open the verification link in your email first.');return}
        await user.getIdToken(true)
      }else{
        const action=mode==='signup'?createUserWithEmailAndPassword:signInWithEmailAndPassword
        const {user}=await action(auth,email.trim(),password)
        // Firebase also persists a successful sign-in, even if the user left the form.
        if(!current()){await signOut(auth);return}
        if(!user.emailVerified){
          step='delivery'
          change('verify')
          await sendEmailVerification(user)
          return
        }
      }
      if(current())ready()
    }catch(error){
      if(current()||step==='delivery')setNotice(authFailure(step,error))
    }finally{setBusy(false)}
  }
  async function resend(){
    setBusy(true)
    setNotice('')
    try{
      await sendEmailVerification(auth.currentUser!)
      setNotice('Verification email sent. Check your inbox.')
    }catch(error){setNotice(authFailure('delivery',error))}
    finally{setBusy(false)}
  }

  const FormHeading=compact?'h1':'h2'
  const entry=<div key="entry" className="sam-entry"><form className="sam-form" onSubmit={submit}>
    <FormHeading ref={heading} tabIndex={-1}>{{login:'Welcome back',signup:'Create your workspace',verify:'Check your inbox',reset:'Reset your password'}[mode]}</FormHeading>
    <p>{mode==='verify'?'Verify '+email+' using your email link, then return here to continue.':mode==='signup'?'Your workspace starts private. You can add buyers and suppliers later.':mode==='reset'?'Enter the email address for your account.':'Sign in to your sourcing workspace.'}</p>
    {mode!=='verify'&&<label>Email address<input type="email" required readOnly={busy} autoComplete="email" value={email} onChange={e=>setEmail(e.target.value)} placeholder="you@company.com"/></label>}
    {(mode==='login'||mode==='signup')&&<label>Password<input type="password" required readOnly={busy} minLength={mode==='signup'?10:1} autoComplete={mode==='login'?'current-password':'new-password'} value={password} onChange={e=>setPassword(e.target.value)} placeholder={mode==='signup'?'At least 10 characters':'Enter your password'}/></label>}
    {notice&&<div role="alert">{notice}</div>}
    <button disabled={busy}>{busy?'Please wait…':{login:'Sign in',signup:'Create account',reset:'Send reset link',verify:'I’ve verified my email'}[mode]}</button>
    {mode==='verify'&&<button type="button" disabled={busy} className="sam-link" onClick={resend}>Resend verification email</button>}
    {mode==='login'?<div className="sam-links"><button type="button" onClick={()=>change('signup')}>Create account</button><button type="button" onClick={()=>change('reset')}>Forgot password?</button></div>:<button type="button" disabled={busy&&mode==='verify'} className="sam-link" onClick={back}>Back to sign in</button>}
  </form></div>
  const story=<div key="story" className="sam-story"><Brand/>
    <div className="sam-lead"><h1>Meet your sourcing team<span>.</span></h1>
    <p>Watch the manager assign checks, compare offers and trace each answer to supplier records.</p></div>
    <SwarmStage events={sample} sample/>
  </div>
  return <main className="sam-login">{compact?[entry,story]:[story,entry]}</main>
}

type Member={uid:string,roles:string[],supplier_ids:string[]}
type Section='workspace'|'name'|'members'

function Account({session:s,select}:{session:Session,select:(s:Session)=>void}){
  const admin=s.roles.includes('admin')
  const [members,setMembers]=useState<Member[]|null>([])
  const [name,setName]=useState(s.workspace_name)
  const [role,setRole]=useState('buyer')
  const [notice,setNotice]=useState<{section:Section,text:string}>()
  const [loading,setLoading]=useState(admin)
  const [saving,setSaving]=useState(false)
  const [switching,setSwitching]=useState(false)
  const selection=useRef(0)
  const status=useRef<HTMLDivElement>(null)
  const locked=saving||switching

  async function refreshMembers(){
    try{setMembers(await api<Member[]>(s,'/members'))}
    catch(error){setMembers(null);throw error}
  }
  async function loadMembers(){
    setLoading(true)
    setNotice(undefined)
    try{await refreshMembers()}
    catch(error){setNotice({section:'members',text:accountError(error)})}
    finally{setLoading(false)}
  }
  // The parent remounts this page on workspace changes, but not after a rename.
  useEffect(()=>{if(admin)void loadMembers()},[admin])
  useEffect(()=>{status.current?.scrollIntoView({block:'nearest'})},[notice])
  function feedback(section:Section){
    return notice?.section===section&&<div ref={status} role="status" className="sam-notice">{notice.text}</div>
  }
  async function open(id?:string){
    if(saving)return
    const request=++selection.current
    setNotice(undefined)
    if(id!==undefined&&!id.trim()){
      setSwitching(false)
      setNotice({section:'workspace',text:'Enter a workspace ID.'})
      return
    }
    setSwitching(true)
    try{
      const next=await me(id?.trim())
      if(request===selection.current){
        select(next)
        setName(next.workspace_name)
      }
    }catch(error){
      if(request===selection.current)setNotice({section:'workspace',text:accountError(error)})
    }finally{
      if(request===selection.current)setSwitching(false)
    }
  }
  async function update(section:Section,action:()=>Promise<string>){
    if(locked)return
    setSaving(true)
    setNotice(undefined)
    try{setNotice({section,text:await action()})}
    catch(error){setNotice({section,text:accountError(error)})}
    finally{setSaving(false)}
  }
  function rename(){
    return saveAndRefresh(async()=>{
      const saved=await api<{name:string}>(s,'/profile',{name:name.trim()},'PUT')
      setName(saved.name)
      select({...s,workspace_name:saved.name})
    },async()=>{
      const refreshed=await me(s.workspace_id)
      select(refreshed)
      setName(refreshed.workspace_name)
    },'Workspace renamed.')
  }
  function assign(uid:string,role:string,supplier_id=''){
    return saveAndRefresh(async()=>{
      await api(s,'/members',{uid,role,supplier_id},'PUT')
    },refreshMembers,role==='remove'?'Member removed.':'Access updated.')
  }

  return <div className="sam-account"><h1>Workspace settings</h1>
    <p>{s.email} · {s.roles.join(' / ')}</p>
    <div className="sam-grid"><section className="sam-form"><h2>Account</h2>
    <label>Your user ID<input readOnly onClick={e=>e.currentTarget.select()} value={s.uid}/></label>
    <label>Current workspace ID<input readOnly onClick={e=>e.currentTarget.select()} value={s.workspace_id}/></label>
    <p>To join a team, share your user ID with its owner. Once added, enter their workspace ID below.</p>
    <form onSubmit={e=>{e.preventDefault();void open(String(new FormData(e.currentTarget).get('wid')))}}>
    <label>Workspace ID<input required name="wid"/></label><button disabled={saving}>Open workspace</button></form>
    {switching&&<p role="status">Opening workspace…</p>}
    {feedback('workspace')}
    <button type="button" disabled={saving} className="sam-link" onClick={()=>void open()}>Return to my workspace</button></section>
    {admin&&<section className="sam-form"><h2>Manage access</h2>
    <form onSubmit={e=>{e.preventDefault();void update('name',rename)}}>
    <label>Workspace name<input name="name" required minLength={2} maxLength={64} value={name} readOnly={locked} onChange={e=>setName(e.target.value)}/></label>
    <button disabled={locked}>Save name</button></form>
    {feedback('name')}
    <form onSubmit={e=>{
      e.preventDefault()
      const d=new FormData(e.currentTarget)
      const uid=String(d.get('uid')).trim()
      const supplier=role==='supplier'?String(d.get('supplier_id')).trim():''
      void update('members',()=>assign(uid,role,supplier))
    }}>
    <label>Member’s user ID<input name="uid" required/></label>
    <label>Role<select name="role" aria-describedby="role-info" value={role} onChange={e=>setRole(e.target.value)}><option value="buyer">Buyer</option><option value="supplier">Supplier</option></select></label>
    <p id="role-info">{role==='buyer'?'Buyers can view published offers.':'Suppliers can manage their assigned catalogue.'}</p>
    <label>Supplier ID for supplier access<input name="supplier_id" placeholder="e.g. mill-01"/></label>
    <p>Use a unique ID for each supplier. Reusing an ID grants access to that supplier’s existing records.</p>
    <button disabled={locked||loading}>Add or update member</button></form>
    {feedback('members')}
    {members===null?<button className="sam-link" disabled={locked||loading} onClick={loadMembers}>Reload members</button>:
    members.map(m=><div key={m.uid} className="sam-member"><span id={'member-'+m.uid}>{m.uid} · {m.roles.join(', ')} {m.supplier_ids.join(', ')}</span>{' '}
      <button className="sam-link" disabled={locked} aria-label={members.length>1?'Remove '+m.uid:undefined} aria-describedby={'member-'+m.uid}
        onClick={()=>{if(confirm('Remove access for '+m.uid+'?'))void update('members',()=>assign(m.uid,'remove'))}}>Remove</button></div>)}
    </section>}</div></div>
}

function App(){
  const [auth,setAuth]=useState<Auth>()
  const [session,setSession]=useState<Session>()
  const [error,setError]=useState('')
  const [notice,setNotice]=useState('')
  const [pending,setPending]=useState(true)
  function select(s:Session){sessionStorage.setItem('workspace',s.workspace_id);setSession(s);setNotice('')}
  async function open(){
    setPending(true)
    try{select(await me())}
    catch{setError('You’re signed in, but your workspace could not be opened. Please retry.')}
    finally{setPending(false)}
  }
  useEffect(()=>{void connect().then(async a=>{
    setAuth(a)
    if(!a||a.currentUser?.emailVerified){
      const current=sessionStorage.getItem('workspace')??''
      const restored=await restoreWorkspace(current,me)
      select(restored.session)
      setNotice(restored.notice)
    }else sessionStorage.removeItem('workspace')
  }).catch(e=>setError(accountError(e))).finally(()=>setPending(false))},[])
  async function logout(){
    await signOut(auth!)
    sessionStorage.removeItem('workspace')
    location.assign('/')
  }
  if(pending||error)return <main className="sam-loading"><Brand/><p role={error?'alert':'status'}>{error||'Opening workspace…'}</p>
    {error&&<button onClick={()=>location.reload()}>Retry</button>}
    {error&&auth?.currentUser&&<button onClick={logout}>Sign out</button>}</main>
  if(!session)return <Login auth={auth!} ready={open}/>
  const pages=[...(session.roles.includes('buyer')?['buyer']:[]),...(session.roles.includes('supplier')?['supplier']:[]),'account']
  const route=location.pathname.slice(1)
  const page=pages.includes(route)?route:pages[0]
  return <><header className="sam-bar"><div><Brand/><nav>{pages.map(id=><a key={id} href={'/'+id} aria-current={page===id?'page':undefined}>{id==='account'?'Workspace':id==='buyer'?'Buyer':'Supplier'}</a>)}</nav>
    <span className="sam-company">{auth?session.workspace_name:'Local preview'}</span>
    {auth&&<button onClick={logout}>Sign out</button>}</div></header>
    <main key={session.workspace_id} className="sam-body">
      {notice&&<div className="sam-notice" role="status">{notice}</div>}
      {page==='buyer'?<Buyer session={session}/>:page==='supplier'?<Supplier session={session}/>:<Account session={session} select={select}/>}
    </main></>
}
createRoot(document.getElementById('root')!).render(<App/>)
