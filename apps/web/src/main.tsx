import { StrictMode, useEffect, useState } from 'react';
import { createRoot } from 'react-dom/client';
import { checkBackend } from './api/client';
import './styles.css';

function App() {
  const [connection, setConnection] = useState('Checking backend…');
  useEffect(() => {
    const controller = new AbortController();
    checkBackend(controller.signal).then(() => setConnection('Frontend → backend connection works.'))
      .catch(error => { if (error.name !== 'AbortError') setConnection('Backend is unavailable. Start the API on port 8080.'); });
    return () => controller.abort();
  }, []);
  const workspace = ({'/buyer':'Buyer', '/supplier':'Supplier', '/admin':'Administrator'} as Record<string,string>)[location.pathname];
  return <main>
    <p className="eyebrow">SAMANVAYA · BUILD FOUNDATION</p>
    <h1>{workspace ? `${workspace} workspace` : 'One product. Two workspaces.'}</h1>
    <p>This is the deployment starter, not the earlier visual prototype.</p>
    <nav aria-label="Application areas"><a href="/">Home</a><a href="/buyer">Buyer</a><a href="/supplier">Supplier</a><a href="/admin">Administration</a></nav>
    <section><h2>Connection check</h2><p role="status">{connection}</p></section>
    <section><h2>What comes next</h2><p>Build sign-in and server-checked workspace membership before adding private supplier data. These routes currently contain no business data or login functionality.</p></section>
    <p className="note">You own the web app and product backend. Your teammate owns AI, voice and deployment. Both meet at the contracts folder.</p>
  </main>;
}

createRoot(document.getElementById('root')!).render(<StrictMode><App /></StrictMode>);
