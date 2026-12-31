import { createContext, FormEvent, ReactNode, useContext, useEffect, useState } from 'react';
import { createRoot } from 'react-dom/client';
import { BrowserRouter, Link, Navigate, NavLink, Outlet, Route, Routes, useNavigate, useOutletContext, useParams } from 'react-router-dom';
import { QueryClient, QueryClientProvider, useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Activity, AlertTriangle, Boxes, ChevronLeft, ChevronRight, CloudUpload, History, LayoutDashboard, LogOut, Pencil, Plus, RefreshCw, ShieldCheck, Sparkles, Users, X } from 'lucide-react';
import { Bar, BarChart, Cell, Pie, PieChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import './style.css';

const API_BASE = import.meta.env.VITE_API_URL ?? (import.meta.env.DEV ? 'http://localhost:8000' : '');
const queryClient = new QueryClient({ defaultOptions: { queries: { staleTime: 15_000, retry: 1, refetchOnWindowFocus: false } } });

type Role = 'admin' | 'engineer' | 'viewer';
type Health = 'healthy' | 'degraded' | 'down';
type User = { id: string; email: string; name: string; role: Role; is_active?: boolean };
type Service = { id: string; name: string; owner: string; environment: 'dev' | 'staging' | 'prod'; repo_url: string | null; health: Health; health_status: Health };
type IncidentEvent = { id: string; kind: string; body: string; old_status: string | null; new_status: string | null; author_id: string; created_at: string };
type Incident = { id: string; title: string; description: string; severity: 'SEV1' | 'SEV2' | 'SEV3' | 'SEV4'; status: 'open' | 'investigating' | 'resolved' | 'closed'; service_id: string; service: string; assignee_id: string | null; assignee: string | null; created_at: string; resolved_at: string | null; closed_at: string | null; mttr_minutes: number | null; timeline: IncidentEvent[] };
type Deployment = { id: string; service_id: string; service: string; version: string; environment: string; status: 'pending' | 'succeeded' | 'failed' | 'rolled_back'; deployed_by_id: string | null; deployed_by: string; deployed_at: string };
type Dashboard = { open_incidents_by_severity: Record<string, number>; services_by_health: Record<string, number>; deployments_last_7_days: number; average_mttr_minutes: number | null; recent_incidents: Incident[] };
type Page<T> = { items: T[]; total: number; page: number; size: number };
type AuditEntry = { id: string; actor_email: string | null; action: string; resource_type: string; resource_id: string | null; details: Record<string, unknown>; request_id: string | null; created_at: string };
type Draft = { type: 'summary' | 'postmortem'; mode: string; summary?: string; postmortem?: { impact: string; timeline: string[]; likely_root_cause: string; action_items: string[] }; estimated_cost_usd?: number };

class ApiError extends Error {
  status: number;
  constructor(message: string, status: number) { super(message); this.status = status; }
}

let refreshPromise: Promise<string | null> | null = null;

async function tryRefreshAccessToken(): Promise<string | null> {
  const refreshToken = localStorage.getItem('refresh_token');
  if (!refreshToken) return null;
  if (!refreshPromise) {
    refreshPromise = fetch(`${API_BASE}/api/auth/refresh`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ refresh_token: refreshToken }),
    })
      .then(async (res) => {
        if (!res.ok) return null;
        const data = (await res.json()) as { access_token: string; refresh_token: string };
        localStorage.setItem('token', data.access_token);
        localStorage.setItem('refresh_token', data.refresh_token);
        window.dispatchEvent(new CustomEvent('opspilot:token-refreshed', { detail: data.access_token }));
        return data.access_token;
      })
      .catch(() => null)
      .finally(() => { refreshPromise = null; });
  }
  return refreshPromise;
}

async function api<T>(path: string, token?: string, init: RequestInit = {}, retried = false): Promise<T> {
  const response = await fetch(`${API_BASE}${path}`, {
    ...init,
    headers: {
      ...(init.body ? { 'Content-Type': 'application/json' } : {}),
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
      ...init.headers,
    },
  });
  if (response.status === 401 && token && !retried && !path.startsWith('/api/auth/')) {
    const renewed = await tryRefreshAccessToken();
    if (renewed) return api<T>(path, renewed, init, true);
  }
  const payload = await response.json().catch(() => null) as { error?: { message?: string }; detail?: string } | null;
  if (!response.ok) {
    if (response.status === 401 && token) {
      window.dispatchEvent(new Event('opspilot:unauthorized'));
    }
    throw new ApiError(payload?.error?.message ?? payload?.detail ?? `Request failed (${response.status})`, response.status);
  }
  return payload as T;
}

type Session = { token: string | null; setToken: (token: string | null) => void };
const SessionContext = createContext<Session | null>(null);
function useSession(): Session {
  const value = useContext(SessionContext);
  if (!value) throw new Error('Session context is missing');
  return value;
}
type WorkspaceContext = { user: User; token: string };
function useWorkspace(): WorkspaceContext { return useOutletContext<WorkspaceContext>(); }

function App() {
  const [token, setTokenState] = useState<string | null>(() => localStorage.getItem('token'));
  useEffect(() => {
    const expireSession = () => {
      localStorage.removeItem('token');
      localStorage.removeItem('refresh_token');
      setTokenState(null);
      queryClient.clear();
    };
    const syncRefreshed = (event: Event) => {
      const next = (event as CustomEvent<string>).detail;
      if (next) setTokenState(next);
    };
    window.addEventListener('opspilot:unauthorized', expireSession);
    window.addEventListener('opspilot:token-refreshed', syncRefreshed);
    return () => {
      window.removeEventListener('opspilot:unauthorized', expireSession);
      window.removeEventListener('opspilot:token-refreshed', syncRefreshed);
    };
  }, []);
  const setToken = (value: string | null) => {
    if (value) localStorage.setItem('token', value);
    else {
      localStorage.removeItem('token');
      localStorage.removeItem('refresh_token');
    }
    setTokenState(value);
  };
  return <SessionContext.Provider value={{ token, setToken }}>
    <Routes>
      <Route path="/login" element={<LoginPage />} />
      <Route element={<ProtectedWorkspace />}>
        <Route element={<Shell />}>
          <Route index element={<Navigate to="/dashboard" replace />} />
          <Route path="dashboard" element={<DashboardPage />} />
          <Route path="incidents" element={<IncidentsPage />} />
          <Route path="incidents/:id" element={<IncidentDetailPage />} />
          <Route path="services" element={<ServicesPage />} />
          <Route path="deployments" element={<DeploymentsPage />} />
          <Route path="users" element={<UsersPage />} />
          <Route path="audit" element={<AuditPage />} />
        </Route>
      </Route>
      <Route path="*" element={<Navigate to="/dashboard" replace />} />
    </Routes>
  </SessionContext.Provider>;
}

function LoginPage() {
  const { token, setToken } = useSession();
  const navigate = useNavigate();
  const [error, setError] = useState('');
  const login = useMutation({
    mutationFn: (values: { email: string; password: string }) => api<{ access_token: string; refresh_token?: string }>('/api/auth/login', undefined, { method: 'POST', body: JSON.stringify(values) }),
    onSuccess: (result) => {
      if (result.refresh_token) localStorage.setItem('refresh_token', result.refresh_token);
      setToken(result.access_token);
      setError('');
      navigate('/dashboard', { replace: true });
    },
    onError: (reason) => setError(reason instanceof Error ? reason.message : 'Could not sign in'),
  });
  if (token) return <Navigate to="/dashboard" replace />;
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    login.mutate({ email: String(form.get('email')), password: String(form.get('password')) });
  }
  return <main className="login"><section className="loginbox">
    <div className="brand"><ShieldCheck /> OpsPilot</div>
    <p className="eyebrow">INCIDENT OPERATIONS PLATFORM</p>
    <h1>Good operations start with clear context.</h1>
    <p className="muted">Sign in to manage incidents, deployments and service health.</p>
    <form onSubmit={submit}>
      <label>Email<input name="email" type="email" required autoComplete="username" /></label>
      <label>Password<input name="password" type="password" required autoComplete="current-password" /></label>
      <button className="primary" disabled={login.isPending}>{login.isPending ? 'Signing in…' : 'Sign in'}</button>
    </form>
    {error && <ErrorNotice message={error} />}
  </section></main>;
}

function ProtectedWorkspace() {
  const { token, setToken } = useSession();
  const currentUser = useQuery({ queryKey: ['me', token], queryFn: () => api<User>('/api/auth/me', token ?? undefined), enabled: Boolean(token) });
  useEffect(() => {
    if (currentUser.error instanceof ApiError && currentUser.error.status === 401) setToken(null);
  }, [currentUser.error, setToken]);
  if (!token) return <Navigate to="/login" replace />;
  if (currentUser.isPending) return <main className="loading-screen">Loading your workspace…</main>;
  if (currentUser.error instanceof ApiError && currentUser.error.status === 401) return <Navigate to="/login" replace />;
  if (currentUser.isError) return <main className="loading-screen"><ErrorNotice message={currentUser.error.message} /><button className="secondary" onClick={() => void currentUser.refetch()}>Retry</button></main>;
  if (!currentUser.data) return <Navigate to="/login" replace />;
  return <Outlet context={{ user: currentUser.data, token } satisfies WorkspaceContext} />;
}

function Shell() {
  const workspace = useWorkspace();
  const { user } = workspace;
  const { setToken } = useSession();
  const cache = useQueryClient();
  const signOut = () => {
    const refreshToken = localStorage.getItem('refresh_token');
    if (refreshToken) {
      void fetch(`${API_BASE}/api/auth/logout`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ refresh_token: refreshToken }),
      }).catch(() => undefined);
    }
    setToken(null);
    cache.clear();
  };
  return <div className="layout">
    <a className="skip-link" href="#main-content">Skip to main content</a>
    <aside aria-label="Primary navigation">
      <Link className="brand brand-link" to="/dashboard"><ShieldCheck /> OpsPilot</Link>
      <p className="eyebrow">WORKSPACE</p>
      <NavLink to="/dashboard" className={({ isActive }) => `nav ${isActive ? 'active' : ''}`}><LayoutDashboard size={18} />Overview</NavLink>
      <NavLink to="/incidents" className={({ isActive }) => `nav ${isActive ? 'active' : ''}`}><AlertTriangle size={18} />Incidents</NavLink>
      <NavLink to="/services" className={({ isActive }) => `nav ${isActive ? 'active' : ''}`}><Boxes size={18} />Services</NavLink>
      <NavLink to="/deployments" className={({ isActive }) => `nav ${isActive ? 'active' : ''}`}><CloudUpload size={18} />Deployments</NavLink>
      {user.role === 'admin' && <NavLink to="/users" className={({ isActive }) => `nav ${isActive ? 'active' : ''}`}><Users size={18} />Users</NavLink>}
      {user.role === 'admin' && <NavLink to="/audit" className={({ isActive }) => `nav ${isActive ? 'active' : ''}`}><History size={18} />Audit Log</NavLink>}
      <div className="sidebottom"><span>{user.name}<small>{user.role}</small></span><button aria-label="Sign out" className="iconbtn" onClick={signOut}><LogOut size={18} /></button></div>
    </aside>
    <main id="main-content" className="content" tabIndex={-1}><Outlet context={workspace} /></main>
  </div>;
}

function PageHeader({ title, eyebrow, onRefresh, refreshing = false }: { title: string; eyebrow: string; onRefresh?: () => void; refreshing?: boolean }) {
  return <header><div><p className="eyebrow">OPERATIONS / {eyebrow}</p><h1>{title}</h1></div>{onRefresh && <button className="secondary" onClick={onRefresh} disabled={refreshing}><RefreshCw size={16} />Refresh</button>}</header>;
}
function ErrorNotice({ message }: { message: string }) { return <div className="errorbar" role="alert">{message}</div>; }
function QueryState({ loading, error, empty, children }: { loading: boolean; error: unknown; empty?: boolean; children?: ReactNode }) {
  if (loading) return <section className="panel state-message"><Activity size={18} />Loading data…</section>;
  if (error) return <ErrorNotice message={error instanceof Error ? error.message : 'Could not load data'} />;
  if (empty) return <section className="panel muted empty">Nothing to show yet.</section>;
  return <>{children}</>;
}
function Metric({ title, value, note }: { title: string; value: string | number; note: string }) {
  return <section className="metric"><span>{title}</span><strong>{value}</strong><small>{note}</small></section>;
}
function currency(value: number | null | undefined) { return value == null ? 'No data' : `${value.toFixed(2)}m`; }
const nextStatus: Partial<Record<Incident['status'], Incident['status']>> = { open: 'investigating', investigating: 'resolved', resolved: 'closed' };

function IncidentTable({ rows, role, onAI }: { rows: Incident[]; role: Role; onAI?: (incident: Incident) => void }) {
  const { token } = useWorkspace();
  const cache = useQueryClient();
  const transition = useMutation({
    mutationFn: ({ incident, status }: { incident: Incident; status: Incident['status'] }) => api<Incident>(`/api/incidents/${incident.id}`, token, { method: 'PATCH', body: JSON.stringify({ status }) }),
    onSuccess: () => cache.invalidateQueries(),
  });
  return <div className="tablewrap"><table><thead><tr><th>Incident</th><th>Service</th><th>Severity</th><th>Status</th><th>MTTR</th><th>Actions</th></tr></thead>
    <tbody>{rows.map((incident) => <tr key={incident.id}>
      <td><b>{incident.title}</b><small>{incident.assignee || 'Unassigned'} · {new Date(incident.created_at).toLocaleString()}</small></td>
      <td>{incident.service}</td><td><span className={`pill ${incident.severity.toLowerCase()}`}>{incident.severity}</span></td>
      <td><span className={`pill status-${incident.status}`}>{incident.status}</span></td>
      <td>{incident.mttr_minutes == null ? '—' : `${incident.mttr_minutes}m`}</td>
      <td><div className="actions"><Link className="tiny" to={`/incidents/${incident.id}`}>View</Link>
        {role !== 'viewer' && nextStatus[incident.status] && <button className="tiny" disabled={transition.isPending} onClick={() => transition.mutate({ incident, status: nextStatus[incident.status]! })}>Next status</button>}
        {role !== 'viewer' && onAI && <button className="tiny" onClick={() => onAI(incident)}><Sparkles size={14} />AI draft</button>}
      </div></td>
    </tr>)}</tbody></table>{rows.length === 0 && <p className="muted empty">No incidents found.</p>}{transition.error && <ErrorNotice message={transition.error.message} />}</div>;
}

function useAI() {
  const { token } = useWorkspace();
  return useMutation({ mutationFn: ({ id, type }: { id: string; type: Draft['type'] }) => api<Draft>(`/api/incidents/${id}/ai-summary`, token, { method: 'POST', body: JSON.stringify({ type }) }) });
}
function DraftDialog({ draft, close }: { draft: Draft; close: () => void }) {
  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') close();
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [close]);
  return <div className="modalback" onClick={close}><section className="modal" role="dialog" aria-modal="true" aria-labelledby="draft-heading" onClick={(event) => event.stopPropagation()}>
    <div className="rowhead"><h2 id="draft-heading"><Sparkles /> AI draft: needs human review</h2><button className="iconbtn" aria-label="Close draft" onClick={close}><X /></button></div>
    <span className="pill healthy">{draft.mode} · HUMAN REVIEW REQUIRED</span>
    {draft.summary && <><h3>Summary</h3><p>{draft.summary}</p></>}
    {draft.postmortem && <><h3>Draft postmortem</h3><b>Impact</b><p>{draft.postmortem.impact}</p><b>Timeline</b><ul>{draft.postmortem.timeline.map((item, index) => <li key={index}>{item}</li>)}</ul>
    <b>Likely root cause</b><p>{draft.postmortem.likely_root_cause}</p><b>Action items</b><ul>{draft.postmortem.action_items.map((item, index) => <li key={index}>{item}</li>)}</ul></>}
    <small>AI output is a draft. Verify claims before sharing.</small>
  </section></div>;
}

function DashboardPage() {
  const { token, user } = useWorkspace();
  const [draft, setDraft] = useState<Draft | null>(null);
  const dashboard = useQuery({ queryKey: ['dashboard', token], queryFn: () => api<Dashboard>('/api/dashboard', token) });
  const ai = useAI();
  const refresh = () => dashboard.refetch();
  return <>
    <PageHeader title="Operations overview" eyebrow="OVERVIEW" onRefresh={refresh} refreshing={dashboard.isFetching} />
    {dashboard.isPending && <section className="panel state-message" role="status"><Activity size={18} />Loading dashboard…</section>}
    {dashboard.error && <ErrorNotice message={dashboard.error.message} />}
    {dashboard.data && <>
      <div className="cards">
        <Metric title="Open incidents" value={Object.values(dashboard.data.open_incidents_by_severity).reduce((sum, count) => sum + count, 0)} note="Open and investigating" />
        <Metric title="Services healthy" value={dashboard.data.services_by_health.healthy ?? 0} note={`${dashboard.data.services_by_health.degraded ?? 0} degraded · ${dashboard.data.services_by_health.down ?? 0} down`} />
        <Metric title="Deployments · 7 days" value={dashboard.data.deployments_last_7_days} note="Recent release activity" />
        <Metric title="Average MTTR" value={currency(dashboard.data.average_mttr_minutes)} note="Resolved incidents" />
      </div>
      <div className="charts">
        <section className="panel"><h3>Open incidents by severity</h3><ResponsiveContainer width="100%" height={230}><BarChart data={Object.entries(dashboard.data.open_incidents_by_severity).map(([name, value]) => ({ name, value }))}><XAxis dataKey="name" /><YAxis allowDecimals={false} /><Tooltip /><Bar dataKey="value" fill="#18a999" radius={[5, 5, 0, 0]} /></BarChart></ResponsiveContainer></section>
        <section className="panel"><h3>Service health</h3><ResponsiveContainer width="100%" height={230}><PieChart><Pie data={Object.entries(dashboard.data.services_by_health).map(([name, value]) => ({ name, value }))} dataKey="value" nameKey="name" outerRadius={78} label>{Object.keys(dashboard.data.services_by_health).map((name, index) => <Cell key={name} fill={['#18a999', '#e8a23b', '#df5d66'][index]} />)}</Pie><Tooltip /></PieChart></ResponsiveContainer></section>
      </div>
      <section className="panel"><div className="rowhead"><h3>Recent incidents</h3><Link to="/incidents">View incident register</Link></div><IncidentTable rows={dashboard.data.recent_incidents} role={user.role} onAI={(incident) => ai.mutate({ id: incident.id, type: 'summary' }, { onSuccess: setDraft })} />{ai.error && <ErrorNotice message={ai.error.message} />}</section>
    </>}
    {!dashboard.data && !dashboard.isPending && !dashboard.error && <QueryState loading={false} error={null} empty />}
    {draft && <DraftDialog draft={draft} close={() => setDraft(null)} />}
  </>;
}

function IncidentsPage() {
  const { token, user } = useWorkspace();
  const cache = useQueryClient();
  const [q, setQ] = useState('');
  const [status, setStatus] = useState('');
  const [severity, setSeverity] = useState('');
  const [serviceId, setServiceId] = useState('');
  const [page, setPage] = useState(1);
  const services = useQuery({ queryKey: ['services', token], queryFn: () => api<Page<Service>>('/api/services?size=100', token) });
  const assignees = useQuery({ queryKey: ['assignees', token], queryFn: () => api<Array<{ id: string; name: string }>>('/api/users/assignees', token), enabled: user.role !== 'viewer' });
  const incidents = useQuery({ queryKey: ['incidents', token, q, status, severity, serviceId, page], queryFn: () => {
    const params = new URLSearchParams({ page: String(page), size: '20' });
    if (q) params.set('q', q);
    if (status) params.set('status', status);
    if (severity) params.set('severity', severity);
    if (serviceId) params.set('service_id', serviceId);
    return api<Page<Incident>>(`/api/incidents?${params}`, token);
  } });
  const ai = useAI();
  const [draft, setDraft] = useState<Draft | null>(null);
  const create = useMutation({
    mutationFn: (data: { title: string; description: string; service_id: string; severity: string; assignee_id: string | null }) => api<Incident>('/api/incidents', token, { method: 'POST', body: JSON.stringify(data) }),
    onSuccess: () => { cache.invalidateQueries(); setPage(1); },
  });
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    create.mutate({ title: String(form.get('title')), description: String(form.get('description')), service_id: String(form.get('service_id')), severity: String(form.get('severity')), assignee_id: String(form.get('assignee_id') || '') || null });
    event.currentTarget.reset();
  }
  const lastPage = Math.max(1, Math.ceil((incidents.data?.total ?? 0) / (incidents.data?.size ?? 20)));
  return <>
    <PageHeader title="Incident management" eyebrow="INCIDENTS" onRefresh={() => { void incidents.refetch(); void services.refetch(); }} refreshing={incidents.isFetching} />
    <section className="panel"><div className="rowhead"><h3>Incident register</h3><div className="filters">
      <input className="search" aria-label="Search incidents" placeholder="Search incidents…" value={q} onChange={(event) => { setQ(event.target.value); setPage(1); }} />
      <select aria-label="Filter by status" value={status} onChange={(event) => { setStatus(event.target.value); setPage(1); }}><option value="">All statuses</option>{['open', 'investigating', 'resolved', 'closed'].map((item) => <option key={item}>{item}</option>)}</select>
      <select aria-label="Filter by severity" value={severity} onChange={(event) => { setSeverity(event.target.value); setPage(1); }}><option value="">All severities</option>{['SEV1', 'SEV2', 'SEV3', 'SEV4'].map((item) => <option key={item}>{item}</option>)}</select>
      <select aria-label="Filter by service" value={serviceId} onChange={(event) => { setServiceId(event.target.value); setPage(1); }}><option value="">All services</option>{services.data?.items.map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}</select>
    </div></div>
    <QueryState loading={incidents.isPending} error={incidents.error}>{incidents.data && <><IncidentTable rows={incidents.data.items} role={user.role} onAI={(incident) => ai.mutate({ id: incident.id, type: 'summary' }, { onSuccess: setDraft })} />{incidents.data.total > 0 && <Pagination page={page} lastPage={lastPage} setPage={setPage} total={incidents.data.total} />}</>}</QueryState>
    {ai.error && <ErrorNotice message={ai.error.message} />}</section>
    {user.role !== 'viewer' && <section className="panel"><h3><Plus size={17} />Record an incident</h3>
      {services.error && <ErrorNotice message={services.error.message} />}
      {services.data?.items.length === 0 && <p className="muted">Register a service before creating an incident.</p>}
      {services.data && services.data.items.length > 0 && <form className="formgrid" onSubmit={submit}>
        <input name="title" placeholder="Incident title" required minLength={4} />
        <select name="service_id" required>{services.data.items.map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}</select>
        <select name="severity" defaultValue="SEV3">{['SEV1', 'SEV2', 'SEV3', 'SEV4'].map((item) => <option key={item}>{item}</option>)}</select>
        <select name="assignee_id" defaultValue=""><option value="">Unassigned</option>{assignees.data?.map((person) => <option key={person.id} value={person.id}>{person.name}</option>)}</select>
        <textarea name="description" placeholder="Observed impact and evidence" required minLength={5} />
        <button className="primary" disabled={create.isPending}>{create.isPending ? 'Creating…' : 'Create incident'}</button>
      </form>}
      {create.error && <ErrorNotice message={create.error.message} />}
    </section>}
    {draft && <DraftDialog draft={draft} close={() => setDraft(null)} />}
  </>;
}

function Pagination({ page, lastPage, total, setPage }: { page: number; lastPage: number; total: number; setPage: (page: number) => void }) {
  return <div className="pagination"><small>{total} incidents · page {page} of {lastPage}</small><div><button className="secondary" disabled={page <= 1} onClick={() => setPage(page - 1)}><ChevronLeft size={16} />Previous</button><button className="secondary" disabled={page >= lastPage} onClick={() => setPage(page + 1)}>Next<ChevronRight size={16} /></button></div></div>;
}

function IncidentDetailPage() {
  const { id = '' } = useParams();
  const { token, user } = useWorkspace();
  const cache = useQueryClient();
  const [draft, setDraft] = useState<Draft | null>(null);
  const [editing, setEditing] = useState(false);
  const detail = useQuery({ queryKey: ['incident', token, id], queryFn: () => api<Incident>(`/api/incidents/${id}`, token), enabled: Boolean(id) });
  const assignees = useQuery({ queryKey: ['assignees', token], queryFn: () => api<Array<{ id: string; name: string }>>('/api/users/assignees', token), enabled: user.role !== 'viewer' && editing });
  const ai = useAI();
  const event = useMutation({ mutationFn: (body: string) => api(`/api/incidents/${id}/events`, token, { method: 'POST', body: JSON.stringify({ body }) }), onSuccess: () => cache.invalidateQueries({ queryKey: ['incident', token, id] }) });
  const transition = useMutation({ mutationFn: (status: Incident['status']) => api<Incident>(`/api/incidents/${id}`, token, { method: 'PATCH', body: JSON.stringify({ status }) }), onSuccess: () => cache.invalidateQueries() });
  const edit = useMutation({
    mutationFn: (data: { title: string; description: string; severity: Incident['severity']; assignee_id: string | null }) => api<Incident>(`/api/incidents/${id}`, token, { method: 'PATCH', body: JSON.stringify(data) }),
    onSuccess: () => { setEditing(false); void cache.invalidateQueries(); },
  });
  function addEvent(formEvent: FormEvent<HTMLFormElement>) {
    formEvent.preventDefault();
    const form = new FormData(formEvent.currentTarget);
    event.mutate(String(form.get('body')));
    formEvent.currentTarget.reset();
  }
  function saveEdit(formEvent: FormEvent<HTMLFormElement>) {
    formEvent.preventDefault();
    const form = new FormData(formEvent.currentTarget);
    edit.mutate({
      title: String(form.get('title')),
      description: String(form.get('description')),
      severity: String(form.get('severity')) as Incident['severity'],
      assignee_id: String(form.get('assignee_id') || '') || null,
    });
  }
  return <>
    <PageHeader title="Incident detail" eyebrow="INCIDENTS" />
    <Link className="backlink" to="/incidents"><ChevronLeft size={16} />Back to incidents</Link>
    <QueryState loading={detail.isPending} error={detail.error}>{detail.data && <>
      <section className="panel"><div className="rowhead"><h2>{detail.data.title}</h2><span className={`pill ${detail.data.severity.toLowerCase()}`}>{detail.data.severity}</span></div>
        <p>{detail.data.description}</p><div className="detail-grid"><p><b>Service</b><span>{detail.data.service}</span></p><p><b>Status</b><span>{detail.data.status}</span></p><p><b>Assignee</b><span>{detail.data.assignee ?? 'Unassigned'}</span></p><p><b>MTTR</b><span>{detail.data.mttr_minutes == null ? 'Not resolved' : `${detail.data.mttr_minutes} minutes`}</span></p><p><b>Created</b><span>{new Date(detail.data.created_at).toLocaleString()}</span></p></div>
        {user.role !== 'viewer' && nextStatus[detail.data.status] && <button className="primary" disabled={transition.isPending} onClick={() => transition.mutate(nextStatus[detail.data.status]!)}>Move to {nextStatus[detail.data.status]}</button>}
        {user.role !== 'viewer' && <><button className="secondary ai-button" onClick={() => setEditing((open) => !open)}><Pencil size={16} />{editing ? 'Cancel edit' : 'Edit details'}</button><button className="secondary ai-button" disabled={ai.isPending} onClick={() => ai.mutate({ id, type: 'summary' }, { onSuccess: setDraft })}><Sparkles size={16} />Draft summary</button><button className="secondary ai-button" disabled={ai.isPending} onClick={() => ai.mutate({ id, type: 'postmortem' }, { onSuccess: setDraft })}><Sparkles size={16} />Draft postmortem</button></>}
        {editing && user.role !== 'viewer' && <form className="formgrid" style={{ marginTop: 18 }} onSubmit={saveEdit} key={detail.data.id}>
          <input name="title" aria-label="Incident title" defaultValue={detail.data.title} required minLength={4} maxLength={200} />
          <select name="severity" aria-label="Incident severity" defaultValue={detail.data.severity}>{['SEV1', 'SEV2', 'SEV3', 'SEV4'].map((item) => <option key={item}>{item}</option>)}</select>
          <select name="assignee_id" aria-label="Incident assignee" defaultValue={detail.data.assignee_id ?? ''}><option value="">Unassigned</option>{assignees.data?.map((person) => <option key={person.id} value={person.id}>{person.name}</option>)}</select>
          <textarea name="description" aria-label="Incident description" defaultValue={detail.data.description} required minLength={5} maxLength={10000} />
          <button className="primary" disabled={edit.isPending}>{edit.isPending ? 'Saving…' : 'Save changes'}</button>
        </form>}
      </section>
      {edit.error && <ErrorNotice message={edit.error.message} />}{transition.error && <ErrorNotice message={transition.error.message} />}{ai.error && <ErrorNotice message={ai.error.message} />}
      <section className="panel"><h3>Incident timeline</h3><ul className="timeline"><li><span className="timeline-dot" /><div><b>Incident created</b><small>{new Date(detail.data.created_at).toLocaleString()}</small></div></li>{detail.data.timeline.map((item) => <li key={item.id}><span className="timeline-dot" /><div><b>{item.kind === 'status_change' ? `Status: ${item.old_status} → ${item.new_status}` : item.kind === 'edit' ? 'Incident updated' : 'Comment'}</b><p>{item.body}</p><small>{new Date(item.created_at).toLocaleString()}</small></div></li>)}</ul>
        {user.role !== 'viewer' && <form className="event-form" onSubmit={addEvent}><textarea name="body" placeholder="Add a timeline update" required maxLength={2000} /><button className="primary" disabled={event.isPending}>Add update</button>{event.error && <ErrorNotice message={event.error.message} />}</form>}
      </section>
    </>}</QueryState>
    {draft && <DraftDialog draft={draft} close={() => setDraft(null)} />}
  </>;
}

function ServicesPage() {
  const { token, user } = useWorkspace();
  const cache = useQueryClient();
  const services = useQuery({ queryKey: ['services', token], queryFn: () => api<Page<Service>>('/api/services?size=100', token) });
  const create = useMutation({ mutationFn: (data: Partial<Service>) => api<Service>('/api/services', token, { method: 'POST', body: JSON.stringify(data) }), onSuccess: () => cache.invalidateQueries({ queryKey: ['services', token] }) });
  const update = useMutation({ mutationFn: (service: Service) => api<Service>(`/api/services/${service.id}`, token, { method: 'PATCH', body: JSON.stringify(service) }), onSuccess: () => cache.invalidateQueries({ queryKey: ['services', token] }) });
  const remove = useMutation({ mutationFn: (id: string) => api(`/api/services/${id}`, token, { method: 'DELETE' }), onSuccess: () => cache.invalidateQueries({ queryKey: ['services', token] }) });
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); const form = new FormData(event.currentTarget);
    create.mutate({ name: String(form.get('name')), owner: String(form.get('owner')), environment: String(form.get('environment')) as Service['environment'], repo_url: String(form.get('repo_url') || '') || null, health: String(form.get('health')) as Service['health'] });
    event.currentTarget.reset();
  }
  return <>
    <PageHeader title="Service inventory" eyebrow="SERVICES" onRefresh={() => void services.refetch()} refreshing={services.isFetching} />
    {create.error && <ErrorNotice message={create.error.message} />}{update.error && <ErrorNotice message={update.error.message} />}{remove.error && <ErrorNotice message={remove.error.message} />}
    <section className="panel"><h3>Registered services</h3><QueryState loading={services.isPending} error={services.error} empty={services.data?.items.length === 0}>{services.data && <div className="tablewrap"><table><thead><tr><th>Service</th><th>Owner</th><th>Environment</th><th>Health</th>{user.role === 'admin' && <th>Actions</th>}</tr></thead><tbody>{services.data.items.map((service) => <tr key={service.id}><td><b>{service.name}</b><small>{service.repo_url || 'Repository not provided'}</small></td><td>{service.owner}</td><td>{service.environment}</td><td>{user.role === 'admin' ? <select aria-label={`Health for ${service.name}`} value={service.health} onChange={(event) => update.mutate({ ...service, health: event.target.value as Service['health'], health_status: event.target.value as Service['health'] })}>{['healthy', 'degraded', 'down'].map((health) => <option key={health}>{health}</option>)}</select> : <span className={`pill ${service.health}`}>{service.health}</span>}</td>{user.role === 'admin' && <td><button className="tiny danger" disabled={remove.isPending} onClick={() => { if (window.confirm(`Delete ${service.name}?`)) remove.mutate(service.id); }}>Delete</button></td>}</tr>)}</tbody></table></div>}</QueryState></section>
    {user.role === 'admin' && <section className="panel"><h3><Plus size={17} />Register service</h3><form className="formgrid" onSubmit={submit}><input name="name" placeholder="Service name" minLength={2} required /><input name="owner" placeholder="Owning team" minLength={2} required /><select name="environment"><option value="dev">dev</option><option value="staging">staging</option><option value="prod">prod</option></select><input name="repo_url" placeholder="Repository URL (optional)" type="url" /><select name="health"><option>healthy</option><option>degraded</option><option>down</option></select><button className="primary" disabled={create.isPending}>{create.isPending ? 'Registering…' : 'Register service'}</button></form></section>}
  </>;
}

function DeploymentsPage() {
  const { token, user } = useWorkspace();
  const cache = useQueryClient();
  const [serviceId, setServiceId] = useState('');
  const services = useQuery({ queryKey: ['services', token], queryFn: () => api<Page<Service>>('/api/services?size=100', token) });
  const params = new URLSearchParams({ size: '100' }); if (serviceId) params.set('service_id', serviceId);
  const deployments = useQuery({ queryKey: ['deployments', token, serviceId], queryFn: () => api<Page<Deployment>>(`/api/deployments?${params}`, token) });
  const create = useMutation({ mutationFn: (data: { service_id: string; version: string; environment: string; status: string }) => api<Deployment>('/api/deployments', token, { method: 'POST', body: JSON.stringify(data) }), onSuccess: () => cache.invalidateQueries() });
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); const form = new FormData(event.currentTarget);
    create.mutate({ service_id: String(form.get('service_id')), version: String(form.get('version')), environment: String(form.get('environment')), status: String(form.get('status')) });
    event.currentTarget.reset();
  }
  return <>
    <PageHeader title="Deployment history" eyebrow="DEPLOYMENTS" onRefresh={() => void deployments.refetch()} refreshing={deployments.isFetching} />
    {services.error && <ErrorNotice message={services.error.message} />}
    {create.error && <ErrorNotice message={create.error.message} />}
    {user.role !== 'viewer' && <section className="panel"><h3><Plus size={17} />Record deployment</h3>{services.data?.items.length === 0 ? <p className="muted">Register a service before recording a deployment.</p> : <form className="formgrid" onSubmit={submit}><select name="service_id" required>{services.data?.items.map((service) => <option key={service.id} value={service.id}>{service.name}</option>)}</select><input name="version" placeholder="Version or commit SHA" required /><select name="environment"><option value="dev">dev</option><option value="staging">staging</option><option value="prod">prod</option></select><select name="status"><option value="succeeded">succeeded</option><option value="pending">pending</option><option value="failed">failed</option><option value="rolled_back">rolled back</option></select><button className="primary" disabled={create.isPending}>{create.isPending ? 'Saving…' : 'Record deployment'}</button></form>}</section>}
    <section className="panel"><div className="rowhead"><h3>Recent deployments</h3><select aria-label="Filter deployments by service" value={serviceId} onChange={(event) => setServiceId(event.target.value)}><option value="">All services</option>{services.data?.items.map((service) => <option key={service.id} value={service.id}>{service.name}</option>)}</select></div>
      <QueryState loading={deployments.isPending} error={deployments.error} empty={deployments.data?.items.length === 0}>{deployments.data && <div className="tablewrap"><table><thead><tr><th>Service</th><th>Version</th><th>Environment</th><th>Status</th><th>Deployed by</th><th>Time</th></tr></thead><tbody>{deployments.data.items.map((deployment) => <tr key={deployment.id}><td>{deployment.service}</td><td><code>{deployment.version}</code></td><td>{deployment.environment}</td><td><span className={`pill ${deployment.status}`}>{deployment.status.replace('_', ' ')}</span></td><td>{deployment.deployed_by}</td><td>{new Date(deployment.deployed_at).toLocaleString()}</td></tr>)}</tbody></table></div>}</QueryState>
    </section>
  </>;
}

function UsersPage() {
  const { token, user } = useWorkspace();
  const cache = useQueryClient();
  const isAdmin = user.role === 'admin';
  const users = useQuery({ queryKey: ['users', token], queryFn: () => api<Page<User>>('/api/users?size=100', token), enabled: isAdmin });
  const create = useMutation({
    mutationFn: (data: { email: string; name: string; password: string; role: Role }) => api<User>('/api/users', token, { method: 'POST', body: JSON.stringify(data) }),
    onSuccess: () => cache.invalidateQueries({ queryKey: ['users', token] }),
  });
  const update = useMutation({
    mutationFn: ({ id, patch }: { id: string; patch: Partial<Pick<User, 'role' | 'is_active'>> }) => api<User>(`/api/users/${id}`, token, { method: 'PATCH', body: JSON.stringify(patch) }),
    onSuccess: () => cache.invalidateQueries({ queryKey: ['users', token] }),
  });
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    create.mutate({ email: String(form.get('email')), name: String(form.get('name')), password: String(form.get('password')), role: String(form.get('role')) as Role });
    event.currentTarget.reset();
  }
  if (!isAdmin) return <><PageHeader title="User management" eyebrow="ADMIN" /><ErrorNotice message="Administrator access is required to manage users." /></>;
  return <>
    <PageHeader title="User management" eyebrow="ADMIN" onRefresh={() => void users.refetch()} refreshing={users.isFetching} />
    {create.error && <ErrorNotice message={create.error.message} />}{update.error && <ErrorNotice message={update.error.message} />}
    <section className="panel"><h3>Workspace accounts</h3><QueryState loading={users.isPending} error={users.error} empty={users.data?.items.length === 0}>{users.data && <div className="tablewrap"><table><thead><tr><th>Name</th><th>Email</th><th>Role</th><th>Status</th><th>Actions</th></tr></thead><tbody>{users.data.items.map((account) => {
      const isSelf = account.id === user.id;
      const active = account.is_active ?? true;
      return <tr key={account.id}><td><b>{account.name}</b>{isSelf && <small>Current session</small>}</td><td>{account.email}</td><td><select aria-label={`Role for ${account.email}`} disabled={isSelf || update.isPending} value={account.role} onChange={(event) => update.mutate({ id: account.id, patch: { role: event.target.value as Role } })}>{['admin', 'engineer', 'viewer'].map((role) => <option key={role}>{role}</option>)}</select></td><td><span className={`pill ${active ? 'healthy' : 'down'}`}>{active ? 'active' : 'inactive'}</span></td><td><button className="tiny" disabled={isSelf || update.isPending} onClick={() => update.mutate({ id: account.id, patch: { is_active: !active } })}>{active ? 'Deactivate' : 'Activate'}</button></td></tr>;
    })}</tbody></table></div>}</QueryState></section>
    <section className="panel"><h3><Plus size={17} />Create user</h3><form className="formgrid" onSubmit={submit}><input name="name" placeholder="Full name" minLength={2} required /><input name="email" type="email" placeholder="Email address" required /><input name="password" type="password" placeholder="Password (12+ chars)" minLength={12} maxLength={72} required /><select name="role" defaultValue="engineer">{['admin', 'engineer', 'viewer'].map((role) => <option key={role}>{role}</option>)}</select><button className="primary" disabled={create.isPending}>{create.isPending ? 'Creating…' : 'Create user'}</button></form></section>
  </>;
}

function AuditPage() {
  const { token, user } = useWorkspace();
  const isAdmin = user.role === 'admin';
  const [page, setPage] = useState(1);
  const logs = useQuery({
    queryKey: ['audit-logs', token, page],
    queryFn: () => api<Page<AuditEntry>>(`/api/audit-logs?page=${page}&size=25`, token),
    enabled: isAdmin,
  });
  const lastPage = Math.max(1, Math.ceil((logs.data?.total ?? 0) / (logs.data?.size ?? 25)));
  if (!isAdmin) return <><PageHeader title="Audit log" eyebrow="ADMIN" /><ErrorNotice message="Administrator access is required to view audit logs." /></>;
  return <>
    <PageHeader title="Audit log" eyebrow="ADMIN" onRefresh={() => void logs.refetch()} refreshing={logs.isFetching} />
    <section className="panel"><h3>Security &amp; mutation events</h3><QueryState loading={logs.isPending} error={logs.error} empty={logs.data?.items.length === 0}>{logs.data && <>
      <div className="tablewrap"><table><thead><tr><th scope="col">Time</th><th scope="col">Action</th><th scope="col">Actor</th><th scope="col">Resource</th><th scope="col">Request ID</th></tr></thead><tbody>{logs.data.items.map((entry) => <tr key={entry.id}>
        <td>{new Date(entry.created_at).toLocaleString()}</td>
        <td><code>{entry.action}</code></td>
        <td>{entry.actor_email ?? 'system'}</td>
        <td>{entry.resource_type}{entry.resource_id ? ` · ${entry.resource_id.slice(0, 8)}` : ''}</td>
        <td><code>{entry.request_id ? entry.request_id.slice(0, 8) : '—'}</code></td>
      </tr>)}</tbody></table></div>
      {logs.data.total > 0 && <Pagination page={page} lastPage={lastPage} total={logs.data.total} setPage={setPage} />}
    </>}</QueryState></section>
  </>;
}

createRoot(document.getElementById('root')!).render(<QueryClientProvider client={queryClient}><BrowserRouter><App /></BrowserRouter></QueryClientProvider>);
