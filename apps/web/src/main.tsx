import {useState,useEffect,useRef,type FormEvent} from 'react'
import {createRoot} from 'react-dom/client'
import {createUserWithEmailAndPassword,sendEmailVerification,sendPasswordResetEmail,signInWithEmailAndPassword,signOut,type Auth} from 'firebase/auth'
import {connect,api,me,type Session} from './api'
import {accountError,authFailure,restoreWorkspace,saveAndRefresh,type Mode} from './account'
import './styles.css'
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

  return <main className="sam-login">
    <div className="sam-story"><Brand/>
      <div className="sam-lead">
        <p className="sam-headline">Meet your sourcing team<span>.</span></p>
        <p>Compare supplier offers, check stock and review supporting documents in one workspace.</p>
      </div>
    </div>
    <div className="sam-entry"><form className="sam-form" onSubmit={submit}>
    <h1 ref={heading} tabIndex={-1}>{{login:'Welcome back',signup:'Create your workspace',verify:'Check your inbox',reset:'Reset your password'}[mode]}</h1>
    <p>{mode==='verify'?'Verify '+email+' using your email link, then return here to continue.':mode==='signup'?'Your workspace starts private. Search the marketplace after verification and choose which offers to list.':mode==='reset'?'Enter the email address for your account.':'Sign in to your sourcing workspace.'}</p>
    {mode!=='verify'&&<label>Email address<input type="email" required readOnly={busy} autoComplete="email" value={email} onChange={e=>setEmail(e.target.value)} placeholder="you@company.com"/></label>}
    {(mode==='login'||mode==='signup')&&<label>Password<input type="password" required readOnly={busy} minLength={mode==='signup'?10:1} autoComplete={mode==='login'?'current-password':'new-password'} value={password} onChange={e=>setPassword(e.target.value)} placeholder={mode==='signup'?'At least 10 characters':'Enter your password'}/></label>}
    {notice&&<div role="alert">{notice}</div>}
    <button disabled={busy}>{busy?'Please wait…':{login:'Sign in',signup:'Create account',reset:'Send reset link',verify:'I’ve verified my email'}[mode]}</button>
    {mode==='verify'&&<button type="button" disabled={busy} className="sam-link" onClick={resend}>Resend verification email</button>}
    {mode==='login'?<div className="sam-links"><button type="button" onClick={()=>change('signup')}>Create account</button><button type="button" onClick={()=>change('reset')}>Forgot password?</button></div>:<button type="button" disabled={busy&&mode==='verify'} className="sam-link" onClick={back}>Back to sign in</button>}
  </form></div>
  </main>
}

type Member={uid:string,roles:string[],supplier_ids:string[]}
type Section='workspace'|'name'|'members'

function CopyId({label,value,hint}:{label:string,value:string,hint:string}){
  const input=useRef<HTMLInputElement>(null)
  const [message,setMessage]=useState('')
  useEffect(()=>{
    if(!message)return
    const timer=window.setTimeout(()=>setMessage(''),4000)
    return ()=>window.clearTimeout(timer)
  },[message])
  async function copy(){
    try{
      await navigator.clipboard.writeText(value)
      setMessage('Copied to clipboard.')
    }catch{
      input.current?.focus()
      input.current?.select()
      setMessage('ID selected. Use Copy on your device.')
    }
  }
  return <div className="sam-id">
    <label>{label}<input ref={input} readOnly onClick={e=>e.currentTarget.select()} value={value}/></label>
    <button type="button" onClick={copy} aria-label={'Copy '+label[0].toLowerCase()+label.slice(1)}>
      <svg aria-hidden="true" viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="1.5">
        <rect x="7" y="7" width="10" height="11" rx="2"/><path d="M13 5V4a2 2 0 0 0-2-2H5a2 2 0 0 0-2 2v7a2 2 0 0 0 2 2"/>
      </svg>Copy
    </button>
    <p role="status">{message||hint}</p>
  </div>
}

function WorkspaceGuide({roles}:{roles:string[]}){
  return <section className="sam-guide" aria-labelledby="guide-title">
    <h2 id="guide-title">Private by default</h2>
    <p>New and existing offers stay private to this workspace unless a supplier lists them individually.
      The global marketplace works without sharing your workspace or joining another company’s workspace.</p>
    <div className="sam-guide-actions">
      {roles.includes('buyer')&&<div>
        <h3>Find offers</h3>
        <p>In <a href="/buyer">Buyer</a>, choose <b>Browse offers</b> or tell the Sourcing Manager the product,
          quantity, destination and deadline by voice or text. Searches automatically combine workspace offers
          and global marketplace listings, excluding your own supply and duplicates.</p>
      </div>}
      {roles.includes('supplier')&&<div>
        <h3>List a product</h3>
        <p>In <a href="/supplier">Supplier</a>, add a product, review the draft and publish the offer.
          In Products, choose <b>List on marketplace</b>, check the details and select <b>Confirm listing</b>.
          Published edits, including stock and price changes, stay listed until you choose <b>Hide from marketplace</b> and confirm.</p>
      </div>}
    </div>
    <details>
      <summary>What can marketplace buyers see?</summary>
      <p>Signed-in, verified buyers see only supplier and product names, profile, stock and unit,
        price and currency, lead time and dates. Attributes, documents and contact details stay private.
        Hiding an offer removes it from marketplace searches and keeps it published in its workspace.</p>
    </details>
    <details>
      <summary>Optional workspace sharing for private collaboration</summary>
      <ol>
        <li><strong>Share your user ID</strong>
          Use separate sign-ins. The person joining opens Workspace and sends their user ID to the owner.</li>
        <li><strong>Grant access</strong>
          The owner enters that ID in Manage access. Suppliers add a <b>Buyer</b>.
          Buyers add a <b>Supplier</b> and assign a unique supplier ID.</li>
        <li><strong>Open the shared workspace</strong>
          After saving, the owner sends back the workspace ID. The member pastes it into Switch workspace and selects Open workspace.</li>
      </ol>
    </details>
  </section>
}

function Account({session:s,select}:{session:Session,select:(s:Session)=>void}){
  const admin=s.roles.includes('admin')
  const local=s.workspace_id==='local'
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
    if(role==='supplier'){
      if(!supplier_id)throw Error('Enter a unique supplier ID for this supplier.')
      if(supplier_id==='primary'||(local&&supplier_id==='demo')){
        throw Error('That ID is reserved for the owner. Choose a different supplier ID.')
      }
      if(members?.some(m=>m.uid!==uid&&m.supplier_ids.includes(supplier_id))){
        throw Error('That supplier ID is already assigned. Choose a unique ID for this supplier.')
      }
    }
    return saveAndRefresh(async()=>{
      await api(s,'/members',{uid,role,supplier_id},'PUT')
    },refreshMembers,role==='remove'?'Member removed.':'Access updated. Send the current workspace ID to the member so they can open it.')
  }

  return <div className="sam-account"><h1>Workspace settings</h1>
    <p className="sam-identity"><strong>{s.workspace_name}</strong> · {s.email} · {s.roles.join(' / ')}</p>
    <WorkspaceGuide roles={s.roles}/>
    <div className="sam-grid"><section className="sam-form"><h2>Account IDs</h2>
    <CopyId label="Your user ID" value={s.uid} hint="Share this ID with the owner when joining a workspace."/>
    <CopyId label="Current workspace ID" value={s.workspace_id}
      hint={admin?'Send this ID to members after granting access.':'Use this ID to reopen this workspace.'}/>
    <h2 className="sam-divider">Switch workspace</h2>
    <p>To work in a private catalogue you’ve been invited to, paste the ID the owner sent you.</p>
    <form onSubmit={e=>{e.preventDefault();void open(String(new FormData(e.currentTarget).get('wid')))}}>
    <label>Workspace ID<input required name="wid" autoComplete="off" spellCheck={false}/></label><button disabled={saving}>Open workspace</button></form>
    {switching&&<p role="status">Opening workspace…</p>}
    {feedback('workspace')}
    <button type="button" disabled={saving} className="sam-link" onClick={()=>void open()}>Return to my workspace</button></section>
    {admin&&<section className="sam-form"><h2>Manage access</h2>
    <form onSubmit={e=>{
      e.preventDefault()
      const d=new FormData(e.currentTarget)
      const uid=String(d.get('uid')).trim()
      const supplier=role==='supplier'?String(d.get('supplier_id')).trim():''
      void update('members',()=>assign(uid,role,supplier))
    }}>
    <label>Member’s user ID<input name="uid" required autoComplete="off" spellCheck={false}/></label>
    <label>Role<select name="role" aria-describedby="role-info" value={role} onChange={e=>setRole(e.target.value)}><option value="buyer">Buyer</option><option value="supplier">Supplier</option></select></label>
    <p id="role-info">{role==='buyer'?'Buyers gain access to this workspace’s private offers. No supplier ID is needed.':'Suppliers can manage their assigned catalogue and choose which products to list on the marketplace.'}</p>
    {role==='supplier'&&<>
      <label>Supplier ID for supplier access<input name="supplier_id" required aria-describedby="supplier-id-info" autoComplete="off" spellCheck={false}/></label>
      <p id="supplier-id-info">Choose a unique ID for each supplier using letters, numbers, hyphens or underscores (1–64 characters).
        {' '}<code>primary</code> is reserved for the owner{local&&<> and <code>demo</code> is reserved in local preview</>}.
        Reusing an ID can expose existing supplier records.</p>
    </>}
    <button disabled={locked||loading}>Add or update member</button></form>
    {feedback('members')}
    <h3>Workspace members</h3>
    {loading?<p role="status">Loading members…</p>:members===null?<button className="sam-link" disabled={locked||loading} onClick={loadMembers}>Reload members</button>:
    members.length===0?<p>Only you are a member of this workspace.</p>:
    members.map(m=><div key={m.uid} className="sam-member"><span id={'member-'+m.uid}>{m.uid} · {m.roles.join(', ')} {m.supplier_ids.join(', ')}</span>{' '}
      <button className="sam-link" disabled={locked} aria-label={members.length>1?'Remove '+m.uid:undefined} aria-describedby={'member-'+m.uid}
        onClick={()=>{if(confirm('Remove access for '+m.uid+'?'))void update('members',()=>assign(m.uid,'remove'))}}>Remove</button></div>)}
    <form className="sam-rename sam-divider" onSubmit={e=>{e.preventDefault();void update('name',rename)}}>
    <label>Workspace name<input name="name" required minLength={2} maxLength={64} value={name} readOnly={locked} onChange={e=>setName(e.target.value)}/></label>
    <button disabled={locked}>Save name</button></form>
    {feedback('name')}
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
