import {useState,useEffect,type FormEvent} from 'react'
import {createRoot} from 'react-dom/client'
import {createUserWithEmailAndPassword,sendEmailVerification,sendPasswordResetEmail,signInWithEmailAndPassword,signOut,type Auth} from 'firebase/auth'
import {connect,api,me,type Session} from './api'
import './styles.css'
import Buyer from './Buyer'
import Supplier from './Supplier'

function Brand(){return <span className="sam-brand"><svg width="31" height="31" viewBox="0 0 32 32" fill="none" aria-hidden="true"><path d="M25 7H12a5 5 0 0 0 0 10h8a4 4 0 0 1 0 8H6" stroke="currentColor" strokeWidth="5" strokeLinecap="round"/><circle cx="25" cy="7" r="4" fill="#e69341"/></svg>Samanvaya</span>}
type Mode='login'|'signup'|'reset'|'verify'
function Login({auth,ready}:{auth:Auth,ready:(s:Session)=>void}){
  const [mode,setMode]=useState<Mode>(auth.currentUser?'verify':'login')
  const [email,setEmail]=useState(auth.currentUser?.email??'')
  const [password,setPassword]=useState('')
  const [notice,setNotice]=useState('')
  const [busy,setBusy]=useState(false)
  function change(next:Mode){setNotice('');setPassword('');setMode(next)}
  async function submit(e:FormEvent){
    e.preventDefault();setBusy(true);setNotice('')
    try{
      if(mode==='reset'){
        await sendPasswordResetEmail(auth,email.trim())
        setNotice('Check your inbox for a password reset link.')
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
        if(!user.emailVerified){
          change('verify')
          await sendEmailVerification(user)
          return
        }
      }
      ready(await me())
    }catch(err){
      const code=(err as {code?:string}).code
      setNotice(code==='auth/too-many-requests'?'Please wait a few minutes before trying again.':code==='auth/network-request-failed'?'Check your connection and retry.':mode==='verify'?'Unable to verify your account. Sign in again to request another link.':mode==='signup'?'Unable to create account. Try signing in or use another email.':'Unable to sign in. Check your credentials or reset your password.')
    }finally{setBusy(false)}
  }
  return <main className="sam-login">
    <div className="sam-story"><Brand/><div><span className="sam-kicker">Sourcing workspace</span>
      <h1>Find the right supplier.<br/>See what backs<br/>each offer.</h1>
      <p>Compare published stock, check certificates and review a quotation request with your team.</p></div>
      <img src="/bots/team.png" alt="Samanvaya’s sourcing assistants" /></div>
    <div className="sam-entry"><form className="sam-form" onSubmit={submit}>
      <h2>{{login:'Welcome back',signup:'Create your workspace',verify:'Check your inbox',reset:'Reset your password'}[mode]}</h2>
      <p>{mode==='verify'?'Use the link sent to '+email+' and return here to continue.':mode==='signup'?'Your workspace starts private. You can add buyers and suppliers later.':mode==='reset'?'Enter the email address for your account.':'Sign in to your sourcing workspace.'}</p>
      {mode!=='verify'&&<label>Email address<input type="email" required autoComplete="email" value={email} onChange={e=>setEmail(e.target.value)} placeholder="you@company.com"/></label>}
      {(mode==='login'||mode==='signup')&&<label>Password<input type="password" required minLength={mode==='signup'?10:1} autoComplete={mode==='login'?'current-password':'new-password'} value={password} onChange={e=>setPassword(e.target.value)} placeholder={mode==='signup'?'At least 10 characters':'Enter your password'}/></label>}
      {notice&&<div role="alert">{notice}</div>}
      <button disabled={busy}>{busy?'Please wait…':{login:'Sign in',signup:'Create account',reset:'Send reset link',verify:'I’ve verified my email'}[mode]}</button>
      {mode==='login'?<div className="sam-links"><button type="button" onClick={()=>change('signup')}>Create account</button><button type="button" onClick={()=>change('reset')}>Forgot password?</button></div>:<button type="button" className="sam-link" onClick={()=>{void signOut(auth);change('login')}}>Back to sign in</button>}
    </form></div></main>
}

type Member={uid:string,roles:string[],supplier_ids:string[]}
function Account({session:s,select}:{session:Session,select:(s:Session)=>void}){
  const [members,setMembers]=useState<Member[]>([])
  const [notice,setNotice]=useState('')
  const admin=s.roles.includes('admin')
  const refresh=async()=>setMembers(await api<Member[]>(s,'/members'))
  useEffect(()=>{if(admin)void refresh().catch(e=>setNotice(e.message))},[s])
  async function run(fn:()=>Promise<void>){
    setNotice('')
    try{await fn()}catch(e){setNotice((e as Error).message)}
  }
  async function assign(uid:string,role:string,supplier_id:string){
    await api(s,'/members',{uid,role,supplier_id},'PUT')
    await refresh()
    setNotice(role==='remove'?'Member removed.':'Access updated.')
  }
  return <div className="sam-account"><h1>Workspace settings</h1>
    <p>{s.email} · {s.roles.join(' / ')}</p>
    <div className="sam-grid"><section className="sam-form"><h2>Account</h2>
    <label>Your user ID<input readOnly onClick={e=>e.currentTarget.select()} value={s.uid}/></label>
    <label>Current workspace ID<input readOnly onClick={e=>e.currentTarget.select()} value={s.workspace_id}/></label>
    <p>To join a team, share your user ID with its owner. Once added, enter their workspace ID below.</p>
    <form onSubmit={e=>{e.preventDefault();const wid=String(new FormData(e.currentTarget).get('wid')).trim();void run(async()=>select(await me(wid)))}}>
    <label>Workspace ID<input required name="wid"/></label><button>Open workspace</button></form>
    <button type="button" className="sam-link" onClick={()=>void run(async()=>select(await me()))}>Return to my workspace</button></section>
    {admin&&<section className="sam-form"><h2>Manage access</h2>
    <form onSubmit={e=>{e.preventDefault();const name=String(new FormData(e.currentTarget).get('name')).trim();void run(async()=>{await api(s,'/profile',{name},'PUT');select(await me(s.workspace_id));setNotice('Workspace renamed.')})}}>
    <label>Workspace name<input name="name" required minLength={2} maxLength={64} defaultValue={s.workspace_name}/></label><button>Save name</button></form>
    <form onSubmit={e=>{e.preventDefault();const d=new FormData(e.currentTarget);void run(()=>assign(String(d.get('uid')).trim(),String(d.get('role')),String(d.get('supplier_id')).trim()))}}>
    <label>Member’s user ID<input name="uid" required/></label>
    <label>Role<select name="role"><option value="buyer">Buyer · view published offers</option><option value="supplier">Supplier · manage assigned catalogue</option></select></label>
    <label>Supplier ID for supplier access<input name="supplier_id" placeholder="e.g. mill-01"/></label>
    <p>Use a unique ID for each supplier. Reusing an ID grants access to that supplier’s existing records.</p>
    <button>Add or update member</button></form>
    {members.map(m=><div key={m.uid} className="sam-member">{m.uid} · {m.roles.join(', ')} {m.supplier_ids.join(', ')} <button className="sam-link" onClick={()=>{if(confirm('Remove this member’s access?'))void run(()=>assign(m.uid,'remove',''))}}>Remove</button></div>)}
    </section>}</div>{notice&&<div role="status" className="sam-notice">{notice}</div>}</div>
}
function App(){
  const [auth,setAuth]=useState<Auth>()
  const [session,setSession]=useState<Session>()
  const [error,setError]=useState('')
  const [pending,setPending]=useState(true)
  function select(s:Session){sessionStorage.setItem('workspace',s.workspace_id);setSession(s)}
  useEffect(()=>{void connect().then(async a=>{
    setAuth(a)
    if(!a||a.currentUser?.emailVerified){
      const current=sessionStorage.getItem('workspace')??''
      try{select(await me(current))}catch{select(await me())}
    }
  }).catch(e=>setError(e.message)).finally(()=>setPending(false))},[])
  if(pending||error)return <main className="sam-loading"><Brand/><p>{error||'Opening workspace…'}</p>{error&&<button onClick={()=>location.reload()}>Retry</button>}</main>
  if(!session)return <Login auth={auth!} ready={select}/>
  const pages=[...(session.roles.includes('buyer')?['buyer']:[]),...(session.roles.includes('supplier')?['supplier']:[]),'account']
  const route=location.pathname.slice(1)
  const page=pages.includes(route)?route:pages[0]
  return <><header className="sam-bar"><div><Brand/><nav>{pages.map(id=><a key={id} href={'/'+id} aria-current={page===id?'page':undefined}>{id==='account'?'Workspace':id==='buyer'?'Buyer':'Supplier'}</a>)}</nav>
    <span className="sam-company">{auth?session.workspace_name:'Local preview'}</span>
    {auth&&<button onClick={async()=>{await signOut(auth);sessionStorage.removeItem('workspace');location.assign('/')}}>Sign out</button>}</div></header>
    <main key={session.workspace_id} className="sam-body">{page==='buyer'?<Buyer session={session}/>:page==='supplier'?<Supplier session={session}/>:<Account session={session} select={select}/>}</main></>
}
createRoot(document.getElementById('root')!).render(<App/>)
