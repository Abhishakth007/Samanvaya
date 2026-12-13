import {initializeApp} from 'firebase/app'
import {initializeAuth, browserSessionPersistence, type Auth} from 'firebase/auth'

export type Session = {
  uid:string; email:string; workspace_id:string; workspace_name:string; roles:string[];
  supplier_ids:string[]; voice:boolean; extraction:boolean
  // The supplier ID with a configured inventory connection in this workspace, or empty.
  inventory_supplier?:string
}
let auth: Auth | undefined
let local = false
export async function connect() {
  const response = await fetch('/api/v1/config')
  if (!response.ok) throw new Error('Cannot connect to the workspace service.')
  const config = await response.json()
  if(config.local && ['localhost','127.0.0.1'].includes(location.hostname)){
    local=true
    return undefined
  }
  if(!config.apiKey || !config.projectId) throw new Error('Sign-in is temporarily unavailable.')
  auth = initializeAuth(initializeApp({apiKey:config.apiKey,appId:config.appId,projectId:config.projectId}),{persistence:browserSessionPersistence})
  await auth.authStateReady()
  return auth
}
export async function token():Promise<string> {
  if(local)return 'local'
  if(!auth?.currentUser)throw new Error('Sign in to continue.')
  return auth.currentUser.getIdToken()
}

async function request(path:string,init:RequestInit={}){
  const headers = new Headers(init.headers)
  headers.set('Authorization','Bearer '+await token())
  const response=await fetch('/api/v1'+path,{...init,headers})
  if(!response.ok){
    const detail=await response.json().catch(()=>null)
    throw Object.assign(new Error(detail?.error?.message || detail?.detail || 'Service unavailable. Please try again.'),{status:response.status})
  }
  return response
}
export async function me(wid=''):Promise<Session>{
  return (await request('/me?workspace='+encodeURIComponent(wid))).json()
}
function base(s:Session){return '/workspaces/'+encodeURIComponent(s.workspace_id)}
export async function api<T>(session:Session,path:string,body?:unknown,method?:string):Promise<T>{
  const multipart=body instanceof FormData
  const response=await request(base(session)+path,{
    method:method??(body===undefined?'GET':'POST'),
    headers:multipart||body===undefined?{}:{'Content-Type':'application/json'},
    body:multipart?body:JSON.stringify(body)
  })
  return response.json()
}
export async function download(session:Session,id:string,name:string){
  const blob=await (await request(base(session)+'/files/'+encodeURIComponent(id))).blob()
  const link=document.createElement('a')
  link.href=URL.createObjectURL(blob)
  link.download=name
  link.click()
  setTimeout(()=>URL.revokeObjectURL(link.href),30000)
}
export async function events(s:Session,id:string,onEvent:(e:any)=>void,signal:AbortSignal){
  let after=0
  for(let attempt=0;attempt<3&&!signal.aborted;attempt++){
    try{
      const response=await request(base(s)+'/runs/'+encodeURIComponent(id)+'/events?after='+after,{signal})
      const reader=response.body!.pipeThrough(new TextDecoderStream()).getReader()
      let buffer=''
      while(!signal.aborted){
        const {value,done}=await reader.read()
        if(done)return
        buffer+=value
        const messages=buffer.split(/\r?\n\r?\n/)
        buffer=messages.pop()!
        for(const msg of messages){
          const data=msg.split(/\r?\n/).filter(x=>x.startsWith('data:')).map(x=>x.slice(5).trim()).join('\n')
          if(!data)continue
          const event=JSON.parse(data)
          if(event.seq<=after)continue
          if(event.seq!==after+1)throw new Error('Missing activity update.')
          after=event.seq
          onEvent(event)
        }
      }
    }catch(error){
      if(signal.aborted)return
      if(attempt===2 || (error as {status?:number}).status)throw error
      await new Promise(resolve=>setTimeout(resolve,500*(attempt+1)))
    }
  }
}
