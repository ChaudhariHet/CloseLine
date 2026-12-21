import React, { useEffect, useMemo, useRef, useState } from 'react';
import {
  DEFAULT_EMAIL_CONFIG,
  STAGES,
  STATUS_LABEL,
  TIER_RANK,
  checkDraftFlags,
  fmtDurationMins,
  fmtRate,
  fmtWait,
  isOver24h,
  topReason,
} from './utils.js';
import {
  BrandMark,
  DashboardSkeleton,
  DraftSafetyBox,
  EmptyStatePanel,
  NavIcon,
  ScoreBreakdown,
  ThemeIcon,
  TierBadge,
} from './components.jsx';
import CloseLineRays from './components/CloseLineRays.jsx';
import GlassPanel from './components/GlassPanel.jsx';

export default function App() {
  const [theme, setTheme] = useState(() => document.documentElement.dataset.theme || 'dark');
  const [user, setUser] = useState(null);
  const [authChecked, setAuthChecked] = useState(false);
  const [authMode, setAuthMode] = useState('login');
  const [authForm, setAuthForm] = useState({ email: '', password: '', invite_code: '' });
  const [authError, setAuthError] = useState('');
  const [showAccount, setShowAccount] = useState(false);
  const [revealedKey, setRevealedKey] = useState('');
  const [leads, setLeads] = useState([]);
  const [analytics, setAnalytics] = useState(null);
  const [outcomes, setOutcomes] = useState(null);
  const [closingLead, setClosingLead] = useState(null);
  const [emailConfig, setEmailConfig] = useState(DEFAULT_EMAIL_CONFIG);
  const [tab, setTab] = useState('queue');
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [statusMsg, setStatusMsg] = useState('');
  const [busy, setBusy] = useState(false);
  const busyRef = useRef(false);

  const [q, setQ] = useState('');
  const [tier, setTier] = useState('All');
  const [stageFilter, setStageFilter] = useState('All');
  const [sel, setSel] = useState(null);
  const closePanelBtnRef = useRef(null);
  const [leadEmails, setLeadEmails] = useState([]);
  const [dueEdits, setDueEdits] = useState({});
  const [confirmReset, setConfirmReset] = useState(false);

  const [form, setForm] = useState({
    full_name: '',
    email: '',
    company_name: '',
    company_size: 250,
    industry: 'SaaS',
    job_title: 'VP Sales',
    website_visits: 8,
    pricing_page_views: 2,
    last_active_days: 1,
  });
  const [liveRes, setLiveRes] = useState(null);

  function toggleTheme() {
    const next = theme === 'light' ? 'dark' : 'light';
    document.documentElement.dataset.theme = next;
    setTheme(next);
    try {
      localStorage.setItem('closeline-theme', next);
    } catch (e) {}
  }

  function handleUnauthorized() {
    setUser(null);
    setLeads([]);
    setAnalytics(null);
    setOutcomes(null);
    setClosingLead(null);
    setEmailConfig(DEFAULT_EMAIL_CONFIG);
    setSel(null);
    setLeadEmails([]);
    setShowAccount(false);
    setConfirmReset(false);
    setLiveRes(null);
    setRevealedKey('');
  }

  async function loadLeadEmails(leadId) {
    if (!leadId) {
      setLeadEmails([]);
      return;
    }
    try {
      const r = await fetch(`/api/leads/${leadId}/emails`);
      if (r.status === 401) {
        handleUnauthorized();
        return;
      }
      if (r.ok) {
        setLeadEmails(await r.json());
      } else {
        setLeadEmails([]);
      }
    } catch (e) {
      setLeadEmails([]);
    }
  }

  async function load() {
    setError('');
    try {
      const [rLeads, rAnalytics, rOutcomes, rMe] = await Promise.all([
        fetch('/api/leads'),
        fetch('/api/analytics'),
        fetch('/api/analytics/outcomes'),
        fetch('/api/auth/me'),
      ]);
      if (rLeads.status === 401 || rMe.status === 401) {
        handleUnauthorized();
        return;
      }
      if (!rLeads.ok) throw new Error(`Server returned ${rLeads.status}`);
      const data = await rLeads.json();
      setLeads(data);
      if (rAnalytics.ok) {
        setAnalytics(await rAnalytics.json());
      }
      if (rOutcomes.ok) {
        setOutcomes(await rOutcomes.json());
      }
      if (rMe.ok) {
        const meData = await rMe.json();
        if (meData && meData.user) setUser(meData.user);
        if (meData && meData.email) setEmailConfig(meData.email);
      }
      if (sel && sel.id) {
        await loadLeadEmails(sel.id);
      }
    } catch (e) {
      setError('Cannot load leads from the server. Check that the backend is running.');
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    if (sel && sel.id && user) {
      loadLeadEmails(sel.id);
    } else {
      setLeadEmails([]);
    }
  }, [sel ? sel.id : null, user ? user.id : null]);

  useEffect(() => {
    if (sel && sel.id) {
      closePanelBtnRef.current?.focus();
    }
  }, [sel ? sel.id : null]);

  useEffect(() => {
    (async () => {
      try {
        const r = await fetch('/api/auth/me');
        if (r.ok) {
          const d = await r.json();
          setUser(d.user);
          if (d.email) setEmailConfig(d.email);
          await load();
        } else {
          setLoading(false);
        }
      } catch (e) {
        setAuthError('Cannot reach the server. Check that the backend is running.');
        setLoading(false);
      } finally {
        setAuthChecked(true);
      }
    })();
  }, []);

  const modalOpen = Boolean(sel) || confirmReset || showAccount || Boolean(closingLead);

  useEffect(() => {
    if (!modalOpen) return;
    const prevBody = document.body.style.overflow;
    const prevHtml = document.documentElement.style.overflow;
    document.body.style.overflow = 'hidden';
    document.documentElement.style.overflow = 'hidden';
    function onKey(e) {
      if (e.key === 'Escape') {
        if (closingLead) setClosingLead(null);
        else if (confirmReset) setConfirmReset(false);
        else if (showAccount) setShowAccount(false);
        else setSel(null);
      }
    }
    window.addEventListener('keydown', onKey);
    return () => {
      document.body.style.overflow = prevBody;
      document.documentElement.style.overflow = prevHtml;
      window.removeEventListener('keydown', onKey);
    };
  }, [modalOpen, confirmReset, showAccount, closingLead]);

  async function submitAuth(e) {
    e.preventDefault();
    if (busyRef.current) return;
    busyRef.current = true;
    setBusy(true);
    setAuthError('');
    try {
      const endpoint = authMode === 'signup' ? '/api/auth/signup' : '/api/auth/login';
      const body =
        authMode === 'signup'
          ? { email: authForm.email, password: authForm.password, invite_code: authForm.invite_code }
          : { email: authForm.email, password: authForm.password };
      const r = await fetch(endpoint, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
      });
      const d = await r.json().catch(() => ({}));
      if (!r.ok) {
        throw new Error(d.detail || 'Authentication failed.');
      }
      setUser(d.user);
      if (d.email) setEmailConfig(d.email);
      if (d.api_key) {
        setRevealedKey(d.api_key);
      } else {
        setRevealedKey('');
      }
      setAuthForm({ email: '', password: '', invite_code: '' });
      setLoading(true);
      await load();
    } catch (err) {
      setAuthError(err.message || 'Authentication failed.');
    } finally {
      busyRef.current = false;
      setBusy(false);
    }
  }

  async function handleLogout() {
    if (busyRef.current) return;
    busyRef.current = true;
    setBusy(true);
    try {
      await fetch('/api/auth/logout', { method: 'POST' });
    } finally {
      handleUnauthorized();
      setStatusMsg('');
      setError('');
      busyRef.current = false;
      setBusy(false);
    }
  }

  async function rotateApiKey() {
    const d = await post('/api/auth/api-key/rotate');
    if (d && d.api_key) {
      setRevealedKey(d.api_key);
      setStatusMsg('Rotated webhook API key. Copy the new key now — it is shown only once.');
    }
  }

  async function request(method, url, opts = {}) {
    if (busyRef.current) return null;
    busyRef.current = true;
    setBusy(true);
    setError('');
    setStatusMsg('');
    try {
      const r = await fetch(url, { method, ...opts });
      if (r.status === 401) {
        handleUnauthorized();
        return null;
      }
      if (!r.ok) {
        let detail = 'Action failed. Check your input and server log.';
        try {
          const errJson = await r.json();
          if (errJson && errJson.detail) detail = String(errJson.detail);
        } catch (err) {}
        throw new Error(detail);
      }
      const d = await r.json();
      await load();
      return d;
    } catch (e) {
      setError(e.message || 'Action failed. Check your input and server log.');
      return null;
    } finally {
      busyRef.current = false;
      setBusy(false);
    }
  }

  const post = (url, opts = {}) => request('POST', url, opts);

  async function changeStage(leadId, nextStage) {
    if (nextStage === 'Closed') {
      const target = leads.find((l) => l.id === leadId) || (sel && sel.id === leadId ? sel : null);
      if (target) {
        setClosingLead({
          lead: target,
          outcome: target.outcome === 'lost' ? 'lost' : 'won',
          reason: target.outcome_reason || '',
          error: '',
        });
      }
      return;
    }
    const d = await request('PATCH', `/api/leads/${leadId}/stage`, {
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ stage: nextStage }),
    });
    if (d) {
      if (sel && sel.id === leadId) setSel(d);
      const stopped = nextStage === 'Qualified' ? ' Follow-up reminders stopped.' : '';
      setStatusMsg(`Updated ${d.full_name} stage to ${d.stage}.${stopped}`);
    }
  }

  async function submitCloseOutcome(e) {
    e.preventDefault();
    if (!closingLead || !closingLead.lead) return;
    const reason = closingLead.reason.trim();
    if (!reason) {
      setClosingLead({ ...closingLead, error: 'Please enter a reason for closing this lead.' });
      return;
    }
    const leadId = closingLead.lead.id;
    const d = await request('PATCH', `/api/leads/${leadId}/stage`, {
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        stage: 'Closed',
        outcome: closingLead.outcome,
        outcome_reason: reason,
      }),
    });
    if (d) {
      setClosingLead(null);
      if (sel && sel.id === leadId) setSel(d);
      setStatusMsg(`Closed ${d.full_name} as ${d.outcome} (${d.outcome_reason}). Follow-up reminders stopped.`);
    }
  }

  function sendBlockedReason(lead) {
    if (!lead) return '';
    const consent = lead.consent_status || 'unknown';
    if (consent === 'opted_out') {
      return 'Sending blocked: lead has opted out (consent_status is opted_out).';
    }
    if (lead.suppressed) {
      return `Sending blocked: address is on your suppression list (${lead.suppression_reason || 'suppressed'}).`;
    }
    if (emailConfig.mode === 'live' && consent !== 'opted_in') {
      return `Sending blocked in Live mode: lead consent must be Opted in (currently ${consent === 'unknown' ? 'Unknown' : consent}).`;
    }
    return '';
  }

  function sendActionLabel(isSecond, isAlreadySent) {
    const modeTag = emailConfig.mode || 'simulated';
    if (isSecond) return `Approve and send 2nd email (${modeTag})`;
    return isAlreadySent ? `Sent (${modeTag})` : `Approve and send (${modeTag})`;
  }

  async function changeConsent(leadId, nextConsent) {
    const d = await request('PATCH', `/api/leads/${leadId}/consent`, {
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ consent_status: nextConsent }),
    });
    if (d) {
      if (sel && sel.id === leadId) setSel(d);
      const extra = nextConsent === 'opted_out' ? ' Sending is now blocked and reminders stopped.' : '';
      setStatusMsg(`Updated ${d.full_name} consent to ${d.consent_status}.${extra}`);
    }
  }

  async function makeDueNow(leadId) {
    const d = await post(`/api/leads/${leadId}/make-due-now`);
    if (d) {
      if (sel && sel.id === leadId) setSel(d);
      setStatusMsg(`${d.full_name} is now in Follow-ups due.`);
    }
  }

  async function resetDemoData() {
    const d = await post('/api/demo/reset');
    setConfirmReset(false);
    if (d) {
      setSel(null);
      setLiveRes(null);
      setDueEdits({});
      setQ('');
      setTier('All');
      setStageFilter('All');
      setStatusMsg(`Demo data reset to ${d.count} synthetic leads.`);
    }
  }

  async function uploadCsv(e) {
    const file = e.target.files[0];
    e.target.value = '';
    if (!file) return;
    const fd = new FormData();
    fd.append('file', file);
    const d = await post('/api/leads/upload-csv', { body: fd });
    if (d) {
      const upd = d.updated ? `, updated ${d.updated} duplicate(s)` : '';
      setStatusMsg(`Imported ${d.added} new lead(s)${upd} (skipped ${d.skipped_rows.length} row(s)).`);
    }
  }

  async function submitLive(e) {
    e.preventDefault();
    if (busyRef.current) return;
    const payload = {
      ...form,
      company_size: Number(form.company_size),
      website_visits: Number(form.website_visits),
      pricing_page_views: Number(form.pricing_page_views),
      last_active_days: Number(form.last_active_days),
    };
    const d = await post('/api/leads/try-live?draft_now=true', {
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    if (d) {
      setLiveRes(d);
      const prefix = d.duplicate ? `Updated existing lead for ${d.email}` : `Scored ${d.full_name}`;
      const notice = d.draft_notice ? ` ${d.draft_notice}` : '';
      setStatusMsg(`${prefix} (${d.score}/100 · ${d.tier}).${notice}`);
    }
  }

  const unsentLeads = useMemo(
    () =>
      [...leads]
        .filter((l) => l.status !== 'sent')
        .sort(
          (a, b) =>
            (TIER_RANK[a.tier] ?? 9) - (TIER_RANK[b.tier] ?? 9) ||
            Date.parse(a.created_at || 0) - Date.parse(b.created_at || 0) ||
            b.score - a.score
        ),
    [leads]
  );

  const filteredQueue = useMemo(
    () =>
      unsentLeads.filter(
        (l) =>
          (tier === 'All' || l.tier === tier) &&
          (stageFilter === 'All' || (l.stage || 'New') === stageFilter) &&
          `${l.full_name} ${l.company_name} ${l.job_title}`.toLowerCase().includes(q.toLowerCase())
      ),
    [unsentLeads, tier, stageFilter, q]
  );

  const filteredAll = useMemo(
    () =>
      leads.filter(
        (l) =>
          (tier === 'All' || l.tier === tier) &&
          (stageFilter === 'All' || (l.stage || 'New') === stageFilter) &&
          `${l.full_name} ${l.company_name} ${l.job_title}`.toLowerCase().includes(q.toLowerCase())
      ),
    [leads, tier, stageFilter, q]
  );

  const dueLeads = useMemo(
    () =>
      leads
        .filter((l) => l.followup_due)
        .sort((a, b) => Date.parse(a.followup_due_at || 0) - Date.parse(b.followup_due_at || 0)),
    [leads]
  );

  const scheduledReminders = useMemo(
    () =>
      leads
        .filter(
          (l) =>
            l.status === 'sent' &&
            !l.second_sent_at &&
            !l.followup_due &&
            l.followup_due_at &&
            (l.stage || 'New') !== 'Qualified' &&
            (l.stage || 'New') !== 'Closed'
        )
        .sort((a, b) => Date.parse(a.followup_due_at || 0) - Date.parse(b.followup_due_at || 0)),
    [leads]
  );

  const over24hCount = useMemo(() => unsentLeads.filter(isOver24h).length, [unsentLeads]);
  const countTier = (t) => leads.filter((l) => l.tier === t).length;
  const avgScore = leads.length ? Math.round(leads.reduce((a, l) => a + l.score, 0) / leads.length) : 0;
  const sentCount = leads.filter((l) => l.status === 'sent').length;

  const navItems = [
    { id: 'queue', label: 'Queue', shortLabel: 'Queue', badge: unsentLeads.length },
    { id: 'due', label: 'Follow-ups due', shortLabel: 'Due', badge: dueLeads.length },
    { id: 'all', label: 'All leads', shortLabel: 'All', badge: leads.length },
    { id: 'analytics', label: 'Analytics', shortLabel: 'Stats' },
    { id: 'outcomes', label: 'Outcomes', shortLabel: 'Outcomes', badge: outcomes && outcomes.closed_count ? outcomes.closed_count : undefined },
    { id: 'live', label: 'Try it live', shortLabel: 'Live' },
  ];

  function renderWaitCell(lead) {
    if (lead.status === 'sent') {
      return (
        <span className="text-xs whitespace-nowrap" style={{ color: 'var(--muted)' }}>
          Sent (simulated)
        </span>
      );
    }
    if (isOver24h(lead)) {
      return (
        <span className="overdue-pill inline-flex items-center rounded-full px-2.5 py-0.5 text-xs font-semibold tabular-nums whitespace-nowrap">
          {fmtWait(lead.created_at)}
        </span>
      );
    }
    return (
      <span className="text-xs tabular-nums whitespace-nowrap" style={{ color: 'var(--muted)' }}>
        {fmtWait(lead.created_at)}
      </span>
    );
  }

  function renderToolbar(placeholder) {
    const hasFilters = Boolean(q || tier !== 'All' || stageFilter !== 'All');
    return (
      <div className="flex flex-wrap items-center gap-2.5">
        <input
          aria-label={placeholder}
          className="input-field rounded-xl px-3.5 py-2 text-sm flex-1 min-w-[200px]"
          placeholder={placeholder}
          value={q}
          onChange={(e) => setQ(e.target.value)}
        />
        <select
          aria-label="Filter by tier"
          className="input-field rounded-xl px-3.5 py-2 text-sm"
          value={tier}
          onChange={(e) => setTier(e.target.value)}
        >
          {['All', 'Hot', 'Warm', 'Cold'].map((t) => (
            <option key={t} value={t}>
              {t === 'All' ? 'All tiers' : t}
            </option>
          ))}
        </select>
        <select
          aria-label="Filter by stage"
          className="input-field rounded-xl px-3.5 py-2 text-sm"
          value={stageFilter}
          onChange={(e) => setStageFilter(e.target.value)}
        >
          {['All', ...STAGES].map((st) => (
            <option key={st} value={st}>
              {st === 'All' ? 'All stages' : st}
            </option>
          ))}
        </select>
        {hasFilters && (
          <button
            className="btn-secondary rounded-xl px-3.5 py-2 text-sm font-medium"
            onClick={() => {
              setQ('');
              setTier('All');
              setStageFilter('All');
            }}
          >
            Clear
          </button>
        )}
      </div>
    );
  }

  function renderQueue() {
    return (
      <div className="space-y-6">
        <div className="flex flex-wrap items-end justify-between gap-4">
          <div className="space-y-1">
            <h1 className="text-3xl sm:text-4xl font-bold tracking-tight" style={{ color: 'var(--text)' }}>
              Contact now
            </h1>
            <p className="text-sm" style={{ color: 'var(--muted)' }}>
              Unsent leads ordered by Hot tier first, then longest waiting.
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2 text-xs">
            <span className="surface-card rounded-full px-3 py-1 font-medium tabular-nums" style={{ color: 'var(--text)' }}>
              {unsentLeads.length} unsent
            </span>
            {over24hCount > 0 && (
              <span className="overdue-pill rounded-full px-3 py-1 font-semibold tabular-nums">
                {over24hCount} waiting over 24h
              </span>
            )}
          </div>
        </div>

        {renderToolbar('Search name, company, or role')}

        {filteredQueue.length === 0 ? (
          <EmptyStatePanel
            title={
              unsentLeads.length === 0
                ? 'All caught up — no unsent leads in the queue.'
                : 'No queued leads match your search or tier filter.'
            }
            description={
              unsentLeads.length === 0
                ? 'Add a sample lead or test a new inquiry in Try it live.'
                : 'Clear your filters to view the full queue.'
            }
          >
            {unsentLeads.length > 0 ? (
              <button
                className="btn-secondary rounded-xl px-4 py-2 text-sm font-medium"
                onClick={() => {
                  setQ('');
                  setTier('All');
                  setStageFilter('All');
                }}
              >
                Clear filters
              </button>
            ) : (
              <>
                <button className="btn-primary rounded-xl px-4 py-2 text-sm font-semibold" onClick={() => setTab('live')}>
                  Try it live
                </button>
                <button
                  className="btn-secondary rounded-xl px-4 py-2 text-sm font-medium"
                  disabled={busy}
                  onClick={() => post('/api/leads/sample')}
                >
                  Add sample lead
                </button>
              </>
            )}
          </EmptyStatePanel>
        ) : (
          <>
            <div className="hidden lg:block surface-card rounded-2xl overflow-hidden">
              <table className="w-full text-sm text-left">
                <thead
                  className="border-b text-[11px] font-semibold uppercase tracking-wider"
                  style={{ borderColor: 'var(--border)', color: 'var(--muted)' }}
                >
                  <tr>
                    <th className="py-3 px-4">Name</th>
                    <th className="py-3 px-4">Company</th>
                    <th className="py-3 px-4">Score</th>
                    <th className="py-3 px-4">Waiting</th>
                    <th className="py-3 px-4">Top reason</th>
                    <th className="py-3 px-4">Next action</th>
                    <th className="py-3 px-4 text-right">Draft</th>
                  </tr>
                </thead>
                <tbody>
                  {filteredQueue.map((l) => (
                    <tr
                      key={l.id}
                      className={`table-row border-b last:border-b-0 ${isOver24h(l) ? 'overdue-row' : ''}`}
                      style={{ borderColor: 'var(--border)' }}
                    >
                      <td className="py-2.5 px-4">
                        <div className="font-semibold" style={{ color: 'var(--text)' }}>
                          {l.full_name}
                        </div>
                        <div className="text-xs" style={{ color: 'var(--muted)' }}>
                          {l.job_title}
                        </div>
                      </td>
                      <td className="py-2.5 px-4" style={{ color: 'var(--text)' }}>
                        {l.company_name}
                      </td>
                      <td className="py-2.5 px-4">
                        <TierBadge tier={l.tier} score={l.score} />
                      </td>
                      <td className="py-2.5 px-4">{renderWaitCell(l)}</td>
                      <td className="py-2.5 px-4 text-xs" style={{ color: 'var(--muted)' }}>
                        {topReason(l.score_reasons)}
                      </td>
                      <td className="py-2.5 px-4 text-xs font-medium whitespace-nowrap" style={{ color: 'var(--text)' }}>
                        {l.next_action}
                      </td>
                      <td className="py-2.5 px-4 text-right">
                        <button
                          className="btn-primary rounded-lg px-3 py-1.5 text-xs font-semibold whitespace-nowrap"
                          onClick={() => setSel(l)}
                        >
                          Review draft
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            <div className="lg:hidden space-y-3">
              {filteredQueue.map((l) => (
                <div
                  key={l.id}
                  className={`surface-card rounded-2xl p-4 space-y-3 ${isOver24h(l) ? 'overdue-row' : ''}`}
                >
                  <div className="flex items-start justify-between gap-2">
                    <div>
                      <div className="font-semibold text-sm" style={{ color: 'var(--text)' }}>
                        {l.full_name}
                      </div>
                      <div className="text-xs" style={{ color: 'var(--muted)' }}>
                        {l.job_title} · {l.company_name}
                      </div>
                    </div>
                    <TierBadge tier={l.tier} score={l.score} />
                  </div>
                  <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                    <span style={{ color: 'var(--muted)' }}>{topReason(l.score_reasons)}</span>
                    {renderWaitCell(l)}
                  </div>
                  <div className="flex items-center justify-between gap-2 pt-2 border-t" style={{ borderColor: 'var(--border)' }}>
                    <span className="text-xs font-medium" style={{ color: 'var(--text)' }}>
                      {l.next_action}
                    </span>
                    <button
                      className="btn-primary rounded-lg px-3 py-1.5 text-xs font-semibold"
                      onClick={() => setSel(l)}
                    >
                      Review draft
                    </button>
                  </div>
                </div>
              ))}
            </div>
          </>
        )}
      </div>
    );
  }

  function renderAllLeads() {
    return (
      <div className="space-y-6">
        <div className="flex flex-wrap items-end justify-between gap-4">
          <div className="space-y-1">
            <h1 className="text-3xl sm:text-4xl font-bold tracking-tight" style={{ color: 'var(--text)' }}>
              All leads
            </h1>
            <p className="text-sm" style={{ color: 'var(--muted)' }}>
              All {leads.length} leads sorted by score, including sent (simulated).
            </p>
          </div>
          <div className="flex flex-wrap gap-2">
            <button
              className="btn-secondary rounded-xl px-3.5 py-2 text-sm font-medium"
              disabled={busy}
              onClick={() => post('/api/leads/sample')}
            >
              Add sample lead
            </button>
            <a
              href="/api/leads/export"
              download="closeline-leads.csv"
              className="btn-secondary rounded-xl px-3.5 py-2 text-sm font-medium inline-flex items-center"
            >
              Export CSV
            </a>
            <label className="btn-primary rounded-xl px-3.5 py-2 text-sm font-semibold cursor-pointer inline-flex items-center">
              Upload CSV
              <input type="file" accept=".csv" className="sr-only" onChange={uploadCsv} />
            </label>
          </div>
        </div>

        {renderToolbar('Search name, company, or role')}

        {filteredAll.length === 0 ? (
          <EmptyStatePanel title="No leads match your view.">
            {q || tier !== 'All' || stageFilter !== 'All' ? (
              <button
                className="btn-secondary rounded-xl px-4 py-2 text-sm font-medium"
                onClick={() => {
                  setQ('');
                  setTier('All');
                  setStageFilter('All');
                }}
              >
                Clear filters
              </button>
            ) : (
              <button
                className="btn-primary rounded-xl px-4 py-2 text-sm font-semibold"
                disabled={busy}
                onClick={() => post('/api/leads/sample')}
              >
                Add sample lead
              </button>
            )}
          </EmptyStatePanel>
        ) : (
          <>
            <div className="hidden lg:block surface-card rounded-2xl overflow-hidden">
              <table className="w-full text-sm text-left">
                <thead
                  className="border-b text-[11px] font-semibold uppercase tracking-wider"
                  style={{ borderColor: 'var(--border)', color: 'var(--muted)' }}
                >
                  <tr>
                    <th className="py-3 px-4">Name</th>
                    <th className="py-3 px-4">Company</th>
                    <th className="py-3 px-4">Score</th>
                    <th className="py-3 px-4">Stage</th>
                    <th className="py-3 px-4">Waiting</th>
                    <th className="py-3 px-4">Status</th>
                    <th className="py-3 px-4">Next action</th>
                    <th className="py-3 px-4 text-right">Panel</th>
                  </tr>
                </thead>
                <tbody>
                  {filteredAll.map((l) => (
                    <tr
                      key={l.id}
                      className={`table-row border-b last:border-b-0 ${isOver24h(l) ? 'overdue-row' : ''}`}
                      style={{ borderColor: 'var(--border)' }}
                    >
                      <td className="py-2.5 px-4">
                        <div className="font-semibold" style={{ color: 'var(--text)' }}>
                          {l.full_name}
                        </div>
                        <div className="text-xs" style={{ color: 'var(--muted)' }}>
                          {l.job_title}
                        </div>
                      </td>
                      <td className="py-2.5 px-4" style={{ color: 'var(--text)' }}>
                        {l.company_name}
                      </td>
                      <td className="py-2.5 px-4">
                        <TierBadge tier={l.tier} score={l.score} />
                      </td>
                      <td className="py-2.5 px-4 text-xs font-medium whitespace-nowrap" style={{ color: 'var(--text)' }}>
                        {l.stage === 'Closed' && l.outcome
                          ? `Closed · ${l.outcome === 'won' ? 'Won' : 'Lost'}`
                          : l.stage || 'New'}
                      </td>
                      <td className="py-2.5 px-4">{renderWaitCell(l)}</td>
                      <td className="py-2.5 px-4 text-xs whitespace-nowrap" style={{ color: 'var(--muted)' }}>
                        {STATUS_LABEL[l.status] || l.status}
                      </td>
                      <td className="py-2.5 px-4 text-xs font-medium whitespace-nowrap" style={{ color: 'var(--text)' }}>
                        {l.next_action}
                      </td>
                      <td className="py-2.5 px-4 text-right">
                        <button
                          className="btn-secondary rounded-lg px-3 py-1.5 text-xs font-medium whitespace-nowrap"
                          onClick={() => setSel(l)}
                        >
                          Review draft
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            <div className="lg:hidden space-y-3">
              {filteredAll.map((l) => (
                <div
                  key={l.id}
                  className={`surface-card rounded-2xl p-4 space-y-3 ${isOver24h(l) ? 'overdue-row' : ''}`}
                >
                  <div className="flex items-start justify-between gap-2">
                    <div>
                      <div className="font-semibold text-sm" style={{ color: 'var(--text)' }}>
                        {l.full_name}
                      </div>
                      <div className="text-xs" style={{ color: 'var(--muted)' }}>
                        {l.job_title} · {l.company_name}
                      </div>
                    </div>
                    <TierBadge tier={l.tier} score={l.score} />
                  </div>
                  <div className="flex items-center justify-between text-xs">
                    <span style={{ color: 'var(--muted)' }}>
                      {l.stage || 'New'} · {STATUS_LABEL[l.status] || l.status}
                    </span>
                    {renderWaitCell(l)}
                  </div>
                  <div className="flex items-center justify-between pt-2 border-t" style={{ borderColor: 'var(--border)' }}>
                    <span className="text-xs font-medium" style={{ color: 'var(--text)' }}>
                      {l.next_action}
                    </span>
                    <button
                      className="btn-secondary rounded-lg px-3 py-1.5 text-xs font-medium"
                      onClick={() => setSel(l)}
                    >
                      Review draft
                    </button>
                  </div>
                </div>
              ))}
            </div>
          </>
        )}
      </div>
    );
  }

  function renderFollowUpsDue() {
    const getDraft = (l) =>
      dueEdits[l.id] || {
        subject: l.second_email_subject || '',
        body: l.second_email_body || '',
      };
    const setDraftField = (l, k, v) => {
      const cur = getDraft(l);
      setDueEdits((prev) => ({ ...prev, [l.id]: { ...cur, [k]: v } }));
    };

    return (
      <div className="space-y-6">
        <div className="space-y-1">
          <h1 className="text-3xl sm:text-4xl font-bold tracking-tight" style={{ color: 'var(--text)' }}>
            Follow-ups due
          </h1>
          <p className="text-sm" style={{ color: 'var(--muted)' }}>
            Second follow-ups scheduled 3 days after the first simulated send. Reminders stop automatically for Qualified or Closed leads.
          </p>
        </div>

        {dueLeads.length === 0 ? (
          <EmptyStatePanel
            title="No follow-ups due right now."
            description={
              scheduledReminders.length > 0
                ? 'You have scheduled 3-day reminders below — use "Demo: make due now" to preview a due follow-up immediately.'
                : 'Approve and send a first follow-up (simulated) from the Queue to schedule a 3-day reminder.'
            }
          >
            {scheduledReminders.length === 0 && (
              <button className="btn-primary rounded-xl px-4 py-2 text-sm font-semibold" onClick={() => setTab('queue')}>
                Go to Queue
              </button>
            )}
          </EmptyStatePanel>
        ) : (
          <div className="space-y-4">
            {dueLeads.map((l) => {
              const draft = getDraft(l);
              return (
                <div key={l.id} className="surface-card rounded-2xl p-5 space-y-4">
                  <div className="flex flex-wrap items-start justify-between gap-3">
                    <div>
                      <div className="flex flex-wrap items-center gap-2">
                        <h2 className="text-lg font-bold" style={{ color: 'var(--text)' }}>
                          {l.full_name}
                        </h2>
                        <TierBadge tier={l.tier} score={l.score} />
                      </div>
                      <p className="text-xs mt-0.5" style={{ color: 'var(--muted)' }}>
                        {l.job_title} at {l.company_name} · {l.email}
                      </p>
                      {l.generated_email_subject && (
                        <p className="text-xs mt-1.5" style={{ color: 'var(--muted)' }}>
                          First email sent (simulated): <span style={{ color: 'var(--text)' }}>{l.generated_email_subject}</span>
                        </p>
                      )}
                    </div>
                    <div className="flex flex-wrap items-center gap-2">
                      <select
                        aria-label={`Stage for ${l.full_name}`}
                        className="input-field rounded-lg px-2.5 py-1 text-xs font-medium"
                        value={l.stage || 'New'}
                        disabled={busy}
                        onChange={(e) => changeStage(l.id, e.target.value)}
                      >
                        {STAGES.map((st) => (
                          <option key={st} value={st}>
                            {st}
                          </option>
                        ))}
                      </select>
                      <button className="btn-secondary rounded-lg px-2.5 py-1 text-xs font-medium" onClick={() => setSel(l)}>
                        Open lead
                      </button>
                    </div>
                  </div>

                  <div className="space-y-3 pt-2 border-t" style={{ borderColor: 'var(--border)' }}>
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-xs font-semibold uppercase tracking-wider" style={{ color: 'var(--muted)' }}>
                        Second follow-up draft
                      </span>
                      {l.second_draft_source && (
                        <span
                          className="rounded-full px-2.5 py-0.5 text-[11px] font-medium"
                          style={{ backgroundColor: 'var(--chip-bg)', color: 'var(--text)', border: '1px solid var(--border)' }}
                        >
                          Source: {l.second_draft_source === 'ai' ? 'ai' : 'template'}
                        </span>
                      )}
                    </div>
                    <DraftSafetyBox flags={checkDraftFlags(draft.subject, draft.body, l.second_draft_flags)} />
                    <label className="block text-xs font-semibold uppercase tracking-wider" style={{ color: 'var(--muted)' }}>
                      Subject
                      <input
                        className="input-field mt-1 rounded-xl p-2.5 w-full text-sm font-normal"
                        value={draft.subject}
                        placeholder="Generate a second follow-up draft..."
                        onChange={(e) => setDraftField(l, 'subject', e.target.value)}
                      />
                    </label>
                    <label className="block text-xs font-semibold uppercase tracking-wider" style={{ color: 'var(--muted)' }}>
                      Second email body
                      <textarea
                        rows={6}
                        className="input-field mt-1 rounded-xl p-2.5 w-full text-sm font-normal"
                        value={draft.body}
                        placeholder="Generate a second follow-up draft..."
                        onChange={(e) => setDraftField(l, 'body', e.target.value)}
                      />
                    </label>
                    <p className="text-xs" style={{ color: 'var(--muted)' }}>
                      Replies go to <strong style={{ color: 'var(--text)' }}>{user.email}</strong>
                    </p>
                    <div className="flex flex-wrap items-center gap-2.5">
                      <button
                        className="btn-secondary rounded-xl px-4 py-2 text-sm font-medium"
                        disabled={busy}
                        onClick={async () => {
                          const d = await post(`/api/leads/${l.id}/generate-second-followup`);
                          if (d) {
                            setDueEdits((prev) => ({
                              ...prev,
                              [l.id]: { subject: d.second_email_subject || '', body: d.second_email_body || '' },
                            }));
                            if (d.draft_notice) setStatusMsg(d.draft_notice);
                          }
                        }}
                      >
                        {draft.body ? 'Regenerate 2nd draft' : 'Generate 2nd draft'}
                      </button>
                      <button
                        className="btn-primary rounded-xl px-4 py-2 text-sm font-semibold"
                        disabled={busy || !draft.body.trim() || Boolean(sendBlockedReason(l))}
                        onClick={async () => {
                          const d = await post(`/api/leads/${l.id}/send-second-followup`, {
                            headers: { 'Content-Type': 'application/json' },
                            body: JSON.stringify({ subject: draft.subject, body: draft.body }),
                          });
                          if (d) {
                            setDueEdits((prev) => {
                              const n = { ...prev };
                              delete n[l.id];
                              return n;
                            });
                            setStatusMsg(
                              `Approved and sent 2nd follow-up for ${d.full_name} (${d.send_mode || emailConfig.mode}).`
                            );
                          }
                        }}
                      >
                        {sendActionLabel(true, false)}
                      </button>
                    </div>
                    {sendBlockedReason(l) && (
                      <p className="text-xs font-medium" style={{ color: 'var(--overdue-text)' }}>
                        {sendBlockedReason(l)}
                      </p>
                    )}
                  </div>
                </div>
              );
            })}
          </div>
        )}

        {scheduledReminders.length > 0 && (
          <div className="space-y-3 pt-2">
            <h2 className="text-sm font-semibold uppercase tracking-wider" style={{ color: 'var(--muted)' }}>
              Scheduled reminders (upcoming)
            </h2>
            <div className="surface-card rounded-2xl divide-y" style={{ borderColor: 'var(--border)' }}>
              {scheduledReminders.map((l) => (
                <div
                  key={l.id}
                  className="p-4 flex flex-wrap items-center justify-between gap-3"
                  style={{ borderColor: 'var(--border)' }}
                >
                  <div>
                    <div className="font-semibold text-sm" style={{ color: 'var(--text)' }}>
                      {l.full_name} · {l.company_name}
                    </div>
                    <div className="text-xs" style={{ color: 'var(--muted)' }}>
                      Stage: {l.stage || 'New'} · Due {new Date(l.followup_due_at).toLocaleDateString()}
                    </div>
                  </div>
                  <button
                    className="btn-secondary rounded-lg px-3 py-1.5 text-xs font-medium"
                    disabled={busy}
                    onClick={() => makeDueNow(l.id)}
                  >
                    Demo: make due now
                  </button>
                </div>
              ))}
            </div>
          </div>
        )}
      </div>
    );
  }

  function renderBarCard(title, entries, total, barColor) {
    return (
      <div className="surface-card rounded-2xl p-5 space-y-4">
        <h2 className="text-sm font-semibold" style={{ color: 'var(--text)' }}>
          {title}
        </h2>
        {entries.length === 0 ? (
          <p className="text-xs" style={{ color: 'var(--muted)' }}>
            No data recorded yet.
          </p>
        ) : (
          entries.map(([label, n]) => {
            const pct = total ? Math.round((n / total) * 100) : 0;
            return (
              <div key={label} className="space-y-1.5">
                <div className="flex justify-between text-xs">
                  <span className="font-medium" style={{ color: 'var(--text)' }}>
                    {label}
                  </span>
                  <span className="tabular-nums" style={{ color: 'var(--muted)' }}>
                    {n} ({pct}%)
                  </span>
                </div>
                <div className="h-2 rounded-full overflow-hidden" style={{ backgroundColor: 'var(--bar-track)' }}>
                  <div className="h-full rounded-full" style={{ width: `${pct}%`, backgroundColor: barColor }} />
                </div>
              </div>
            );
          })
        )}
      </div>
    );
  }

  function renderAnalytics() {
    const a = analytics || {
      total_leads: leads.length,
      unsent_count: unsentLeads.length,
      sent_count: sentCount,
      average_score: avgScore,
      overdue_waiting_24h: over24hCount,
      followups_due: dueLeads.length,
      median_capture_to_approved_minutes: null,
      approved_sample_size: 0,
      by_tier: { Hot: countTier('Hot'), Warm: countTier('Warm'), Cold: countTier('Cold') },
      by_stage: Object.fromEntries(STAGES.map((st) => [st, leads.filter((l) => (l.stage || 'New') === st).length])),
      by_source: {},
    };
    const total = a.total_leads;

    return (
      <div className="space-y-6">
        <div className="space-y-1">
          <h1 className="text-3xl sm:text-4xl font-bold tracking-tight" style={{ color: 'var(--text)' }}>
            Analytics
          </h1>
          <p className="text-sm" style={{ color: 'var(--muted)' }}>
            Calculated strictly from your account's database records.
          </p>
        </div>

        {total === 0 ? (
          <EmptyStatePanel
            title="No lead data yet."
            description="Add a sample lead, upload a CSV, or submit an inquiry in Try it live to see real analytics."
          >
            <button className="btn-primary rounded-xl px-4 py-2 text-sm font-semibold" onClick={() => setTab('live')}>
              Try it live
            </button>
            <button
              className="btn-secondary rounded-xl px-4 py-2 text-sm font-medium"
              disabled={busy}
              onClick={() => post('/api/leads/sample')}
            >
              Add sample lead
            </button>
          </EmptyStatePanel>
        ) : (
          <>
            <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-3">
              <div className="surface-card rounded-2xl p-4">
                <div className="text-xs" style={{ color: 'var(--muted)' }}>
                  Total leads
                </div>
                <div className="text-3xl font-bold tabular-nums mt-1.5" style={{ color: 'var(--text)' }}>
                  {a.total_leads}
                </div>
              </div>
              <div className="surface-card rounded-2xl p-4">
                <div className="text-xs" style={{ color: 'var(--muted)' }}>
                  In queue (unsent)
                </div>
                <div className="text-3xl font-bold tabular-nums mt-1.5" style={{ color: 'var(--text)' }}>
                  {a.unsent_count}
                </div>
              </div>
              <div className="surface-card rounded-2xl p-4">
                <div className="text-xs" style={{ color: 'var(--muted)' }}>
                  Waiting &gt; 24h
                </div>
                <div className="mt-1.5 flex items-center gap-2">
                  <span
                    className="text-3xl font-bold tabular-nums"
                    style={{ color: a.overdue_waiting_24h > 0 ? 'var(--overdue-text)' : 'var(--text)' }}
                  >
                    {a.overdue_waiting_24h}
                  </span>
                </div>
              </div>
              <div className="surface-card rounded-2xl p-4">
                <div className="text-xs" style={{ color: 'var(--muted)' }}>
                  Follow-ups due
                </div>
                <div className="text-3xl font-bold tabular-nums mt-1.5" style={{ color: 'var(--text)' }}>
                  {a.followups_due}
                </div>
              </div>
              <div className="surface-card rounded-2xl p-4">
                <div className="text-xs" style={{ color: 'var(--muted)' }}>
                  Approved (simulated)
                </div>
                <div className="text-3xl font-bold tabular-nums mt-1.5" style={{ color: 'var(--text)' }}>
                  {a.sent_count}
                </div>
              </div>
              <div className="surface-card rounded-2xl p-4">
                <div className="text-xs" style={{ color: 'var(--muted)' }}>
                  Median capture → approved
                </div>
                <div className="text-2xl font-bold tabular-nums mt-2" style={{ color: 'var(--text)' }}>
                  {a.median_capture_to_approved_minutes === null
                    ? 'No data'
                    : fmtDurationMins(a.median_capture_to_approved_minutes)}
                </div>
                <div className="text-[11px] mt-0.5" style={{ color: 'var(--muted)' }}>
                  {a.approved_sample_size ? `from ${a.approved_sample_size} approved` : 'approve an email first'}
                </div>
              </div>
            </div>

            <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
              {renderBarCard('Leads by tier', ['Hot', 'Warm', 'Cold'].map((t) => [t, a.by_tier[t] || 0]), total, 'var(--text)')}
              {renderBarCard('Leads by stage', STAGES.map((st) => [st, a.by_stage[st] || 0]), total, 'var(--muted)')}
              {renderBarCard('Leads by source', Object.entries(a.by_source || {}), total, 'var(--text)')}
            </div>
          </>
        )}
      </div>
    );
  }

  function renderConversionRows(rows) {
    if (!rows || !rows.length) {
      return (
        <p className="text-xs" style={{ color: 'var(--muted)' }}>
          No data recorded yet.
        </p>
      );
    }
    return (
      <div className="space-y-3">
        {rows.map((row) => {
          const pct = row.win_rate === null || row.win_rate === undefined ? 0 : Math.round(row.win_rate * 100);
          return (
            <div key={row.key || row.label} className="space-y-1.5">
              <div className="flex items-center justify-between gap-2 text-xs">
                <div className="flex items-center gap-1.5 min-w-0">
                  {row.category && (
                    <span
                      className="shrink-0 uppercase text-[10px] font-semibold px-1.5 py-0.5 rounded"
                      style={{ backgroundColor: 'var(--chip-bg)', color: 'var(--text)', border: '1px solid var(--border)' }}
                    >
                      {row.category}
                    </span>
                  )}
                  <span className="font-medium truncate" style={{ color: 'var(--text)' }}>
                    {row.label}
                  </span>
                  {row.current_points !== undefined && (
                    <span className="shrink-0 tabular-nums" style={{ color: 'var(--muted)' }}>
                      +{row.current_points}
                    </span>
                  )}
                </div>
                <span className="shrink-0 tabular-nums" style={{ color: 'var(--muted)' }}>
                  {row.closed > 0 ? `${row.won}/${row.closed} won (${pct}%)` : `0 closed (${row.total_leads} total)`}
                </span>
              </div>
              <div className="h-2 rounded-full overflow-hidden" style={{ backgroundColor: 'var(--bar-track)' }}>
                <div className="h-full rounded-full" style={{ width: `${row.closed > 0 ? pct : 0}%`, backgroundColor: 'var(--text)' }} />
              </div>
            </div>
          );
        })}
      </div>
    );
  }

  function renderOutcomes() {
    const o = outcomes || {
      total_leads: leads.length,
      closed_count: 0,
      won_count: 0,
      lost_count: 0,
      win_rate: null,
      synthetic_closed_count: 0,
      non_synthetic_closed_count: 0,
      by_tier: {},
      by_source: {},
      by_reason: [],
      recent_closed: [],
      calibration: {
        min_sample_size: 50,
        sample_size: 0,
        won_count: 0,
        lost_count: 0,
        excluded_synthetic_count: 0,
        has_enough_data: false,
        baseline_win_rate: null,
        auto_applied: false,
        warning:
          'Not enough data to suggest weight changes: 0 of 50 required closed, non-synthetic leads recorded. Small samples are unreliable, and scoring weights are never changed automatically.',
        suggestions: [],
      },
    };
    const cal = o.calibration;
    const tierRows = ['Hot', 'Warm', 'Cold'].map((t) => ({
      key: t,
      label: t,
      ...(o.by_tier[t] || { total_leads: 0, closed: 0, won: 0, lost: 0, win_rate: null }),
    }));
    const sourceRows = Object.entries(o.by_source || {}).map(([src, stats]) => ({
      key: src,
      label: src,
      ...stats,
    }));

    return (
      <div className="space-y-6">
        <div className="space-y-1">
          <h1 className="text-3xl sm:text-4xl font-bold tracking-tight" style={{ color: 'var(--text)' }}>
            Outcomes
          </h1>
          <p className="text-sm" style={{ color: 'var(--muted)' }}>
            Conversion rates computed strictly from your account's database records. Close leads as Won or Lost to track outcomes.
          </p>
        </div>

        <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
          <div className="surface-card rounded-2xl p-4">
            <div className="text-xs" style={{ color: 'var(--muted)' }}>
              Closed leads
            </div>
            <div className="text-3xl font-bold tabular-nums mt-1.5" style={{ color: 'var(--text)' }}>
              {o.closed_count}
            </div>
            <div className="text-[11px] mt-0.5 tabular-nums" style={{ color: 'var(--muted)' }}>
              {o.non_synthetic_closed_count} non-synthetic · {o.synthetic_closed_count} synthetic
            </div>
          </div>
          <div className="surface-card rounded-2xl p-4">
            <div className="text-xs" style={{ color: 'var(--muted)' }}>
              Won
            </div>
            <div className="text-3xl font-bold tabular-nums mt-1.5" style={{ color: 'var(--text)' }}>
              {o.won_count}
            </div>
          </div>
          <div className="surface-card rounded-2xl p-4">
            <div className="text-xs" style={{ color: 'var(--muted)' }}>
              Lost
            </div>
            <div className="text-3xl font-bold tabular-nums mt-1.5" style={{ color: 'var(--text)' }}>
              {o.lost_count}
            </div>
          </div>
          <div className="surface-card rounded-2xl p-4">
            <div className="text-xs" style={{ color: 'var(--muted)' }}>
              Overall win rate
            </div>
            <div className="text-3xl font-bold tabular-nums mt-1.5" style={{ color: 'var(--text)' }}>
              {fmtRate(o.win_rate)}
            </div>
            <div className="text-[11px] mt-0.5" style={{ color: 'var(--muted)' }}>
              {o.closed_count ? `from ${o.closed_count} closed` : 'close a lead first'}
            </div>
          </div>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          <div className="surface-card rounded-2xl p-5 space-y-3">
            <h2 className="text-sm font-semibold" style={{ color: 'var(--text)' }}>
              Conversion rate by tier
            </h2>
            {renderConversionRows(tierRows)}
          </div>
          <div className="surface-card rounded-2xl p-5 space-y-3">
            <h2 className="text-sm font-semibold" style={{ color: 'var(--text)' }}>
              Conversion rate by source
            </h2>
            {renderConversionRows(sourceRows)}
          </div>
        </div>

        <div className="surface-card rounded-2xl p-5 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-sm font-semibold" style={{ color: 'var(--text)' }}>
              Conversion rate by scoring reason
            </h2>
            <span className="text-xs" style={{ color: 'var(--muted)' }}>
              Rule-based signals (current weights)
            </span>
          </div>
          {renderConversionRows(o.by_reason || [])}
        </div>

        <div className="surface-card rounded-2xl p-5 space-y-4">
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div className="space-y-1">
              <h2 className="text-base font-bold" style={{ color: 'var(--text)' }}>
                Scoring calibration report
              </h2>
              <p className="text-xs" style={{ color: 'var(--muted)' }}>
                Sample size:{' '}
                <strong style={{ color: 'var(--text)' }}>
                  {cal.sample_size} / {cal.min_sample_size}
                </strong>{' '}
                closed, non-synthetic leads
                {cal.excluded_synthetic_count > 0
                  ? ` (${cal.excluded_synthetic_count} synthetic demo lead(s) excluded)`
                  : ''}
                .
              </p>
            </div>
            <span
              className="rounded-full px-2.5 py-0.5 text-[11px] font-medium"
              style={{ backgroundColor: 'var(--chip-bg)', color: 'var(--text)', border: '1px solid var(--border)' }}
            >
              Advisory only · never auto-applied
            </span>
          </div>

          <div
            className="rounded-xl p-3.5 text-xs leading-relaxed"
            style={{ backgroundColor: 'var(--bg)', border: '1px solid var(--border)', color: 'var(--text)' }}
          >
            {cal.warning}
          </div>

          {!cal.has_enough_data ? (
            <p className="text-xs" style={{ color: 'var(--muted)' }}>
              Weight adjustment suggestions are withheld until at least {cal.min_sample_size} closed, non-synthetic leads exist. Seeded demo leads and sample leads are marked synthetic and excluded.
            </p>
          ) : cal.suggestions && cal.suggestions.length > 0 ? (
            <div className="overflow-x-auto">
              <table className="w-full text-xs text-left">
                <thead
                  className="border-b uppercase tracking-wider text-[11px]"
                  style={{ borderColor: 'var(--border)', color: 'var(--muted)' }}
                >
                  <tr>
                    <th className="py-2 pr-3">Signal</th>
                    <th className="py-2 px-3">Current</th>
                    <th className="py-2 px-3">Suggested</th>
                    <th className="py-2 px-3">Win rate (with vs without)</th>
                    <th className="py-2 pl-3">Note</th>
                  </tr>
                </thead>
                <tbody>
                  {cal.suggestions.map((s) => (
                    <tr key={s.key} className="border-b last:border-b-0" style={{ borderColor: 'var(--border)' }}>
                      <td className="py-2.5 pr-3 font-medium" style={{ color: 'var(--text)' }}>
                        {s.label}
                      </td>
                      <td className="py-2.5 px-3 tabular-nums" style={{ color: 'var(--muted)' }}>
                        +{s.current_points}
                      </td>
                      <td className="py-2.5 px-3 tabular-nums font-semibold" style={{ color: 'var(--text)' }}>
                        +{s.suggested_points}
                      </td>
                      <td className="py-2.5 px-3 tabular-nums" style={{ color: 'var(--muted)' }}>
                        {Math.round(s.win_rate_with * 100)}% (n={s.sample_with}) vs {Math.round(s.win_rate_without * 100)}% (n=
                        {s.sample_without})
                      </td>
                      <td className="py-2.5 pl-3" style={{ color: 'var(--muted)' }}>
                        {s.rationale}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <p className="text-xs" style={{ color: 'var(--muted)' }}>
              No weight adjustment suggestions crossed the 10-point win-rate lift threshold for the current sample.
            </p>
          )}
        </div>

        {o.recent_closed && o.recent_closed.length > 0 && (
          <div className="surface-card rounded-2xl p-5 space-y-3">
            <h2 className="text-sm font-semibold" style={{ color: 'var(--text)' }}>
              Recent closed outcomes
            </h2>
            <div className="space-y-2">
              {o.recent_closed.map((item) => (
                <div
                  key={item.id}
                  className="rounded-xl p-3 flex flex-wrap items-start justify-between gap-2 text-xs"
                  style={{ backgroundColor: 'var(--bg)', border: '1px solid var(--border)' }}
                >
                  <div className="space-y-0.5">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="font-semibold" style={{ color: 'var(--text)' }}>
                        {item.full_name}
                      </span>
                      <span
                        className="rounded-full px-2 py-0.5 text-[11px] font-semibold uppercase"
                        style={{ backgroundColor: 'var(--chip-bg)', color: 'var(--text)', border: '1px solid var(--border)' }}
                      >
                        {item.outcome}
                      </span>
                      <span style={{ color: 'var(--muted)' }}>
                        {item.tier} · {item.lead_source}
                      </span>
                      {item.is_synthetic && (
                        <span
                          className="rounded-full px-2 py-0.5 text-[10px] font-medium"
                          style={{ backgroundColor: 'var(--chip-bg)', color: 'var(--muted)', border: '1px solid var(--border)' }}
                        >
                          synthetic
                        </span>
                      )}
                    </div>
                    <div style={{ color: 'var(--muted)' }}>Reason: {item.outcome_reason}</div>
                  </div>
                  {item.closed_at && (
                    <span className="tabular-nums" style={{ color: 'var(--muted)' }}>
                      {new Date(item.closed_at).toLocaleDateString()}
                    </span>
                  )}
                </div>
              ))}
            </div>
          </div>
        )}
      </div>
    );
  }

  function renderTryItLive() {
    return (
      <div className="space-y-6 max-w-3xl">
        <div className="space-y-1">
          <h1 className="text-3xl sm:text-4xl font-bold tracking-tight" style={{ color: 'var(--text)' }}>
            Try it live
          </h1>
          <p className="text-sm" style={{ color: 'var(--muted)' }}>
            Submit a test inquiry via{' '}
            <code
              className="text-xs px-1.5 py-0.5 rounded"
              style={{ backgroundColor: 'var(--chip-bg)', border: '1px solid var(--border)' }}
            >
              /api/leads/try-live
            </code>{' '}
            and inspect the score, reasons, and draft. External webhooks use{' '}
            <code
              className="text-xs px-1.5 py-0.5 rounded"
              style={{ backgroundColor: 'var(--chip-bg)', border: '1px solid var(--border)' }}
            >
              /api/leads/ingest
            </code>{' '}
            with{' '}
            <code
              className="text-xs px-1.5 py-0.5 rounded"
              style={{ backgroundColor: 'var(--chip-bg)', border: '1px solid var(--border)' }}
            >
              X-API-Key
            </code>
            .
          </p>
        </div>

        <form onSubmit={submitLive} className="surface-card rounded-2xl p-5 sm:p-6 space-y-5 text-sm">
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <label className="block font-medium" style={{ color: 'var(--text)' }}>
              Full name
              <input
                required
                className="input-field mt-1.5 rounded-xl p-2.5 w-full font-normal"
                value={form.full_name}
                onChange={(e) => setForm({ ...form, full_name: e.target.value })}
                placeholder="Priya Nair"
              />
            </label>
            <label className="block font-medium" style={{ color: 'var(--text)' }}>
              Work email
              <input
                required
                type="email"
                className="input-field mt-1.5 rounded-xl p-2.5 w-full font-normal"
                value={form.email}
                onChange={(e) => setForm({ ...form, email: e.target.value })}
                placeholder="priya@example.com"
              />
            </label>
            <label className="block font-medium" style={{ color: 'var(--text)' }}>
              Company
              <input
                required
                className="input-field mt-1.5 rounded-xl p-2.5 w-full font-normal"
                value={form.company_name}
                onChange={(e) => setForm({ ...form, company_name: e.target.value })}
                placeholder="Acme FinTech"
              />
            </label>
            <label className="block font-medium" style={{ color: 'var(--text)' }}>
              Job title
              <input
                required
                className="input-field mt-1.5 rounded-xl p-2.5 w-full font-normal"
                value={form.job_title}
                onChange={(e) => setForm({ ...form, job_title: e.target.value })}
                placeholder="VP Marketing"
              />
            </label>
            <label className="block font-medium" style={{ color: 'var(--text)' }}>
              Industry
              <select
                className="input-field mt-1.5 rounded-xl p-2.5 w-full font-normal"
                value={form.industry}
                onChange={(e) => setForm({ ...form, industry: e.target.value })}
              >
                {['SaaS', 'FinTech', 'Manufacturing', 'Healthcare', 'Retail', 'Education', 'Other'].map((x) => (
                  <option key={x}>{x}</option>
                ))}
              </select>
            </label>
            <label className="block font-medium" style={{ color: 'var(--text)' }}>
              Company size
              <input
                required
                type="number"
                min={1}
                className="input-field mt-1.5 rounded-xl p-2.5 w-full font-normal"
                value={form.company_size}
                onChange={(e) => setForm({ ...form, company_size: e.target.value })}
              />
            </label>
          </div>

          <div className="pt-4 border-t space-y-3" style={{ borderColor: 'var(--border)' }}>
            <div className="text-xs font-semibold uppercase tracking-wider" style={{ color: 'var(--muted)' }}>
              Simulated behaviour signals
            </div>
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
              <label className="block font-medium" style={{ color: 'var(--text)' }}>
                Website visits (simulated)
                <input
                  required
                  type="number"
                  min={0}
                  className="input-field mt-1.5 rounded-xl p-2.5 w-full font-normal"
                  value={form.website_visits}
                  onChange={(e) => setForm({ ...form, website_visits: e.target.value })}
                />
              </label>
              <label className="block font-medium" style={{ color: 'var(--text)' }}>
                Pricing page views (simulated)
                <input
                  required
                  type="number"
                  min={0}
                  className="input-field mt-1.5 rounded-xl p-2.5 w-full font-normal"
                  value={form.pricing_page_views}
                  onChange={(e) => setForm({ ...form, pricing_page_views: e.target.value })}
                />
              </label>
              <label className="block font-medium" style={{ color: 'var(--text)' }}>
                Days since active (simulated)
                <input
                  required
                  type="number"
                  min={0}
                  className="input-field mt-1.5 rounded-xl p-2.5 w-full font-normal"
                  value={form.last_active_days}
                  onChange={(e) => setForm({ ...form, last_active_days: e.target.value })}
                />
              </label>
            </div>
          </div>

          <div>
            <button type="submit" className="btn-primary rounded-xl px-5 py-2.5 text-sm font-semibold" disabled={busy}>
              {busy ? 'Scoring...' : 'Submit & score lead'}
            </button>
          </div>
        </form>

        {liveRes && (
          <div className="surface-card rounded-2xl p-5 sm:p-6 space-y-4">
            <div className="flex flex-wrap items-start justify-between gap-2">
              <div>
                <h2 className="text-lg font-bold" style={{ color: 'var(--text)' }}>
                  {liveRes.full_name}
                </h2>
                <p className="text-xs" style={{ color: 'var(--muted)' }}>
                  {liveRes.job_title} · {liveRes.company_name}
                </p>
              </div>
              <div className="flex flex-wrap items-center gap-2">
                <TierBadge tier={liveRes.tier} score={liveRes.score} />
                <span
                  className="rounded-full px-2.5 py-0.5 text-xs font-medium"
                  style={{ backgroundColor: 'var(--chip-bg)', color: 'var(--text)', border: '1px solid var(--border)' }}
                >
                  {liveRes.next_action}
                </span>
              </div>
            </div>

            <ScoreBreakdown lead={liveRes} />

            <div
              className="rounded-xl p-4 space-y-2 text-sm"
              style={{ backgroundColor: 'var(--bg)', border: '1px solid var(--border)' }}
            >
              <div className="flex items-center justify-between gap-2">
                <span className="text-xs font-semibold uppercase tracking-wider" style={{ color: 'var(--muted)' }}>
                  Generated follow-up draft
                </span>
                {liveRes.draft_source && (
                  <span
                    className="rounded-full px-2 py-0.5 text-[11px] font-medium"
                    style={{ backgroundColor: 'var(--chip-bg)', color: 'var(--text)', border: '1px solid var(--border)' }}
                  >
                    Source: {liveRes.draft_source === 'ai' ? 'ai' : 'template'}
                  </span>
                )}
              </div>
              <DraftSafetyBox flags={liveRes.draft_flags} />
              <div className="font-semibold" style={{ color: 'var(--text)' }}>
                {liveRes.generated_email_subject || 'Draft pending'}
              </div>
              <pre className="whitespace-pre-wrap font-sans text-sm leading-relaxed" style={{ color: 'var(--muted)' }}>
                {liveRes.generated_email_body || ''}
              </pre>
            </div>

            <div className="flex flex-wrap gap-2.5">
              <button className="btn-primary rounded-xl px-4 py-2 text-sm font-semibold" onClick={() => setSel(liveRes)}>
                Open in review panel
              </button>
              <button className="btn-secondary rounded-xl px-4 py-2 text-sm font-medium" onClick={() => setTab('queue')}>
                View in queue
              </button>
            </div>
          </div>
        )}
      </div>
    );
  }

  if (!authChecked) {
    return (
      <div className="min-h-screen relative flex items-center justify-center p-6 overflow-hidden">
        <CloseLineRays theme={theme} variant="auth" origin="top-right" />
        <div className="relative z-10 glass-panel rounded-2xl px-6 py-4 text-sm" style={{ color: 'var(--muted)' }}>
          Checking session...
        </div>
      </div>
    );
  }

  if (!user) {
    return (
      <div className="min-h-screen relative flex flex-col overflow-hidden">
        <CloseLineRays theme={theme} variant="auth" origin="top-right" />

        <header className="sticky top-4 z-30 px-4">
          <nav
            aria-label="Authentication navigation"
            className="pill-nav mx-auto max-w-md rounded-full px-3 py-2 flex items-center justify-between gap-2 shadow-sm"
          >
            <a
              href="/"
              className="rounded-full px-2.5 py-1.5 inline-flex items-center gap-2 font-display text-sm font-semibold tracking-tight"
              style={{ color: 'var(--text)' }}
            >
              <BrandMark />
              <span>CloseLine</span>
            </a>
            <button
              type="button"
              onClick={toggleTheme}
              className="rounded-full p-2 inline-flex items-center justify-center transition-colors hover:bg-[var(--pill-active)]"
              style={{ color: 'var(--muted)' }}
              aria-label="Toggle color theme"
              aria-pressed={String(theme === 'dark')}
              title="Toggle color theme"
            >
              <ThemeIcon theme={theme} />
            </button>
          </nav>
        </header>

        <main className="relative z-10 flex-1 flex items-center justify-center px-4 py-12">
          <div className="w-full max-w-md">
            <GlassPanel theme={theme} borderRadius={26} innerClassName="p-6 sm:p-8 space-y-6">
              <div className="space-y-1.5">
                <h1 className="font-display text-2xl font-bold tracking-tight" style={{ color: 'var(--text)' }}>
                  {authMode === 'login' ? 'Sign in to CloseLine' : 'Create your CloseLine account'}
                </h1>
                <p className="text-sm leading-relaxed" style={{ color: 'var(--muted)' }}>
                  {authMode === 'login'
                    ? 'Each account has isolated leads, analytics, and webhook API keys.'
                    : 'Requires an invite code. Your new workspace starts with 25 synthetic seed leads.'}
                </p>
              </div>

              <div
                className="flex rounded-full p-1 text-xs font-medium"
                style={{ backgroundColor: 'var(--bg)', border: '1px solid var(--border)' }}
              >
                <button
                  type="button"
                  className="flex-1 rounded-full py-1.5 transition-colors"
                  style={
                    authMode === 'login'
                      ? { backgroundColor: 'var(--pill-active)', color: 'var(--text)' }
                      : { color: 'var(--muted)' }
                  }
                  onClick={() => {
                    setAuthMode('login');
                    setAuthError('');
                  }}
                >
                  Log in
                </button>
                <button
                  type="button"
                  className="flex-1 rounded-full py-1.5 transition-colors"
                  style={
                    authMode === 'signup'
                      ? { backgroundColor: 'var(--pill-active)', color: 'var(--text)' }
                      : { color: 'var(--muted)' }
                  }
                  onClick={() => {
                    setAuthMode('signup');
                    setAuthError('');
                  }}
                >
                  Sign up
                </button>
              </div>

              {authError && (
                <div
                  role="alert"
                  className="rounded-xl px-3.5 py-2.5 text-xs font-medium"
                  style={{ backgroundColor: 'var(--bg)', border: '1px solid var(--text)', color: 'var(--text)' }}
                >
                  {authError}
                </div>
              )}

              <form onSubmit={submitAuth} className="space-y-4 text-sm">
                <label className="block font-medium" style={{ color: 'var(--text)' }}>
                  Email
                  <input
                    required
                    type="email"
                    autoComplete="email"
                    className="input-field mt-1.5 rounded-xl p-2.5 w-full font-normal"
                    value={authForm.email}
                    onChange={(e) => setAuthForm({ ...authForm, email: e.target.value })}
                    placeholder="you@example.com"
                  />
                </label>
                <label className="block font-medium" style={{ color: 'var(--text)' }}>
                  Password
                  <input
                    required
                    type="password"
                    minLength={authMode === 'signup' ? 8 : 1}
                    autoComplete={authMode === 'signup' ? 'new-password' : 'current-password'}
                    className="input-field mt-1.5 rounded-xl p-2.5 w-full font-normal"
                    value={authForm.password}
                    onChange={(e) => setAuthForm({ ...authForm, password: e.target.value })}
                    placeholder={authMode === 'signup' ? 'At least 8 characters' : 'Your password'}
                  />
                </label>
                {authMode === 'signup' && (
                  <label className="block font-medium" style={{ color: 'var(--text)' }}>
                    Invite code
                    <input
                      required
                      type="text"
                      className="input-field mt-1.5 rounded-xl p-2.5 w-full font-normal"
                      value={authForm.invite_code}
                      onChange={(e) => setAuthForm({ ...authForm, invite_code: e.target.value })}
                      placeholder="Enter SIGNUP_CODE"
                    />
                  </label>
                )}
                <button type="submit" className="btn-primary rounded-xl px-4 py-2.5 w-full text-sm font-semibold" disabled={busy}>
                  {busy ? 'Please wait...' : authMode === 'login' ? 'Log in' : 'Create account'}
                </button>
              </form>
            </GlassPanel>
          </div>
        </main>
      </div>
    );
  }

  return (
    <div className="min-h-screen relative flex flex-col">
      <a href="#main-content" className="skip-link">
        Skip to main content
      </a>
      <div className="fixed inset-x-0 top-0 h-[320px] pointer-events-none z-0 overflow-hidden" aria-hidden="true">
        <CloseLineRays theme={theme} variant="subtle" origin="top-right" />
      </div>

      <header className="sticky top-4 z-30 px-3 sm:px-4">
        <nav
          aria-label="Dashboard navigation"
          className="pill-nav mx-auto max-w-6xl rounded-full px-2.5 sm:px-3 py-2 flex items-center justify-between gap-2 shadow-sm"
        >
          <div className="flex items-center gap-1 min-w-0">
            <a
              href="/"
              className="rounded-full px-2 sm:px-2.5 py-1.5 inline-flex items-center gap-2 font-display text-sm font-semibold tracking-tight whitespace-nowrap shrink-0"
              style={{ color: 'var(--text)' }}
            >
              <BrandMark />
              <span>CloseLine</span>
            </a>
            <div className="hidden lg:flex items-center gap-0.5 xl:gap-1 pl-1">
              {navItems.map((item) => {
                const active = tab === item.id;
                return (
                  <button
                    key={item.id}
                    type="button"
                    aria-current={active ? 'page' : undefined}
                    onClick={() => setTab(item.id)}
                    className="rounded-full px-2.5 lg:px-3 py-1.5 text-xs lg:text-sm font-medium inline-flex items-center gap-1.5 transition-colors whitespace-nowrap hover:bg-[var(--pill-active)]"
                    style={
                      active
                        ? { backgroundColor: 'var(--pill-active)', color: 'var(--text)' }
                        : { color: 'var(--muted)' }
                    }
                  >
                    {active && (
                      <span
                        className="w-1.5 h-1.5 rounded-full shrink-0"
                        style={{ backgroundColor: 'var(--accent-warm)' }}
                        aria-hidden="true"
                      />
                    )}
                    <span>{item.label}</span>
                    {item.badge !== undefined && (
                      <span
                        className="rounded-full px-1.5 py-0.5 text-[11px] tabular-nums"
                        style={{ backgroundColor: 'var(--chip-bg)', color: 'var(--text)', border: '1px solid var(--border)' }}
                      >
                        {item.badge}
                      </span>
                    )}
                  </button>
                );
              })}
            </div>
          </div>

          <div className="flex items-center gap-1 sm:gap-1.5 shrink-0">
            <span
              className="rounded-full px-2 sm:px-2.5 py-1 text-[11px] font-semibold whitespace-nowrap"
              style={
                emailConfig.ready
                  ? { backgroundColor: 'var(--chip-bg)', color: 'var(--text)', border: '1px solid var(--border)' }
                  : { backgroundColor: 'var(--bg)', color: 'var(--overdue-text)', border: '1px solid var(--overdue-text)' }
              }
              title={
                emailConfig.ready
                  ? `Email mode: ${emailConfig.mode_label}`
                  : `Missing: ${(emailConfig.missing || []).join(', ')}`
              }
            >
              <span className="hidden sm:inline">Email: </span>
              {emailConfig.mode_label}
            </span>
            <button
              type="button"
              onClick={() => setShowAccount(true)}
              className="btn-secondary rounded-full px-2.5 sm:px-3 py-1 text-xs font-medium whitespace-nowrap"
            >
              API key
            </button>
            <button
              type="button"
              onClick={handleLogout}
              disabled={busy}
              className="rounded-full px-2 py-1 text-xs font-medium transition-colors whitespace-nowrap hover:bg-[var(--pill-active)]"
              style={{ color: 'var(--muted)' }}
            >
              Log out
            </button>
            <button
              type="button"
              onClick={toggleTheme}
              className="rounded-full p-1.5 sm:p-2 inline-flex items-center justify-center transition-colors hover:bg-[var(--pill-active)]"
              style={{ color: 'var(--muted)' }}
              aria-label="Toggle color theme"
              aria-pressed={String(theme === 'dark')}
              title="Toggle color theme"
            >
              <ThemeIcon theme={theme} />
            </button>
          </div>
        </nav>
      </header>

      <main id="main-content" tabIndex={-1} className="relative z-10 flex-1 w-full max-w-6xl mx-auto px-4 sm:px-6 py-8 sm:py-12 space-y-6 outline-none">
        {!emailConfig.ready && (
          <div role="alert" className="surface-card rounded-2xl px-4 py-3 text-xs space-y-1" style={{ borderColor: 'var(--overdue-text)' }}>
            <div className="font-semibold" style={{ color: 'var(--overdue-text)' }}>
              {emailConfig.mode_label} email mode is not ready to send
            </div>
            <p style={{ color: 'var(--muted)' }}>
              Missing required environment setting(s): <code className="font-mono">{(emailConfig.missing || []).join(', ')}</code>.
            </p>
          </div>
        )}
        {revealedKey && (
          <div role="status" className="surface-card rounded-2xl p-4 text-xs space-y-2" style={{ borderColor: 'var(--text)' }}>
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="font-semibold uppercase tracking-wider" style={{ color: 'var(--text)' }}>
                Your webhook X-API-Key (shown once — copy now)
              </span>
              <button type="button" className="underline" style={{ color: 'var(--muted)' }} onClick={() => setRevealedKey('')}>
                Dismiss
              </button>
            </div>
            <code
              className="block rounded-xl p-2.5 break-all font-mono text-xs"
              style={{ backgroundColor: 'var(--bg)', border: '1px solid var(--border)', color: 'var(--text)' }}
            >
              {revealedKey}
            </code>
          </div>
        )}
        {error && (
          <div role="alert" className="surface-card rounded-2xl px-4 py-3 text-sm flex flex-wrap items-center justify-between gap-2">
            <span style={{ color: 'var(--text)' }}>{error}</span>
            <button className="btn-secondary rounded-lg px-3 py-1 text-xs font-medium" onClick={load}>
              Retry
            </button>
          </div>
        )}

        {statusMsg && (
          <div role="status" className="surface-card rounded-2xl px-4 py-2.5 text-sm flex items-center justify-between gap-2">
            <span style={{ color: 'var(--text)' }}>{statusMsg}</span>
            <button className="text-xs underline" style={{ color: 'var(--muted)' }} onClick={() => setStatusMsg('')}>
              Dismiss
            </button>
          </div>
        )}

        {loading ? (
          <DashboardSkeleton />
        ) : (
          <div key={tab} className="panel-enter">
            {tab === 'queue'
              ? renderQueue()
              : tab === 'due'
                ? renderFollowUpsDue()
                : tab === 'all'
                  ? renderAllLeads()
                  : tab === 'analytics'
                    ? renderAnalytics()
                    : tab === 'outcomes'
                      ? renderOutcomes()
                      : renderTryItLive()}
          </div>
        )}
      </main>

      <footer
        className="relative z-10 max-w-6xl w-full mx-auto px-4 sm:px-6 pb-24 lg:pb-8 text-xs flex flex-wrap items-center justify-between gap-3"
        style={{ color: 'var(--muted)' }}
      >
        <span>Email mode: {emailConfig.mode_label} · Seeded demo leads are synthetic · Sends require human approval</span>
        <button
          type="button"
          className="btn-secondary rounded-lg px-3 py-1.5 text-xs font-medium"
          disabled={busy}
          onClick={() => setConfirmReset(true)}
        >
          Reset demo data
        </button>
      </footer>

      <nav
        aria-label="Mobile dashboard navigation"
        className="lg:hidden fixed bottom-0 inset-x-0 z-30 glass-panel border-t px-1 py-1.5"
        style={{ borderColor: 'var(--border)' }}
      >
        <div className="grid grid-cols-6 gap-0.5 max-w-2xl mx-auto">
          {navItems.map((item) => {
            const active = tab === item.id;
            const showBadge = (item.id === 'queue' || item.id === 'due') && item.badge > 0;
            return (
              <button
                key={item.id}
                type="button"
                aria-label={item.label}
                aria-current={active ? 'page' : undefined}
                onClick={() => setTab(item.id)}
                className="relative rounded-xl py-1.5 px-1 flex flex-col items-center justify-center gap-0.5 text-[10px] font-medium transition-colors"
                style={{
                  color: active ? 'var(--accent-warm)' : 'var(--muted)',
                  backgroundColor: active ? 'var(--pill-active)' : 'transparent',
                }}
              >
                <span className="relative inline-flex">
                  <NavIcon id={item.id} />
                  {showBadge && (
                    <span
                      className="absolute -top-1.5 -right-2.5 min-w-[14px] h-[14px] px-1 rounded-full text-[9px] font-semibold tabular-nums inline-flex items-center justify-center"
                      style={{ backgroundColor: 'var(--accent-warm)', color: '#09090B' }}
                    >
                      {item.badge}
                    </span>
                  )}
                </span>
                <span className="truncate max-w-full leading-tight">{item.shortLabel}</span>
              </button>
            );
          })}
        </div>
      </nav>

      {showAccount && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center p-4 backdrop-blur-sm"
          style={{ backgroundColor: 'var(--backdrop)' }}
          onClick={(e) => {
            if (e.target === e.currentTarget) setShowAccount(false);
          }}
        >
          <div
            role="dialog"
            aria-modal="true"
            aria-label="Account and webhook API key"
            className="w-full max-w-lg rounded-2xl p-6 space-y-4 shadow-2xl border"
            style={{ backgroundColor: 'var(--surface)', borderColor: 'var(--border)' }}
          >
            <div className="flex items-center justify-between gap-2">
              <h2 className="text-lg font-bold tracking-tight" style={{ color: 'var(--text)' }}>
                Account &amp; Webhook API key
              </h2>
              <button type="button" className="btn-secondary rounded-full px-3 py-1 text-xs font-medium" onClick={() => setShowAccount(false)}>
                Close
              </button>
            </div>
            <div className="space-y-2 text-sm">
              <div className="flex justify-between gap-2">
                <span style={{ color: 'var(--muted)' }}>Signed in as</span>
                <span className="font-medium" style={{ color: 'var(--text)' }}>
                  {user.email}
                </span>
              </div>
              <div className="flex justify-between gap-2">
                <span style={{ color: 'var(--muted)' }}>Daily AI drafts used</span>
                <span className="font-medium tabular-nums" style={{ color: 'var(--text)' }}>
                  {user.daily_ai_drafts_used} / {user.daily_ai_draft_limit}
                </span>
              </div>
              <div className="flex justify-between gap-2">
                <span style={{ color: 'var(--muted)' }}>Email mode</span>
                <span className="font-medium" style={{ color: 'var(--text)' }}>
                  {emailConfig.mode_label} ({emailConfig.provider})
                </span>
              </div>
              <div className="flex justify-between gap-2">
                <span style={{ color: 'var(--muted)' }}>Daily emails sent</span>
                <span className="font-medium tabular-nums" style={{ color: 'var(--text)' }}>
                  {emailConfig.daily_sends_used} / {emailConfig.daily_send_limit}
                </span>
              </div>
              <div className="flex justify-between gap-2">
                <span style={{ color: 'var(--muted)' }}>API key prefix</span>
                <code
                  className="text-xs px-2 py-0.5 rounded"
                  style={{ backgroundColor: 'var(--bg)', border: '1px solid var(--border)', color: 'var(--text)' }}
                >
                  {user.api_key_prefix || '—'}...
                </code>
              </div>
            </div>
            {revealedKey && (
              <div className="space-y-1.5 text-xs">
                <div className="font-semibold" style={{ color: 'var(--text)' }}>
                  New API key (shown once):
                </div>
                <code
                  className="block rounded-xl p-2.5 break-all font-mono"
                  style={{ backgroundColor: 'var(--bg)', border: '1px solid var(--border)', color: 'var(--text)' }}
                >
                  {revealedKey}
                </code>
              </div>
            )}
            <div
              className="rounded-xl p-3 space-y-1.5 text-xs"
              style={{ backgroundColor: 'var(--bg)', border: '1px solid var(--border)' }}
            >
              <div className="font-semibold" style={{ color: 'var(--muted)' }}>
                Webhook ingest example
              </div>
              <pre className="overflow-x-auto font-mono" style={{ color: 'var(--text)' }}>
                {`curl -X POST ${window.location.origin}/api/leads/ingest \\\n  -H "Content-Type: application/json" \\\n  -H "X-API-Key: ${revealedKey || `${user.api_key_prefix || 'cl_...'}...`}" \\\n  -d '{"full_name":"Priya Nair","email":"priya@example.com","company_name":"Acme","company_size":500,"industry":"FinTech","job_title":"VP Marketing"}'`}
              </pre>
            </div>
            <div className="flex flex-wrap justify-between gap-2 pt-1">
              <button
                type="button"
                className="btn-secondary rounded-xl px-4 py-2 text-sm font-medium"
                disabled={busy}
                onClick={rotateApiKey}
              >
                Rotate API key
              </button>
              <button
                type="button"
                className="btn-primary rounded-xl px-4 py-2 text-sm font-semibold"
                onClick={() => setShowAccount(false)}
              >
                Done
              </button>
            </div>
          </div>
        </div>
      )}

      {confirmReset && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center p-4 backdrop-blur-sm"
          style={{ backgroundColor: 'var(--backdrop)' }}
          onClick={(e) => {
            if (e.target === e.currentTarget) setConfirmReset(false);
          }}
        >
          <div
            role="dialog"
            aria-modal="true"
            aria-label="Confirm reset demo data"
            className="w-full max-w-md rounded-2xl p-6 space-y-4 shadow-2xl border"
            style={{ backgroundColor: 'var(--surface)', borderColor: 'var(--border)' }}
          >
            <h2 className="text-lg font-bold tracking-tight" style={{ color: 'var(--text)' }}>
              Reset demo data?
            </h2>
            <p className="text-sm leading-relaxed" style={{ color: 'var(--muted)' }}>
              This will clear all current leads, edits, stages, and simulated follow-ups, then re-seed the 25 synthetic demo leads.
            </p>
            <div className="flex flex-wrap justify-end gap-2 pt-2">
              <button
                type="button"
                className="btn-secondary rounded-xl px-4 py-2 text-sm font-medium"
                disabled={busy}
                onClick={() => setConfirmReset(false)}
              >
                Cancel
              </button>
              <button
                type="button"
                className="btn-primary rounded-xl px-4 py-2 text-sm font-semibold"
                disabled={busy}
                onClick={resetDemoData}
              >
                {busy ? 'Resetting...' : 'Confirm reset'}
              </button>
            </div>
          </div>
        </div>
      )}

      {closingLead && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center p-4 backdrop-blur-sm"
          style={{ backgroundColor: 'var(--backdrop)' }}
          onClick={(e) => {
            if (e.target === e.currentTarget) setClosingLead(null);
          }}
        >
          <form
            role="dialog"
            aria-modal="true"
            aria-label="Record closed outcome"
            onSubmit={submitCloseOutcome}
            className="w-full max-w-md rounded-2xl p-6 space-y-4 shadow-2xl border"
            style={{ backgroundColor: 'var(--surface)', borderColor: 'var(--border)' }}
          >
            <div className="space-y-1">
              <h2 className="text-lg font-bold tracking-tight" style={{ color: 'var(--text)' }}>
                Close lead
              </h2>
              <p className="text-xs" style={{ color: 'var(--muted)' }}>
                Record whether <strong style={{ color: 'var(--text)' }}>{closingLead.lead.full_name}</strong> was Won or Lost and why. Reminders will stop automatically.
              </p>
            </div>

            <div className="flex gap-2">
              <button
                type="button"
                className={`${closingLead.outcome === 'won' ? 'btn-primary' : 'btn-secondary'} flex-1 rounded-xl px-4 py-2 text-sm font-semibold`}
                onClick={() => setClosingLead({ ...closingLead, outcome: 'won', error: '' })}
              >
                Won
              </button>
              <button
                type="button"
                className={`${closingLead.outcome === 'lost' ? 'btn-primary' : 'btn-secondary'} flex-1 rounded-xl px-4 py-2 text-sm font-semibold`}
                onClick={() => setClosingLead({ ...closingLead, outcome: 'lost', error: '' })}
              >
                Lost
              </button>
            </div>

            <label className="block text-xs font-semibold uppercase tracking-wider" style={{ color: 'var(--muted)' }}>
              Reason (required)
              <input
                className="input-field mt-1.5 rounded-xl p-2.5 w-full text-sm font-normal"
                maxLength={300}
                placeholder={
                  closingLead.outcome === 'won'
                    ? 'e.g., Signed annual plan after demo'
                    : 'e.g., Chose competitor or paused budget'
                }
                value={closingLead.reason}
                onChange={(e) => setClosingLead({ ...closingLead, reason: e.target.value, error: '' })}
              />
            </label>

            {closingLead.error && (
              <p className="text-xs font-medium" style={{ color: 'var(--overdue-text)' }}>
                {closingLead.error}
              </p>
            )}

            <div className="flex flex-wrap justify-end gap-2 pt-2">
              <button
                type="button"
                className="btn-secondary rounded-xl px-4 py-2 text-sm font-medium"
                disabled={busy}
                onClick={() => setClosingLead(null)}
              >
                Cancel
              </button>
              <button type="submit" className="btn-primary rounded-xl px-4 py-2 text-sm font-semibold" disabled={busy}>
                {busy ? 'Saving...' : 'Save outcome'}
              </button>
            </div>
          </form>
        </div>
      )}

      {sel && (
        <div
          className="fixed inset-0 z-40 flex justify-end backdrop-blur-sm"
          style={{ backgroundColor: 'var(--backdrop)' }}
          onClick={(e) => {
            if (e.target === e.currentTarget) setSel(null);
          }}
        >
          <aside
            role="dialog"
            aria-modal="true"
            aria-label="Lead draft review"
            className="drawer-enter w-full sm:max-w-lg h-full flex flex-col overflow-hidden shadow-2xl border-l"
            style={{ backgroundColor: 'var(--surface)', borderColor: 'var(--border)' }}
          >
            <div
              className="shrink-0 flex items-center justify-between px-6 py-4 border-b"
              style={{ backgroundColor: 'var(--surface)', borderColor: 'var(--border)' }}
            >
              <TierBadge tier={sel.tier} score={sel.score} />
              <button
                ref={closePanelBtnRef}
                type="button"
                className="btn-secondary rounded-full px-3 py-1 text-xs font-medium"
                aria-label="Close lead panel"
                onClick={() => setSel(null)}
              >
                Close
              </button>
            </div>

            <div className="flex-1 overflow-y-auto p-6 space-y-5">
              <div className="space-y-1">
                <h2 className="text-2xl font-bold tracking-tight" style={{ color: 'var(--text)' }}>
                  {sel.full_name}
                </h2>
                <p className="text-sm" style={{ color: 'var(--muted)' }}>
                  {sel.job_title} at {sel.company_name} · {sel.email}
                </p>
                <div className="flex flex-wrap items-center gap-2 pt-2 text-xs">
                  <span
                    className="rounded-full px-2.5 py-0.5 font-medium"
                    style={{ backgroundColor: 'var(--chip-bg)', color: 'var(--text)', border: '1px solid var(--border)' }}
                  >
                    Next: {sel.next_action}
                  </span>
                  <label className="inline-flex items-center gap-1.5" style={{ color: 'var(--muted)' }}>
                    <span>Stage:</span>
                    <select
                      aria-label="Lead stage"
                      className="input-field rounded-full px-2.5 py-0.5 text-xs font-medium"
                      value={sel.stage || 'New'}
                      disabled={busy}
                      onChange={(e) => changeStage(sel.id, e.target.value)}
                    >
                      {STAGES.map((st) => (
                        <option key={st} value={st}>
                          {st}
                        </option>
                      ))}
                    </select>
                  </label>
                  <label className="inline-flex items-center gap-1.5" style={{ color: 'var(--muted)' }}>
                    <span>Consent:</span>
                    <select
                      aria-label="Consent status"
                      className="input-field rounded-full px-2.5 py-0.5 text-xs font-medium"
                      value={sel.consent_status || 'unknown'}
                      disabled={busy}
                      onChange={(e) => changeConsent(sel.id, e.target.value)}
                    >
                      <option value="unknown">Unknown</option>
                      <option value="opted_in">Opted in</option>
                      <option value="opted_out">Opted out</option>
                    </select>
                  </label>
                  {renderWaitCell(sel)}
                  {sel.is_synthetic && (
                    <span
                      className="rounded-full px-2.5 py-0.5 text-[11px] font-medium"
                      style={{ backgroundColor: 'var(--chip-bg)', color: 'var(--muted)', border: '1px solid var(--border)' }}
                    >
                      Synthetic demo
                    </span>
                  )}
                </div>

                {sel.stage === 'Closed' && sel.outcome && (
                  <div
                    className="mt-3 rounded-xl p-3 text-xs flex flex-wrap items-center justify-between gap-2"
                    style={{ backgroundColor: 'var(--bg)', border: '1px solid var(--border)' }}
                  >
                    <span style={{ color: 'var(--text)' }}>
                      <strong>Outcome: {sel.outcome === 'won' ? 'Won' : 'Lost'}</strong>
                      {sel.outcome_reason ? ` — ${sel.outcome_reason}` : ''}
                    </span>
                    <button
                      type="button"
                      className="btn-secondary rounded-lg px-2.5 py-1 text-xs font-medium"
                      disabled={busy}
                      onClick={() =>
                        setClosingLead({
                          lead: sel,
                          outcome: sel.outcome === 'lost' ? 'lost' : 'won',
                          reason: sel.outcome_reason || '',
                          error: '',
                        })
                      }
                    >
                      Edit outcome
                    </button>
                  </div>
                )}

                {sel.status === 'sent' && (
                  <div
                    className="mt-3 rounded-xl p-3 text-xs flex flex-wrap items-center justify-between gap-2"
                    style={{ backgroundColor: 'var(--bg)', border: '1px solid var(--border)' }}
                  >
                    <span style={{ color: 'var(--muted)' }}>
                      {sel.second_sent_at
                        ? 'Second follow-up sent (simulated).'
                        : sel.stage === 'Qualified' || sel.stage === 'Closed'
                          ? `Reminders stopped (${sel.stage}).`
                          : sel.followup_due
                            ? 'Second follow-up is due now.'
                            : sel.followup_due_at
                              ? `2nd follow-up due ${new Date(sel.followup_due_at).toLocaleDateString()}.`
                              : 'No reminder scheduled.'}
                    </span>
                    {!sel.second_sent_at &&
                      sel.stage !== 'Qualified' &&
                      sel.stage !== 'Closed' &&
                      (sel.followup_due ? (
                        <button
                          className="btn-primary rounded-lg px-2.5 py-1 text-xs font-semibold"
                          onClick={() => {
                            setSel(null);
                            setTab('due');
                          }}
                        >
                          Open Follow-ups due
                        </button>
                      ) : (
                        sel.followup_due_at && (
                          <button
                            className="btn-secondary rounded-lg px-2.5 py-1 text-xs font-medium"
                            disabled={busy}
                            onClick={() => makeDueNow(sel.id)}
                          >
                            Demo: make due now
                          </button>
                        )
                      ))}
                  </div>
                )}
              </div>

              <ScoreBreakdown lead={sel} />

              {sel.score_gap && sel.score_gap.next_tier && (
                <div
                  className="rounded-2xl p-4 space-y-2.5"
                  style={{ backgroundColor: 'var(--bg)', border: '1px solid var(--border)' }}
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="text-xs font-semibold uppercase tracking-wider" style={{ color: 'var(--text)' }}>
                      What would raise this score
                    </span>
                    <span
                      className="rounded-full px-2.5 py-0.5 text-[11px] font-semibold tabular-nums"
                      style={{ backgroundColor: 'var(--chip-bg)', color: 'var(--text)', border: '1px solid var(--border)' }}
                    >
                      +{sel.score_gap.points_needed} pts to reach {sel.score_gap.next_tier}
                    </span>
                  </div>
                  <ul className="space-y-1.5 text-xs" style={{ color: 'var(--muted)' }}>
                    {(sel.score_gap.suggestions || []).map((item) => (
                      <li key={item.label} className="flex items-start gap-2">
                        <span
                          className="mt-0.5 shrink-0 uppercase text-[10px] font-semibold px-1.5 py-0.5 rounded"
                          style={{ backgroundColor: 'var(--chip-bg)', color: 'var(--text)', border: '1px solid var(--border)' }}
                        >
                          {item.category}
                        </span>
                        <span>{item.label}</span>
                      </li>
                    ))}
                  </ul>
                </div>
              )}

              <div className="space-y-3">
                <div className="flex items-center justify-between gap-2">
                  <span className="text-xs font-semibold uppercase tracking-wider" style={{ color: 'var(--muted)' }}>
                    Follow-up draft
                  </span>
                  {sel.draft_source && (
                    <span
                      className="rounded-full px-2.5 py-0.5 text-[11px] font-medium"
                      style={{ backgroundColor: 'var(--chip-bg)', color: 'var(--text)', border: '1px solid var(--border)' }}
                    >
                      Source: {sel.draft_source === 'ai' ? 'ai' : 'template'}
                    </span>
                  )}
                </div>
                <DraftSafetyBox flags={checkDraftFlags(sel.generated_email_subject, sel.generated_email_body, sel.draft_flags)} />
                <label className="block text-xs font-semibold uppercase tracking-wider" style={{ color: 'var(--muted)' }}>
                  Subject
                  <input
                    className="input-field mt-1.5 rounded-xl p-2.5 w-full text-sm font-normal"
                    value={sel.generated_email_subject || ''}
                    onChange={(e) => setSel({ ...sel, generated_email_subject: e.target.value })}
                  />
                </label>
                <label className="block text-xs font-semibold uppercase tracking-wider" style={{ color: 'var(--muted)' }}>
                  Email draft
                  <textarea
                    rows={10}
                    className="input-field mt-1.5 rounded-xl p-2.5 w-full text-sm font-normal"
                    value={sel.generated_email_body || ''}
                    onChange={(e) => setSel({ ...sel, generated_email_body: e.target.value })}
                  />
                </label>
                <p className="text-xs" style={{ color: 'var(--muted)' }}>
                  {emailConfig.mode === 'simulated'
                    ? 'Simulated mode: approving records status in the database without sending an actual email.'
                    : emailConfig.mode === 'test'
                      ? 'Test mode: sends via Brevo only to addresses in EMAIL_TEST_ALLOWLIST, with sender footer and unsubscribe link.'
                      : 'Live mode: sends a real email via Brevo after you click Approve (requires opted_in consent), with sender name, physical address, and unsubscribe link.'}
                </p>
                <p className="text-xs" style={{ color: 'var(--muted)' }}>
                  Replies go to <strong style={{ color: 'var(--text)' }}>{user.email}</strong>
                </p>
                {sendBlockedReason(sel) && (
                  <div
                    role="alert"
                    className="rounded-xl p-3 text-xs font-medium"
                    style={{ backgroundColor: 'var(--bg)', border: '1px solid var(--overdue-text)', color: 'var(--overdue-text)' }}
                  >
                    {sendBlockedReason(sel)}
                  </div>
                )}
              </div>

              <div className="flex flex-wrap gap-2.5 pt-1">
                <button
                  className="btn-secondary rounded-xl px-4 py-2 text-sm font-medium"
                  disabled={busy}
                  onClick={async () => {
                    const d = await post(`/api/leads/${sel.id}/generate-followup`);
                    if (d) {
                      setSel(d);
                      if (d.draft_notice) setStatusMsg(d.draft_notice);
                    }
                  }}
                >
                  {sel.generated_email_body ? 'Regenerate draft' : 'Generate draft'}
                </button>
                <button
                  className="btn-primary rounded-xl px-4 py-2 text-sm font-semibold"
                  disabled={busy || !sel.generated_email_body || Boolean(sendBlockedReason(sel))}
                  onClick={async () => {
                    const d = await post(`/api/leads/${sel.id}/send-followup`, {
                      headers: { 'Content-Type': 'application/json' },
                      body: JSON.stringify({
                        subject: sel.generated_email_subject,
                        body: sel.generated_email_body,
                      }),
                    });
                    if (d) {
                      setSel(d);
                      await loadLeadEmails(d.id);
                      setStatusMsg(`Marked ${d.full_name} as sent (${d.send_mode || emailConfig.mode}).`);
                    }
                  }}
                >
                  {sendActionLabel(false, sel.status === 'sent')}
                </button>
              </div>

              <div className="pt-4 border-t space-y-3" style={{ borderColor: 'var(--border)' }}>
                <h3 className="text-xs font-semibold uppercase tracking-wider" style={{ color: 'var(--muted)' }}>
                  Email history
                </h3>
                {!leadEmails || leadEmails.length === 0 ? (
                  <p className="text-xs" style={{ color: 'var(--muted)' }}>
                    No emails sent to this lead yet.
                  </p>
                ) : (
                  <ul className="space-y-2">
                    {leadEmails.map((item) => (
                      <li
                        key={item.id}
                        className="rounded-xl p-2.5 text-xs space-y-1"
                        style={{ backgroundColor: 'var(--bg)', border: '1px solid var(--border)' }}
                      >
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <span className="font-semibold truncate" style={{ color: 'var(--text)' }}>
                            {item.subject || '(No subject)'}
                          </span>
                          <span
                            className="shrink-0 rounded-full px-2 py-0.5 text-[10px] font-semibold uppercase"
                            style={{ backgroundColor: 'var(--chip-bg)', color: 'var(--text)', border: '1px solid var(--border)' }}
                          >
                            {item.status} · {item.mode}
                          </span>
                        </div>
                        <div className="tabular-nums" style={{ color: 'var(--muted)' }}>
                          {item.created_at
                            ? new Date(item.created_at).toLocaleString([], {
                                month: 'short',
                                day: 'numeric',
                                hour: '2-digit',
                                minute: '2-digit',
                              })
                            : ''}
                        </div>
                      </li>
                    ))}
                  </ul>
                )}
              </div>

              <div className="pt-4 border-t space-y-3" style={{ borderColor: 'var(--border)' }}>
                <h3 className="text-xs font-semibold uppercase tracking-wider" style={{ color: 'var(--muted)' }}>
                  Activity timeline
                </h3>
                <ol className="space-y-2.5">
                  {(sel.activities || []).map((ev, idx) => (
                    <li key={idx} className="flex items-start gap-3 text-xs">
                      <span className="mt-1.5 w-1.5 h-1.5 rounded-full shrink-0" style={{ backgroundColor: 'var(--text)' }} />
                      <div className="flex-1 min-w-0">
                        <div className="flex flex-wrap items-baseline justify-between gap-2">
                          <span className="font-semibold" style={{ color: 'var(--text)' }}>
                            {ev.event}
                          </span>
                          {ev.at && (
                            <span className="tabular-nums" style={{ color: 'var(--muted)' }}>
                              {new Date(ev.at).toLocaleString([], {
                                month: 'short',
                                day: 'numeric',
                                hour: '2-digit',
                                minute: '2-digit',
                              })}
                            </span>
                          )}
                        </div>
                        <p style={{ color: 'var(--muted)' }}>{ev.detail}</p>
                      </div>
                    </li>
                  ))}
                </ol>
              </div>
            </div>
          </aside>
        </div>
      )}
    </div>
  );
}
