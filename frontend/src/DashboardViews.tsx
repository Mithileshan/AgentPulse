export type RunRecord = {
  id: number;
  topic: string;
  status: 'Completed' | 'Failed';
  mode: 'offline' | 'live';
  eventCount: number;
  tools: { id: string; name: string; content: string }[];
  error?: string;
};

const pipeline = [
  ['React', 'Collects the topic and renders progress, tool results, and streamed text.'],
  ['AG-UI Client', 'The official @ag-ui/client HttpAgent sends the run input and decodes the event stream.'],
  ['FastAPI', 'FastAPI validates RunAgentInput. /agent encodes simulation events. /agent/live uses the official AG-UI LangGraph adapter.'],
  ['Agent Runtime', 'Offline mode runs curated examples. Live mode uses LangGraph, an OpenAI-compatible model, and read-only GitHub REST tools.'],
];

export function Architecture() {
  return <section className="secondary-view" aria-labelledby="architecture-heading">
    <h1 id="architecture-heading">Architecture</h1>
    <ol className="architecture-flow" aria-label="Run request flow">
      {pipeline.map(([name, description]) =>
        <li className="panel" key={name}><h2>{name}</h2><p>{description}</p></li>
      )}
    </ol>
    <div className="panel sse-flow">
      <h2>Server-Sent Events (SSE)</h2>
      <p>FastAPI sends typed AG-UI events back over the same HTTP response as <code>text/event-stream</code>. HttpAgent passes those events to React as they arrive.</p>
    </div>
  </section>;
}

function toolResult(content: string) {
  try {
    const result = JSON.parse(content);
    if (typeof result?.summary === 'string') return result.summary;
  } catch {
    // The protocol also allows text content.
  }
  return content;
}

export function ExperimentLog({ runs }: { runs: RunRecord[] }) {
  return <section className="secondary-view" aria-labelledby="experiment-log-heading">
    <h1 id="experiment-log-heading">Experiment log</h1>
    <p>Finished runs from this dashboard session, newest first.</p>
    {runs.length === 0 ? <p className="panel history-run">No finished runs yet.</p> :
      <ul className="run-history">
        {runs.map(run => <li className="panel history-run" key={run.id}>
          <article aria-label={run.topic}>
            <h2>{run.topic}</h2>
            <p className="run-facts"><strong className={run.status === 'Failed' ? 'run-failed' : 'run-completed'}>{run.status}</strong>
              <span>{run.mode === 'live' ? 'Live AI agent' : 'Offline simulation'}</span><span>{run.eventCount} {run.eventCount === 1 ? 'event' : 'events'}</span>
              <span>{run.tools.length} tool {run.tools.length === 1 ? 'result' : 'results'}</span>
            </p>
            {run.error && <p className="run-failed">{run.error}</p>}
            {run.tools.length > 0 && <ul className="history-tools">
              {run.tools.map(tool => <li key={tool.id}><strong>{tool.name}</strong><p>{toolResult(tool.content)}</p></li>)}
            </ul>}
          </article>
        </li>)}
      </ul>
    }
  </section>;
}
