import { useEffect, useState } from 'react';

type Run = { id: string; status: string; topic: string; mode: string };

export default function ManagedRuns({ api, topic, mode }: { api: string; topic: string; mode: string }) {
  const [runs, setRuns] = useState<Run[]>([]);
  const [selected, select] = useState('');
  const [events, setEvents] = useState<string[]>([]);
  const [error, setError] = useState('');
  const [open, setOpen] = useState(false);
  const url = api + '/runs';

  useEffect(() => {
    if (!open) return;
    const refresh = async () => {
      try {
        const res = await fetch(url);
        if (!res.ok) throw Error();
        setRuns(await res.json());
      } catch { setError('Could not load execution history.'); }
    };
    void refresh();
    const timer = setInterval(refresh, 1500);
    return () => clearInterval(timer);
  }, [open, url]);

  useEffect(() => {
    setEvents([]);
    if (!selected || !open) return;
    const source = new EventSource(url + '/' + selected + '/events');
    source.onmessage = e => setEvents(old => [...old, e.lastEventId + '  ' + e.data]);
    source.addEventListener('status', () => source.close());
    return () => source.close();
  }, [selected, url, open]);

  async function submit(action = '') {
    try {
      const res = await fetch(url + action, { method: 'POST', headers: {'Content-Type': 'application/json'},
        body: action ? undefined : JSON.stringify({topic, mode, approval: true}) });
      if (!res.ok) throw Error();
      const row: Run = await res.json();
      setRuns(old => [row, ...old.filter(r => r.id !== row.id)]);
      select(row.id);
      setError('');
    } catch { setError('Request failed. Check the topic and current run status.'); }
  }

  return <details className="detail-box" onToggle={e => setOpen(e.currentTarget.open)}>
    <summary>Managed runs · approval and history</summary>
    <p>Queue the current research topic for review. Managed runs continue after leaving this page.</p>
    <button onClick={() => submit()}>Queue for approval</button>
    {error && <p role="alert">{error}</p>}
    {runs.map(r => <p key={r.id}>
      <button onClick={() => select(r.id)}>{r.id.slice(0,8)} · {r.mode} · {r.topic}</button> {r.status}
      {r.status === 'awaiting_approval' && <button onClick={() => submit('/'+r.id+'/approve')}>Approve</button>}
      {['running','awaiting_approval'].includes(r.status) && <button onClick={() => submit('/'+r.id+'/cancel')}>Cancel</button>}
    </p>)}
    {selected && <pre style={{maxHeight:320,overflow:'auto'}}>{events.join('\n')}</pre>}
  </details>;
}
