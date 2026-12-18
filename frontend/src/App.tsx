import { useEffect, useMemo, useRef, useState } from 'react';
import type { FormEvent } from 'react';
import { HttpAgent } from '@ag-ui/client';
import ManagedRuns from './ManagedRuns';
import { Architecture, ExperimentLog, type RunRecord } from './DashboardViews';
import {
  Activity, ArrowRight, Braces, Check, ChevronDown, Circle,
  Clock3, Copy, Download, ExternalLink, FlaskConical, GitBranch, Layers3,
  Play, RadioTower, RefreshCw, RotateCcw, Search, Server, ShieldCheck,
  Sparkles, TerminalSquare, TriangleAlert, WandSparkles, Wifi, WifiOff, Zap
} from 'lucide-react';

type AgentEvent = { type: string; [key: string]: unknown };
type TimelineEvent = { id: number; at: number; event: AgentEvent };
type AgentMode = 'offline' | 'live';
type Status = 'idle' | 'running' | 'complete' | 'error';
type Filter = 'ALL' | 'LIFECYCLE' | 'TOOLS' | 'STATE' | 'TEXT';

const API = import.meta.env.VITE_API_URL || 'http://127.0.0.1:8000';
const VIEWS = [
  { id: 'protocol-explorer', label: 'Protocol explorer' },
  { id: 'architecture', label: 'Architecture' },
  { id: 'experiment-log', label: 'Experiment log' },
] as const;

function currentView() {
  return VIEWS.find(view => window.location.hash === '#' + view.id)?.id ?? VIEWS[0].id;
}

const SAMPLES = [
  { label: 'Python frameworks', prompt: 'Compare FastAPI, Flask and Django', tag: 'BACKEND' },
  { label: 'Retrieval systems', prompt: 'Compare vector search, BM25 and hybrid retrieval', tag: 'AI / RAG' },
  { label: 'Cache engines', prompt: 'Compare Redis and Valkey', tag: 'INFRASTRUCTURE' },
];
const WORKFLOW = [
  { name: 'gather_examples', label: 'Gather local research examples', detail: 'Read curated offline sample information' },
  { name: 'compare_options', label: 'Compare technologies', detail: 'Process practical strengths and tradeoffs' },
  { name: 'draft_takeaway', label: 'Compose recommendation', detail: 'Generate an evidence-aware summary' },
];
const category = (type: string): Filter => {
  if (type.startsWith('RUN_')) return 'LIFECYCLE';
  if (type.startsWith('TOOL_')) return 'TOOLS';
  if (type.startsWith('STATE_')) return 'STATE';
  return 'TEXT';
};
const chipLabel = (type: string) => type.replaceAll('_', ' ');

function parseSource(e: AgentEvent): string {
  if (e.type === 'TOOL_CALL_START') return String(e.toolCallName || 'Tool started');
  if (e.type === 'RUN_ERROR') return String(e.message || 'Run error');
  if (e.type === 'STATE_DELTA') {
    const patches = e.delta;
    if (Array.isArray(patches)) {
      const stage = patches.find((p: unknown) => p && typeof p === 'object' && (p as { path?: string }).path === '/stage') as { value?: unknown } | undefined;
      return stage?.value ? String(stage.value) : 'Progress updated';
    }
    return 'Shared state updated';
  }
  if (e.type === 'TEXT_MESSAGE_CONTENT') return `Text chunk: ${String(e.delta || '').slice(0, 44)}`;
  if (e.type === 'TOOL_CALL_RESULT') return 'Tool returned a result';
  return chipLabel(e.type).toLowerCase();
}
function formatElapsed(ms: number) {
  return `${(ms / 1000).toFixed(2)}s`;
}
function CardIcon({ completed, active }: { completed: boolean; active: boolean }) {
  return completed ? <Check size={16} strokeWidth={3} /> : active ? <RefreshCw size={16} className="spin" /> : <Circle size={15} />;
}

export default function App() {
  const [view, setView] = useState(currentView);
  const [history, setHistory] = useState<RunRecord[]>([]);
  const [topic, setTopic] = useState(SAMPLES[0].prompt);
  const [mode, setMode] = useState<AgentMode>('offline');
  const [traceMode, setTraceMode] = useState<AgentMode>('offline');
  const [speed, setSpeed] = useState(2);
  const [simulateError, setSimulateError] = useState(false);
  const [status, setStatus] = useState<Status>('idle');
  const [runCount, setRunCount] = useState(0);
  const [online, setOnline] = useState<boolean | null>(null);
  const [events, setEvents] = useState<TimelineEvent[]>([]);
  const [answer, setAnswer] = useState('');
  const [progress, setProgress] = useState(0);
  const [stage, setStage] = useState('Ready to explore');
  const [error, setError] = useState('');
  const [filter, setFilter] = useState<Filter>('ALL');
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const [activeTab, setActiveTab] = useState<'trace' | 'payload'>('trace');
  const [duration, setDuration] = useState(0);
  const [copied, setCopied] = useState(false);
  const startedRef = useRef(0);
  const runningRef = useRef(false);
  const sequenceRef = useRef(0);

  useEffect(() => {
    const updateView = () => setView(currentView());
    window.addEventListener('hashchange', updateView);
    return () => window.removeEventListener('hashchange', updateView);
  }, []);

  useEffect(() => {
    let live = true;
    const check = async () => {
      try {
        const response = await fetch(`${API}/health`, { signal: AbortSignal.timeout(3000) });
        if (live) setOnline(response.ok);
      } catch { if (live) setOnline(false); }
    };
    void check();
    const timer = window.setInterval(() => void check(), 7500);
    return () => { live = false; window.clearInterval(timer); };
  }, []);

  const toolNames = useMemo(() => events
    .filter(entry => entry.event.type === 'TOOL_CALL_RESULT')
    .map(entry => String(entry.event.toolCallId)), [events]);
  const startedNames = useMemo(() => events
    .filter(entry => entry.event.type === 'TOOL_CALL_START')
    .map(entry => ({ id: String(entry.event.toolCallId), name: String(entry.event.toolCallName) })), [events]);
  const visibleEvents = useMemo(() => events.filter(({ event }) => filter === 'ALL' || category(event.type) === filter), [events, filter]);
  const selectedEvent = useMemo(() => events.find(e => e.id === selectedId) ?? (events.length ? events[events.length - 1] : null), [events, selectedId]);
  const tokenChunks = events.filter(e => e.event.type === 'TEXT_MESSAGE_CONTENT').length;
  const isLiveTrace = (status === 'idle' ? mode : traceMode) === 'live';
  const selectedSample = SAMPLES.find(s => s.prompt === topic);

  function clearRun() {
    if (runningRef.current) return;
    setStatus('idle'); setEvents([]); setAnswer(''); setProgress(0);
    setStage('Ready to explore'); setError(''); setDuration(0); setSelectedId(null);
    sequenceRef.current = 0;
  }

  async function startRun(e?: FormEvent) {
    e?.preventDefault();
    if (runningRef.current || !topic.trim()) return;
    runningRef.current = true;
    setTraceMode(mode);
    setEvents([]); setAnswer(''); setProgress(0); setStage('Connecting to agent…');
    setStatus('running'); setError(''); setDuration(0); setSelectedId(null);
    sequenceRef.current = 0;
    startedRef.current = performance.now();
    const runTopic = topic.trim();
    const tools: RunRecord['tools'] = [];
    const namesById = new Map<string, string>();
    let runStatus: RunRecord['status'] = 'Failed';
    let runError: string | undefined;
    let terminated = false;
    try {
      const url = `${API}/agent?speed=${speed}&failure=${simulateError}`;
      const agent = new HttpAgent({ url: mode === 'live' ? API + '/agent/live' : url });
      agent.addMessage({ id: crypto.randomUUID(), role: 'user', content: runTopic });
      await agent.runAgent({}, {
        onEvent: ({ event }) => {
          const incoming = event as unknown as AgentEvent;
          const elapsed = performance.now() - startedRef.current;
          const index = sequenceRef.current++;
          setEvents(prev => [...prev, { id: index, at: elapsed, event: incoming }]);
          if (incoming.type === 'RUN_STARTED') setRunCount(count => count + 1);
          if (incoming.type === 'TOOL_CALL_START') {
            namesById.set(String(incoming.toolCallId), String(incoming.toolCallName));
          }
          if (incoming.type === 'TOOL_CALL_RESULT') {
            const id = String(incoming.toolCallId);
            tools.push({ id, name: namesById.get(id) ?? id, content: String(incoming.content ?? '') });
          }
          if (incoming.type === 'STATE_SNAPSHOT' && incoming.snapshot && typeof incoming.snapshot === 'object') {
            const state = incoming.snapshot as { progress?: number; stage?: string };
            setProgress(state.progress ?? 0);
            setStage(state.stage ?? 'Running');
          }
          if (incoming.type === 'STATE_DELTA' && Array.isArray(incoming.delta)) {
            for (const patch of incoming.delta as Array<{ op: string; path: string; value?: unknown }>) {
              if (patch.op === 'replace' && patch.path === '/progress') setProgress(Number(patch.value ?? 0));
              if (patch.op === 'replace' && patch.path === '/stage') setStage(String(patch.value ?? 'Running'));
            }
          }
          if (incoming.type === 'TEXT_MESSAGE_CONTENT') {
            setAnswer(prev => prev + String(incoming.delta ?? ''));
          }
          if (incoming.type === 'RUN_FINISHED') {
            terminated = true;
            runStatus = 'Completed';
            setStatus('complete'); setStage('Run completed');
            setDuration(elapsed); setOnline(true);
          }
          if (incoming.type === 'RUN_ERROR') {
            terminated = true;
            setStatus('error'); setStage('Run failed');
            runError = String(incoming.message ?? 'Unknown protocol error');
            const code = incoming.code;
            if (typeof code === 'string') runError = code + ': ' + runError;
            setDuration(elapsed); setError(String(incoming.message ?? 'Unknown protocol error'));
          }
        },
      });
      if (!terminated) {
        setStatus('error');
        runError = 'The stream ended without a RUN_FINISHED or RUN_ERROR event.';
        setError(runError);
      }
    } catch (err) {
      if (!terminated) {
        runError = err instanceof Error ? err.message : String(err);
        setStatus('error'); setStage('Connection or protocol error');
        setError(runError);
      }
    } finally {
      setDuration(performance.now() - startedRef.current);
      const eventCount = sequenceRef.current;
      setHistory(previous => [{
        id: previous.length + 1, topic: runTopic, status: runStatus, mode,
        eventCount, tools, error: runError,
      }, ...previous]);
      runningRef.current = false;
    }
  }

  function exportJson() {
    if (!events.length) return;
    const data = {
      title: 'AgentPulse AG-UI 1.0 trace',
      generatedAt: new Date().toISOString(),
      mode: traceMode === 'live' ? 'live AI agent' : 'offline simulated workflow', topic, status, durationMs: Math.round(duration),
      events,
    };
    const blob = new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' });
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url; link.download = 'agentpulse-trace.json'; link.click();
    URL.revokeObjectURL(url);
  }

  async function copySummary() {
    const text = `AG-UI 1.0 experiment\nTopic: ${topic}\nMode: ${traceMode === 'live' ? 'Live AI agent' : 'Offline simulation'}\nStatus: ${status}\nEvents: ${events.length}\nTools completed: ${toolNames.length}\nDuration: ${formatElapsed(duration)}\n\n${answer}`;
    try {
      await navigator.clipboard.writeText(text);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1800);
    } catch { /* Clipboard permission denied; export JSON remains available. */ }
  }

  return <div className="app-shell">
    <div className="ambient ambient-one"/><div className="ambient ambient-two"/>
    <header className="topbar wrap">
      <div className="brand"><div className="brand-mark"><Activity size={23} strokeWidth={2.4}/></div><div className="brand-letters">agent<span>pulse</span><sup> LAB</sup></div></div>
      <nav className="topbar-center" aria-label="Dashboard">
        {VIEWS.map(item => <a key={item.id} href={'#' + item.id}
          aria-current={view === item.id ? 'page' : undefined}>{item.label}</a>)}
      </nav>
      <div className={`online-pill ${online ? 'online' : online === false ? 'offline' : ''}`}>
        <span className="online-dot"/>{online === null ? 'Checking backend' : online ? 'Backend connected' : 'Backend offline'}
      </div>
    </header>

    <main className="wrap main-area">
      {view === 'architecture' && <Architecture />}
      {view === 'experiment-log' && <ExperimentLog runs={history} />}
      <div hidden={view !== 'protocol-explorer'}>
      <div className="hero">
        <div className="eyebrow"><span className="eyebrow-line"/> AG-UI 1.0 · INTERACTIVE LAB <span className="hero-dot"/> {mode === 'offline' ? 'NO API KEY REQUIRED' : 'LIVE GITHUB RESEARCH'}</div>
        <h1>See what your <span>agent</span><br/>is actually doing.</h1>
        <p className="hero-desc">An interactive playground for the Agent–User Interaction Protocol. Watch real AG-UI events flow from Python to React — live, structured, and inspectable.</p>
        <div className="hero-badges"><span><RadioTower size={14}/> Live event streaming</span><span><GitBranch size={14}/> Tool-call lifecycle</span><span><Braces size={14}/> State synchronization</span></div>
      </div>

      <div className="note-banner"><FlaskConical size={18}/>{mode === 'offline'
        ? <span><strong>Offline simulation.</strong> Runs use curated examples without external services.</span>
        : <span><strong>Live AI agent.</strong> The backend model uses public GitHub metadata via LangGraph. Topics go to the configured model provider.</span>}<a href="https://docs.ag-ui.com/" target="_blank" rel="noreferrer">Protocol docs <ExternalLink size={13}/></a></div>

      <div className="workspace">
        <div className="left-stack">
          <section className="panel launcher">
            <div className="panel-heading"><div className="panel-title"><div className="icon-tile teal"><WandSparkles size={18}/></div><div><h2>Launch an agent run</h2><p>{mode === 'offline' ? 'Configure your research simulation' : 'Research public GitHub repositories'}</p></div></div><span className="step-number">01 / CONFIGURE</span></div>
            <form onSubmit={startRun}>
              <div className="agent-mode">
                <label htmlFor="agent-mode">AGENT MODE</label>
                <select id="agent-mode" value={mode} onChange={e => setMode(e.target.value as AgentMode)} disabled={status === 'running'}>
                  <option value="offline">Offline simulation</option>
                  <option value="live">Live AI agent</option>
                </select>
              </div>
              <label htmlFor="topic">RESEARCH TOPIC</label>
              <div className="topic-wrap"><Search size={18}/><input id="topic" value={topic} onChange={e => setTopic(e.target.value)} disabled={status === 'running'} placeholder="What should the agent explore?" maxLength={220}/></div>
              {mode === 'offline' && <><div className="sample-header">Try an example <span>OFFLINE DATASETS</span></div>
              <div className="example-grid">{SAMPLES.map(s => <button type="button" key={s.tag} onClick={() => setTopic(s.prompt)} disabled={status === 'running'} className={`example-pill ${selectedSample?.prompt === s.prompt ? 'selected' : ''}`}><span>{s.label}</span><small>{s.tag}</small></button>)}</div>
              <div className="config-row"><div><label htmlFor="speed">STREAM SPEED</label><div className="choice-wrap"><Zap size={15}/><select id="speed" value={speed} onChange={e => setSpeed(Number(e.target.value))} disabled={status === 'running'}><option value={1}>1× — Observe carefully</option><option value={2}>2× — Balanced</option><option value={4}>4× — Fast demo</option></select><ChevronDown size={14}/></div></div><div><label>ERROR INJECTION</label><button type="button" className={`toggle-row ${simulateError ? 'activated' : ''}`} aria-pressed={simulateError} onClick={() => setSimulateError(!simulateError)} disabled={status === 'running'}><span className="toggle-track"><span/></span>{simulateError ? 'ON — force failure' : 'OFF — normal run'}</button></div></div>
              </>}
              <button className="primary-button" type="submit" disabled={!topic.trim() || status === 'running'}>{status === 'running' ? <><RefreshCw className="spin" size={18}/> Running workflow…</> : <><Play fill="currentColor" size={17}/> Run research workflow <ArrowRight size={17}/></>}</button>
              <p className="button-hint">Built with FastAPI + official AG-UI Python SDK + @ag-ui/client</p>
            </form>
          </section>

          <section className="panel timeline-panel">
            <div className="panel-heading"><div className="panel-title"><div className="icon-tile indigo"><GitBranch size={17}/></div><div><h2>Execution timeline</h2><p>Agent tools & progressive state updates</p></div></div><span className={`mini-state ${status}`}>{status === 'running' ? '● LIVE' : status === 'complete' ? '✓ DONE' : status === 'error' ? '× ERROR' : 'NOT STARTED'}</span></div>
            <div className="progress-info"><span>{stage}</span>{!isLiveTrace && <strong>{progress}%</strong>}</div>{!isLiveTrace && <div className="progress-track"><div style={{ width: `${progress}%` }} /></div>}
            <div className="timeline-list">{isLiveTrace ? (
              startedNames.length === 0 ? <p>No GitHub tools called yet.</p> :
                startedNames.map(tool => {
                  const done = toolNames.includes(tool.id);
                  const active = !done && status === 'running';
                  return <div className={'timeline-step ' + (done ? 'finished' : active ? 'working' : '')} key={tool.id}>
                    <div className="step-axis"><div className="step-icon"><CardIcon completed={done} active={active}/></div></div>
                    <div className="step-copy"><div className="step-line"><strong>{tool.name}</strong><span>{done ? 'Result received' : active ? 'Running' : 'No result'}</span></div></div>
                  </div>;
                })
            ) : WORKFLOW.map((step, index) => {
              const started = startedNames.find(t => t.name === step.name);
              const done = Boolean(started && toolNames.includes(started.id));
              const active = Boolean(started && !done && status === 'running');
              return <div className={`timeline-step ${done ? 'finished' : active ? 'working' : ''}`} key={step.name}><div className="step-axis"><div className="step-icon"><CardIcon completed={done} active={active}/></div>{index < WORKFLOW.length - 1 && <div className="step-stem"/>}</div><div className="step-copy"><div className="step-line"><strong>{step.label}</strong><span>{done ? 'Complete' : active ? 'Running' : 'Waiting'}</span></div><p>{step.detail}</p></div></div>;
            })}</div>
            {status === 'error' && <div className="error-banner"><TriangleAlert size={18}/><span>{error || 'The agent reported a failure.'}</span></div>}
            <button type="button" className="reset-link" onClick={clearRun} disabled={status === 'running'}><RotateCcw size={14}/> Reset experiment</button>
          </section>

          <section className="panel result-panel">
            <div className="panel-heading"><div className="panel-title"><div className="icon-tile blue"><Sparkles size={17}/></div><div><h2>Agent's final response</h2><p>Streamed using TEXT_MESSAGE_CONTENT</p></div></div>{answer && <span className="mini-state complete">STREAMED</span>}</div>
            {answer ? <div className="answer-content">{answer}{status === 'running' && <span className="cursor"/>}</div> : <div className="empty-answer"><TerminalSquare size={25}/><p>The agent's streamed response will appear here.</p><small>Start a run to watch message chunks arrive in real time.</small></div>}
          </section>
        </div>

        <div className="right-stack">
          <section className="panel metrics-panel"><div className="metrics-top"><div><span className="label-light">PROTOCOL TELEMETRY</span><h2>Live run statistics</h2></div><Activity size={23}/></div><div className="metrics-grid"><div><span className="metric-label">EVENTS RECEIVED</span><strong>{events.length}</strong><small>Structured AG-UI events</small></div><div><span className="metric-label">{isLiveTrace ? 'TOOL RESULTS' : 'TOOLS COMPLETED'}</span><strong>{toolNames.length}{!isLiveTrace && <em>/3</em>}</strong><small>Backend tool executions</small></div><div><span className="metric-label">STREAMED CHUNKS</span><strong>{tokenChunks}</strong><small>Text delta events</small></div><div><span className="metric-label">RUN DURATION</span><strong>{status === 'idle' ? '—' : formatElapsed(duration)}</strong><small>{status === 'running' ? 'Updating on completion' : 'Local measurement'}</small></div></div></section>

          <section className="panel inspector-panel"><div className="panel-heading inspector-heading"><div className="panel-title"><div className="icon-tile amber"><Braces size={18}/></div><div><h2>Event stream inspector</h2><p>Explore the actual AG-UI wire events</p></div></div><div className="tiny-live"><span/> SSE</div></div>
            <div className="inspector-toolbar"><span>EVENT LOG <em>{visibleEvents.length}</em></span><select aria-label="Filter protocol events" value={filter} onChange={e => setFilter(e.target.value as Filter)}><option value="ALL">All events</option><option value="LIFECYCLE">Lifecycle</option><option value="TOOLS">Tool calls</option><option value="STATE">State updates</option><option value="TEXT">Text streaming</option></select></div>
            <div className="event-list">{visibleEvents.length ? visibleEvents.map(record => <button type="button" key={record.id} className={`event-row ${selectedEvent?.id === record.id ? 'event-selected' : ''}`} onClick={() => { setSelectedId(record.id); setActiveTab('payload'); }}><span className={`event-mark ${category(record.event.type).toLowerCase()}`}/><div><span className="event-type">{record.event.type}</span><small>{parseSource(record.event)}</small></div><time>+{formatElapsed(record.at)}</time></button>) : <div className="empty-events"><RadioTower size={26}/><p>No protocol events yet</p><small>Start the agent to see them arrive.</small></div>}</div>
            <div className="payload-area"><div className="payload-tabs"><button className={activeTab === 'trace' ? 'active' : ''} onClick={() => setActiveTab('trace')} type="button">Protocol guide</button><button className={activeTab === 'payload' ? 'active' : ''} onClick={() => setActiveTab('payload')} type="button">Event JSON</button></div>{activeTab === 'trace' ? <div className="protocol-guide"><div><span className="dot guide-1"/><strong>RUN_*</strong><span>Lifecycle boundaries</span></div><div><span className="dot guide-2"/><strong>TOOL_*</strong><span>Tool invocation and results</span></div><div><span className="dot guide-3"/><strong>STATE_*</strong><span>State snapshots / JSON patches</span></div><div><span className="dot guide-4"/><strong>TEXT_*</strong><span>Streaming assistant message</span></div></div> : <pre className="json-view">{selectedEvent ? JSON.stringify(selectedEvent.event, null, 2) : '// Run the workflow to inspect event JSON'}</pre>}</div>
            <div className="inspector-footer"><button type="button" onClick={exportJson} disabled={!events.length}><Download size={15}/> Export trace (.json)</button><button type="button" onClick={() => void copySummary()} disabled={!events.length}><Copy size={15}/>{copied ? 'Copied!' : 'Copy findings'}</button></div>
          </section>
          <section className="detail-box"><div className="detail-title"><ShieldCheck size={17}/><strong>Protocol-first architecture</strong></div><p>The backend emits typed AG-UI events using the official Python SDK. <code>HttpAgent</code> consumes them in React. No fake WebSocket events, no hidden API key, no fabricated live research.</p><div className="mini-pipeline"><span><Server size={14}/> FastAPI</span><ArrowRight size={13}/><span><RadioTower size={14}/> AG-UI / SSE</span><ArrowRight size={13}/><span><Layers3 size={14}/> React</span></div></section>
        </div>
      </div>
      <div className="bottom-strip"><span><ShieldCheck size={15}/> Official SDK event models</span><span><Wifi size={15}/> {mode === 'offline' ? 'Local-first / no API costs' : 'Live provider / GitHub API'}</span><span><Clock3 size={15}/> Capture your own verified results</span><span className="bottom-status">{runCount ? `${runCount} ${runCount === 1 ? 'run' : 'runs'} started in this session` : 'Ready to run'} {online === false && <WifiOff size={14}/>}</span></div>
      </div>
      <footer><div className="brand small"><div className="brand-mark"><Activity size={15}/></div><div className="brand-letters">agent<span>pulse</span></div></div><p>Built to learn the AG-UI protocol · Educational local demo · 2026</p><a href="https://github.com/ag-ui-protocol/ag-ui" target="_blank" rel="noreferrer">AG-UI specification <ExternalLink size={12}/></a></footer>
      <ManagedRuns api={API} topic={topic} mode={mode}/>
    </main>
  </div>;
}
