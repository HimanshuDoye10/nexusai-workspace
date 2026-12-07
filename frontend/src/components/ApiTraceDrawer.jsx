import { Terminal, Trash2, X } from 'lucide-react';

export default function ApiTraceDrawer({ open, traces, onClear, onClose }) {
  if (!open) return null;

  return (
    <aside className="inspector-drawer" aria-label="API Call Inspector">
      <div className="inspector-head">
        <div className="row-gap">
          <Terminal size={16} />
          <strong>Live API Logs</strong>
          <span className="muted">({traces.length})</span>
        </div>
        <div className="row-gap">
          <button
            type="button"
            className="btn btn-ghost btn-sm"
            onClick={onClear}
            disabled={traces.length === 0}
          >
            <Trash2 size={13} /> Clear
          </button>
          <button type="button" className="icon-btn" onClick={onClose} aria-label="Close">
            <X size={16} />
          </button>
        </div>
      </div>

      <div className="inspector-body">
        {traces.length === 0 ? (
          <p className="muted">No API requests recorded yet in this session.</p>
        ) : (
          <div className="trace-list">
            {traces.map((t) => (
              <details key={t.id} className="trace-item" open={traces[0].id === t.id}>
                <summary className="trace-summary">
                  <span className={`http-badge ${t.ok ? 'http-ok' : 'http-err'}`}>
                    {t.status || 'NET'}
                  </span>
                  <code className="trace-path">
                    {t.method} {t.path}
                  </code>
                  <span className="trace-time">
                    {t.durationMs}ms · {t.timestamp}
                  </span>
                </summary>
                <pre className="trace-json">{JSON.stringify(t.response, null, 2)}</pre>
              </details>
            ))}
          </div>
        )}
      </div>
    </aside>
  );
}
