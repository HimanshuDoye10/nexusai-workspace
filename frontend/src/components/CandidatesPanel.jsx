import { useCallback, useEffect, useState } from 'react';
import { RefreshCw, RotateCcw, Search, Trash2, UploadCloud, Users } from 'lucide-react';
import { candidateApi } from '../api/candidateApi';

const FIELDS = [
  'engineering',
  'science',
  'commerce',
  'management',
  'arts',
  'law',
  'medicine',
  'design',
  'other',
];

const EMPTY_FILTERS = { field: '', min_years: '', max_years: '', city: '', skills: '', q: '', limit: 10 };

function titleCase(text) {
  return text ? text.replace(/\b\w/g, (c) => c.toUpperCase()) : '—';
}

function StatsBar({ stats, onRetry, retrying }) {
  if (!stats) return null;
  const inQueue = stats.pending + stats.processing;
  return (
    <div className="cand-stats">
      <span>
        <strong>{stats.ready}</strong> searchable
      </span>
      {inQueue > 0 ? (
        <span>
          <RefreshCw size={12} className="spin" /> <strong>{inQueue}</strong> being read
        </span>
      ) : null}
      {stats.duplicate > 0 ? (
        <span>
          <strong>{stats.duplicate}</strong> duplicates
        </span>
      ) : null}
      {stats.failed > 0 ? (
        <span className="cand-stats-failed">
          <strong>{stats.failed}</strong> failed
          <button type="button" className="link-btn" onClick={onRetry} disabled={retrying}>
            <RotateCcw size={12} /> Retry
          </button>
        </span>
      ) : null}
    </div>
  );
}

export default function CandidatesPanel({ token }) {
  const [stats, setStats] = useState(null);
  const [files, setFiles] = useState([]);
  const [uploading, setUploading] = useState(false);
  const [uploadResult, setUploadResult] = useState(null);
  const [filters, setFilters] = useState(EMPTY_FILTERS);
  const [result, setResult] = useState(null);
  const [searching, setSearching] = useState(false);
  const [retrying, setRetrying] = useState(false);
  const [error, setError] = useState(null);
  const [fileInputKey, setFileInputKey] = useState(0);

  const loadStats = useCallback(async () => {
    try {
      setStats(await candidateApi.stats(token));
    } catch (err) {
      setError(err.message);
    }
  }, [token]);

  useEffect(() => {
    let cancelled = false;
    candidateApi
      .stats(token)
      .then((s) => {
        if (!cancelled) setStats(s);
      })
      .catch((err) => {
        if (!cancelled) setError(err.message);
      });
    return () => {
      cancelled = true;
    };
  }, [token]);

  // While resumes are being read, refresh the progress every few seconds.
  const inQueue = stats ? stats.pending + stats.processing : 0;
  useEffect(() => {
    if (!inQueue) return undefined;
    const timer = setInterval(loadStats, 4000);
    return () => clearInterval(timer);
  }, [inQueue, loadStats]);

  async function handleUpload(e) {
    e.preventDefault();
    if (!files.length) return;
    setUploading(true);
    setError(null);
    setUploadResult(null);
    try {
      setUploadResult(await candidateApi.upload(token, files));
      setFiles([]);
      setFileInputKey((k) => k + 1);
      await loadStats();
    } catch (err) {
      setError(err.message);
    } finally {
      setUploading(false);
    }
  }

  async function runSearch(nextFilters = filters) {
    setSearching(true);
    setError(null);
    try {
      setResult(await candidateApi.search(token, nextFilters));
    } catch (err) {
      setError(err.message);
    } finally {
      setSearching(false);
    }
  }

  async function handleRetry() {
    setRetrying(true);
    try {
      await candidateApi.retryFailed(token);
      await loadStats();
    } catch (err) {
      setError(err.message);
    } finally {
      setRetrying(false);
    }
  }

  async function handleDelete(code) {
    if (!window.confirm(`Delete candidate ${code} and their resume?`)) return;
    try {
      await candidateApi.remove(token, code);
      await Promise.all([loadStats(), runSearch()]);
    } catch (err) {
      setError(err.message);
    }
  }

  const setFilter = (key) => (e) => setFilters((f) => ({ ...f, [key]: e.target.value }));
  const rejected = uploadResult?.results.filter((r) => r.status === 'rejected') || [];

  return (
    <div className="stack-lg">
      <section className="card">
        <div className="card-header">
          <div>
            <h3 className="section-title">
              <Users size={16} /> Candidates
            </h3>
            <p className="muted">
              Upload resumes; each one is read once, then searchable by field, experience, city
              and skills. Visible to HR staff only.
            </p>
          </div>
          <StatsBar stats={stats} onRetry={handleRetry} retrying={retrying} />
        </div>

        <form className="cand-upload" onSubmit={handleUpload}>
          <input
            key={fileInputKey}
            type="file"
            multiple
            accept=".pdf,.txt,.md"
            onChange={(e) => setFiles(Array.from(e.target.files || []))}
            aria-label="Resume files"
          />
          <button type="submit" className="btn btn-primary btn-sm" disabled={uploading || !files.length}>
            <UploadCloud size={14} />
            {uploading ? 'Uploading…' : `Upload ${files.length || ''} resume${files.length === 1 ? '' : 's'}`}
          </button>
          <span className="muted cand-hint">PDF, TXT or MD · up to 200 files at once</span>
        </form>

        {uploadResult ? (
          <div className="cand-upload-result">
            {uploadResult.queued} queued · {uploadResult.duplicates} already uploaded ·{' '}
            {uploadResult.rejected} rejected
            {rejected.length ? (
              <ul>
                {rejected.slice(0, 8).map((r) => (
                  <li key={r.file}>
                    <code>{r.file}</code> — {r.reason}
                  </li>
                ))}
                {rejected.length > 8 ? <li>…and {rejected.length - 8} more</li> : null}
              </ul>
            ) : null}
          </div>
        ) : null}
      </section>

      <section className="card">
        <form
          className="cand-filters"
          onSubmit={(e) => {
            e.preventDefault();
            runSearch();
          }}
        >
          <select className="status-filter-select" value={filters.field} onChange={setFilter('field')} aria-label="Field">
            <option value="">Any field</option>
            {FIELDS.map((f) => (
              <option key={f} value={f}>
                {titleCase(f)}
              </option>
            ))}
          </select>
          <input type="number" min="0" step="0.5" placeholder="Min yrs" value={filters.min_years} onChange={setFilter('min_years')} aria-label="Minimum years of experience" />
          <input type="number" min="0" step="0.5" placeholder="Max yrs" value={filters.max_years} onChange={setFilter('max_years')} aria-label="Maximum years of experience" />
          <input placeholder="City" value={filters.city} onChange={setFilter('city')} aria-label="City" />
          <input placeholder="Skills, comma-separated" value={filters.skills} onChange={setFilter('skills')} aria-label="Skills" />
          <input placeholder="Keywords (e.g. cloud migration)" value={filters.q} onChange={setFilter('q')} aria-label="Keywords" />
          <select className="status-filter-select" value={filters.limit} onChange={setFilter('limit')} aria-label="Results">
            {[10, 25, 50].map((n) => (
              <option key={n} value={n}>
                Top {n}
              </option>
            ))}
          </select>
          <button type="submit" className="btn btn-primary btn-sm" disabled={searching}>
            <Search size={14} /> {searching ? 'Searching…' : 'Search'}
          </button>
          <button
            type="button"
            className="btn btn-ghost btn-sm"
            onClick={() => {
              setFilters(EMPTY_FILTERS);
              setResult(null);
            }}
          >
            Clear
          </button>
        </form>

        {error ? <div className="alert alert-error">{error}</div> : null}

        {result === null ? (
          <p className="compact-empty">
            Set filters and search, or ask in Agent Chat: “10 engineers with 5+ years in Pune”.
          </p>
        ) : result.candidates.length === 0 ? (
          <p className="compact-empty">No candidates match. Try relaxing a filter.</p>
        ) : (
          <>
            <p className="muted cand-count">
              Showing {result.returned} of {result.total_matched} matching candidates
            </p>
            <div className="cand-table-wrap">
              <table className="cand-table">
                <thead>
                  <tr>
                    <th>Code</th>
                    <th>Name</th>
                    <th>Years</th>
                    <th>City</th>
                    <th>Field</th>
                    <th>Skills</th>
                    <th>Email</th>
                    <th aria-label="Actions" />
                  </tr>
                </thead>
                <tbody>
                  {result.candidates.map((c) => (
                    <tr key={c.candidate_code}>
                      <td>
                        <code>{c.candidate_code}</code>
                      </td>
                      <td title={[c.current_title, c.current_company].filter(Boolean).join(' · ')}>
                        <strong>{c.full_name}</strong>
                        {c.current_title ? <small>{c.current_title}</small> : null}
                      </td>
                      <td>{c.experience_years ?? '—'}</td>
                      <td>{titleCase(c.city)}</td>
                      <td>{titleCase(c.field_category)}</td>
                      <td title={c.skills.join(', ')}>
                        {c.skills.slice(0, 4).join(', ')}
                        {c.skills.length > 4 ? ` +${c.skills.length - 4}` : ''}
                      </td>
                      <td>{c.email ? <a href={`mailto:${c.email}`}>{c.email}</a> : '—'}</td>
                      <td>
                        <button
                          type="button"
                          className="msg-action"
                          onClick={() => handleDelete(c.candidate_code)}
                          aria-label={`Delete ${c.candidate_code}`}
                          title="Delete"
                        >
                          <Trash2 size={15} />
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </>
        )}
      </section>
    </div>
  );
}
