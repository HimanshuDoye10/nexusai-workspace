import { useCallback, useEffect, useMemo, useState } from 'react';
import {
  BookOpen,
  ChevronRight,
  Database,
  FileText,
  FileUp,
  RefreshCw,
  Search,
  UploadCloud,
} from 'lucide-react';
import { workspaceApi } from '../api/workspaceApi';
import { ALL_DEPARTMENTS, formatDepartmentName } from '../constants/org';

const ACCESS_OPTIONS = [
  { value: 'public', label: 'Company Public' },
  { value: 'department', label: 'Department Only' },
  { value: 'private', label: 'Personal Private' },
  { value: 'executive', label: 'Executive Only' },
];

function getAllowedAccessOptions(user, isAdmin) {
  if (isAdmin) return ACCESS_OPTIONS;
  if (user.role === 'manager') {
    return ACCESS_OPTIONS.filter((opt) => opt.value !== 'executive');
  }
  return ACCESS_OPTIONS.filter((opt) => opt.value === 'private');
}

function getAllowedDepartments(user, isAdmin) {
  if (isAdmin) return ALL_DEPARTMENTS;
  if (user.role === 'manager') {
    return Array.from(new Set([user.department, 'general'].filter(Boolean)));
  }
  return Array.from(new Set([user.department || 'general']));
}

const PAGE_SIZE = 25;

function DocumentList({ documents }) {
  const [filter, setFilter] = useState('');
  const [level, setLevel] = useState('all');
  const [dept, setDept] = useState('all');
  const [limit, setLimit] = useState(PAGE_SIZE);
  const [openId, setOpenId] = useState(null);

  const levels = useMemo(() => [...new Set(documents.map((d) => d.access_level))].sort(), [documents]);
  const depts = useMemo(() => [...new Set(documents.map((d) => d.department))].sort(), [documents]);

  const needle = filter.trim().toLowerCase();
  const filtered = documents.filter(
    (d) =>
      (level === 'all' || d.access_level === level) &&
      (dept === 'all' || d.department === dept) &&
      (!needle ||
        d.source.toLowerCase().includes(needle) ||
        String(d.owner_id || '').toLowerCase().includes(needle)),
  );
  const shown = filtered.slice(0, limit);

  function resetPaging(setter) {
    return (e) => {
      setter(e.target.value);
      setLimit(PAGE_SIZE);
    };
  }

  return (
    <>
      <div className="doc-toolbar">
        <div className="doc-filter">
          <Search size={14} />
          <input
            value={filter}
            onChange={resetPaging(setFilter)}
            placeholder="Filter by file name or owner…"
            aria-label="Filter documents"
          />
        </div>
        <select className="status-filter-select" value={level} onChange={resetPaging(setLevel)} aria-label="Access level">
          <option value="all">All access</option>
          {levels.map((l) => (
            <option key={l} value={l}>
              {l}
            </option>
          ))}
        </select>
        <select className="status-filter-select" value={dept} onChange={resetPaging(setDept)} aria-label="Department">
          <option value="all">All departments</option>
          {depts.map((d) => (
            <option key={d} value={d}>
              {formatDepartmentName(d)}
            </option>
          ))}
        </select>
      </div>

      {filtered.length === 0 ? (
        <p className="compact-empty">No documents match these filters.</p>
      ) : (
        <ul className="doc-list">
          {shown.map((doc) => {
            const open = openId === doc.id;
            return (
              <li key={doc.id} className={`doc-row ${open ? 'open' : ''}`}>
                <button
                  type="button"
                  className="doc-row-main"
                  aria-expanded={open}
                  onClick={() => setOpenId(open ? null : doc.id)}
                >
                  <ChevronRight size={14} className="doc-row-chevron" />
                  <FileText size={15} className="doc-row-icon" />
                  <span className="doc-row-name" title={doc.source}>
                    {doc.source}
                  </span>
                  <span className="doc-row-meta">{formatDepartmentName(doc.department)}</span>
                  <span className="doc-row-meta">{doc.owner_id}</span>
                  <span className="doc-row-meta doc-row-chunks">{doc.chunks_created} chunks</span>
                  <span className={`tier-pill tier-${doc.access_level}`}>{doc.access_level}</span>
                </button>
                {open ? <p className="doc-row-preview">{doc.preview}</p> : null}
              </li>
            );
          })}
        </ul>
      )}

      <div className="doc-list-foot">
        <span className="muted">
          Showing {shown.length} of {filtered.length}
          {filtered.length !== documents.length ? ` (filtered from ${documents.length})` : ''}
        </span>
        {filtered.length > shown.length ? (
          <button type="button" className="btn btn-ghost btn-sm" onClick={() => setLimit((n) => n + PAGE_SIZE)}>
            Show more
          </button>
        ) : null}
      </div>
    </>
  );
}

export default function KnowledgePanel({ token, user, isAdmin }) {
  const allowedDepts = getAllowedDepartments(user, isAdmin);
  const allowedLevels = getAllowedAccessOptions(user, isAdmin);

  const [mode, setMode] = useState('file');
  const [department, setDepartment] = useState(
    isAdmin ? 'general' : user.department || 'general',
  );
  const [accessLevel, setAccessLevel] = useState(
    isAdmin || user.role === 'manager' ? 'department' : 'private',
  );
  const [sourceName, setSourceName] = useState('');
  const [rawText, setRawText] = useState('');
  const [selectedFile, setSelectedFile] = useState(null);
  const [ownerOverride, setOwnerOverride] = useState('');
  const [ingesting, setIngesting] = useState(false);
  const [ingestNotice, setIngestNotice] = useState(null);

  const [docsData, setDocsData] = useState(null);
  const [docsLoading, setDocsLoading] = useState(false);
  const [docsError, setDocsError] = useState(null);

  const [query, setQuery] = useState('');
  const [topK, setTopK] = useState(5);
  const [searching, setSearching] = useState(false);
  const [searchError, setSearchError] = useState(null);
  const [searchResults, setSearchResults] = useState(null);
  const [searchPlan, setSearchPlan] = useState(null);

  const loadDocuments = useCallback(async () => {
    setDocsLoading(true);
    setDocsError(null);
    try {
      const data = await workspaceApi.getDocuments(token, 200);
      setDocsData(data);
    } catch (err) {
      setDocsError(err.message);
    } finally {
      setDocsLoading(false);
    }
  }, [token]);

  useEffect(() => {
    let cancelled = false;
    workspaceApi
      .getDocuments(token, 200)
      .then((data) => {
        if (!cancelled) {
          setDocsData(data);
          setDocsError(null);
        }
      })
      .catch((err) => {
        if (!cancelled) {
          setDocsError(err.message);
        }
      });
    return () => {
      cancelled = true;
    };
  }, [token]);

  async function handleIngest(e) {
    e.preventDefault();
    setIngesting(true);
    setIngestNotice(null);
    try {
      let res;
      if (mode === 'file') {
        if (!selectedFile) {
          setIngestNotice({ type: 'error', text: 'Select a file (.txt, .md, .pdf, .csv, .json) first.' });
          setIngesting(false);
          return;
        }
        res = await workspaceApi.ingestFile(token, {
          file: selectedFile,
          department,
          access_level: accessLevel,
          owner_id: isAdmin && ownerOverride ? ownerOverride : undefined,
        });
        setSelectedFile(null);
      } else {
        res = await workspaceApi.ingestText(token, {
          text: rawText,
          source: sourceName.trim() || 'workspace_note.txt',
          department,
          access_level: accessLevel,
          owner_id: isAdmin && ownerOverride ? ownerOverride : undefined,
        });
        setRawText('');
        setSourceName('');
      }
      setIngestNotice({
        type: 'success',
        text: `Indexed '${res.source}' (${res.chunks_created} vector chunks) into ${formatDepartmentName(res.department)} [${res.access_level}].`,
      });
      await loadDocuments();
    } catch (err) {
      setIngestNotice({ type: 'error', text: err.message });
    } finally {
      setIngesting(false);
    }
  }

  async function handleSearch(e) {
    e.preventDefault();
    if (!query.trim()) return;
    setSearching(true);
    setSearchError(null);
    try {
      const res = await workspaceApi.retrieve(token, {
        query: query.trim(),
        top_k: Number(topK),
      });
      setSearchResults(res.results || []);
      setSearchPlan(res.plan || null);
    } catch (err) {
      setSearchError(err.message);
    } finally {
      setSearching(false);
    }
  }

  return (
    <div className="stack-lg">
      <div className="knowledge-top-grid">
        <section className="card">
          <div className="card-header">
            <div>
              <h3 className="section-title">
                <UploadCloud size={16} /> Add Company Knowledge
              </h3>
              <p className="muted">
                Stores original content in MongoDB and Gemini embeddings in Qdrant
              </p>
            </div>
          </div>

          <div className="segmented-tabs two-seg">
            <button
              type="button"
              className={`seg-tab ${mode === 'file' ? 'active' : ''}`}
              onClick={() => {
                setMode('file');
                setIngestNotice(null);
              }}
            >
              <FileUp size={14} /> Upload Document
            </button>
            <button
              type="button"
              className={`seg-tab ${mode === 'text' ? 'active' : ''}`}
              onClick={() => {
                setMode('text');
                setIngestNotice(null);
              }}
            >
              <FileText size={14} /> Paste Text
            </button>
          </div>

          {ingestNotice ? (
            <div className={`alert alert-${ingestNotice.type}`}>{ingestNotice.text}</div>
          ) : null}

          <form className="form-stack" onSubmit={handleIngest}>
            <div className="two-col">
              <label className="field">
                <span>Department</span>
                <select
                  value={department}
                  onChange={(e) => setDepartment(e.target.value)}
                >
                  {allowedDepts.map((dept) => (
                    <option key={dept} value={dept}>
                      {formatDepartmentName(dept)}
                    </option>
                  ))}
                </select>
              </label>

              <label className="field">
                <span>Visibility Tier</span>
                <select
                  value={accessLevel}
                  onChange={(e) => setAccessLevel(e.target.value)}
                >
                  {allowedLevels.map((opt) => (
                    <option key={opt.value} value={opt.value}>
                      {opt.label}
                    </option>
                  ))}
                </select>
              </label>
            </div>

            {isAdmin ? (
              <label className="field">
                <span>Assign Owner Username (Optional)</span>
                <input
                  type="text"
                  value={ownerOverride}
                  onChange={(e) => setOwnerOverride(e.target.value)}
                  placeholder={`Defaults to ${user.username}`}
                />
              </label>
            ) : null}

            {mode === 'file' ? (
              <label className="field">
                <span>Select File (.txt, .md, .pdf, .csv, .json)</span>
                <input
                  type="file"
                  accept=".txt,.md,.pdf,.csv,.json"
                  onChange={(e) => setSelectedFile(e.target.files?.[0] || null)}
                />
              </label>
            ) : (
              <>
                <label className="field">
                  <span>Document Title / Source</span>
                  <input
                    type="text"
                    value={sourceName}
                    onChange={(e) => setSourceName(e.target.value)}
                    placeholder="e.g. q4_sales_notes.md"
                  />
                </label>
                <label className="field">
                  <span>Content *</span>
                  <textarea
                    rows={4}
                    required
                    value={rawText}
                    onChange={(e) => setRawText(e.target.value)}
                    placeholder="Paste policy, runbook, or notes to index..."
                  />
                </label>
              </>
            )}

            <button type="submit" className="btn btn-primary" disabled={ingesting}>
              <UploadCloud size={15} />
              {ingesting ? 'Indexing with Gemini...' : 'Index into Knowledge Base'}
            </button>
          </form>
        </section>

        <section className="card">
          <div className="card-header">
            <div>
              <h3 className="section-title">
                Semantic Knowledge Search
              </h3>
              <p className="muted">
                Filtered live in Qdrant for <strong>{user.role}</strong> ({formatDepartmentName(user.department)})
              </p>
            </div>
          </div>

          <form className="form-stack" onSubmit={handleSearch}>
            <div className="search-row">
              <input
                type="text"
                required
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                placeholder="Ask or search e.g. casual leave days, holiday calendar, pricing..."
              />
              <select
                className="topk-select"
                value={topK}
                onChange={(e) => setTopK(e.target.value)}
                aria-label="Top results count"
              >
                <option value={3}>Top 3</option>
                <option value={5}>Top 5</option>
                <option value={10}>Top 10</option>
              </select>
              <button type="submit" className="btn btn-primary" disabled={searching}>
                <Search size={15} />
                {searching ? 'Searching...' : 'Search'}
              </button>
            </div>
          </form>

          {searchError ? (
            <div className="alert alert-error">{searchError}</div>
          ) : null}

          <div className="search-results-wrap">
            {searchPlan && searchResults !== null ? (
              <p className="search-plan" title={searchPlan.queries?.join(' | ')}>
                Searched with <strong>{searchPlan.strategy}</strong>
                {searchPlan.reranked ? ' + reranked' : ''}
                {searchPlan.decided_by === 'gemini' ? ' (planned by Gemini)' : ''} · {searchPlan.reason}
              </p>
            ) : null}
            {searchResults === null ? (
              <div className="empty-state compact-empty">
                <Search size={20} className="muted" />
                <p className="muted">
                  Run a query to verify which documents your current role can retrieve.
                </p>
              </div>
            ) : searchResults.length === 0 ? (
              <div className="empty-state compact-empty">
                <strong>No authorized matches</strong>
                <p className="muted">
                  Either no documents matched your query, or matching records are restricted for your role.
                </p>
              </div>
            ) : (
              <div className="results-list">
                {searchResults.map((hit, idx) => {
                  const pct =
                    typeof hit.score === 'number'
                      ? `${Math.round(hit.score * 100)}% match`
                      : 'Match';
                  return (
                    <article key={`${hit.metadata?.source || idx}-${idx}`} className="result-card">
                      <div className="result-top">
                        <strong title={hit.metadata?.source || `Chunk #${idx + 1}`}>
                          {hit.metadata?.source || `Chunk #${idx + 1}`}
                        </strong>
                        <div className="row-gap">
                          <span className="access-tag access-open">{pct}</span>
                          <span className="tier-pill">
                            {hit.metadata?.department || 'general'} · {hit.metadata?.access_level || 'department'}
                          </span>
                        </div>
                      </div>
                      <p className="result-text">{hit.text}</p>
                    </article>
                  );
                })}
              </div>
            )}
          </div>
        </section>
      </div>

      <section className="card">
        <div className="card-header">
          <div>
            <h3 className="section-title">
              <BookOpen size={16} /> Accessible Company Documents
            </h3>
            <p className="muted">
              {docsData
                ? `${docsData.accessible_documents} visible document(s) in MongoDB · ${docsData.total_vectors_in_collection} total vectors in Qdrant`
                : 'Loading document inventory...'}
            </p>
          </div>
          <button
            type="button"
            className="btn btn-ghost btn-sm"
            onClick={loadDocuments}
            disabled={docsLoading}
          >
            <RefreshCw size={14} className={docsLoading ? 'spin' : ''} />
            Refresh
          </button>
        </div>

        {docsError ? <div className="alert alert-error">{docsError}</div> : null}

        {docsData && docsData.documents?.length === 0 ? (
          <div className="empty-state">
            <Database size={22} className="muted" />
            <strong>No documents visible yet</strong>
            <p className="muted">
              Upload a document above or run the seed script to populate company knowledge.
            </p>
          </div>
        ) : docsData?.documents ? (
          <DocumentList documents={docsData.documents} />
        ) : null}
      </section>
    </div>
  );
}
