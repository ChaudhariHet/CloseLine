import React, { Suspense, lazy, useEffect, useMemo, useState } from 'react';
import CloseLineRays from './components/CloseLineRays.jsx';
import Magnet from './components/reactbits/Magnet.jsx';
import MagicBento from './components/reactbits/MagicBento.jsx';
import ScrollExpand from './components/reactbits/ScrollExpand.jsx';
import { ThemeIcon } from './components.jsx';
import { useVisualPrefs } from './hooks/useVisualPrefs.js';
import queuePreviewImg from './assets/queue-preview.png';

const LazyFoldText = lazy(() => import('./components/reactbits/FoldText.jsx'));

const HERO_HEADLINE = 'Know who to contact first, and what to say.';

const EXAMPLE_REASONS = [
  'Pricing page views (+30)',
  'Decision-maker (+15)',
  'Active 2d ago (+15)',
  '500 employees (+12)',
  'Website visits (+12)',
  'Target industry (+10)',
];

const TIER_RULES = [
  { tier: 'Hot', range: '75–100', action: 'Call today', tone: 'hot' },
  { tier: 'Warm', range: '45–74', action: 'Send industry example', tone: 'warm' },
  { tier: 'Cold', range: '0–44', action: 'Add to nurture list', tone: 'cold' },
];

const STEPS = [
  {
    num: '01',
    title: 'Capture',
    body: 'Ingest native, HubSpot-style, or Salesforce-style payloads via POST /api/leads/ingest (X-API-Key), upload a CSV up to 500 rows, or test directly in Try it live.',
  },
  {
    num: '02',
    title: 'Score',
    body: 'Deterministic rules total Firmographic Fit (40) and Behavioural Intent (60), assign Hot (75+), Warm (45–74), or Cold (< 45), and set the next action.',
  },
  {
    num: '03',
    title: 'Review & follow up',
    body: 'Hot leads queue a background draft (Gemini with template fallback), flag risky claims, require human approval, and schedule a 3-day second follow-up.',
  },
];

function BrandMark() {
  return (
    <svg
      width="18"
      height="18"
      viewBox="0 0 32 32"
      fill="none"
      aria-hidden="true"
      className="shrink-0"
    >
      <rect width="32" height="32" rx="8" fill="var(--btn-primary-bg)" />
      <path d="M9 21L15 11h3l-6 10H9zm7 0l6-10h3l-6 10h-3z" fill="var(--accent-warm)" />
    </svg>
  );
}

function StaticHeadline() {
  return (
    <span
      className="font-display font-bold tracking-tight block"
      style={{
        fontSize: 'clamp(2.5rem, 5.2vw, 4.35rem)',
        lineHeight: 1.02,
        letterSpacing: '-0.035em',
        color: 'var(--text)',
      }}
    >
      {HERO_HEADLINE}
    </span>
  );
}

export default function LandingPage() {
  const [theme, setTheme] = useState(() => document.documentElement.dataset.theme || 'dark');
  const prefs = useVisualPrefs();

  useEffect(() => {
    const root = document.documentElement;
    if (root.dataset.theme !== theme) {
      root.dataset.theme = theme;
    }
    const onStorage = (e) => {
      if (e.key === 'closeline-theme' && (e.newValue === 'light' || e.newValue === 'dark')) {
        setTheme(e.newValue);
        root.dataset.theme = e.newValue;
      }
    };
    window.addEventListener('storage', onStorage);
    return () => window.removeEventListener('storage', onStorage);
  }, [theme]);

  function toggleTheme() {
    const next = theme === 'light' ? 'dark' : 'light';
    document.documentElement.dataset.theme = next;
    setTheme(next);
    try {
      localStorage.setItem('closeline-theme', next);
    } catch {}
  }

  const bentoItems = useMemo(
    () => [
      {
        id: 'queue',
        colSpan: 2,
        rowSpan: 2,
        content: (
          <div className="flex flex-col h-full justify-between gap-5">
            <div className="space-y-2">
              <div className="text-xs font-medium" style={{ color: 'var(--accent-warm)' }}>
                Priority queue
              </div>
              <h3 className="font-display text-2xl font-bold tracking-tight" style={{ color: 'var(--text)' }}>
                Contact now queue
              </h3>
              <p className="text-sm leading-relaxed max-w-md" style={{ color: 'var(--muted)' }}>
                Lists unsent leads ordered Hot first, then longest waiting by capture time. Unsent leads waiting over 24 hours are highlighted in red.
              </p>
            </div>

            <div className="rounded-2xl overflow-hidden border" style={{ borderColor: 'var(--border)', backgroundColor: 'var(--bg)' }}>
              <div
                className="px-3.5 py-2 border-b flex items-center justify-between text-[11px] font-medium"
                style={{ borderColor: 'var(--border)', color: 'var(--muted)' }}
              >
                <span>Rule-based tier thresholds</span>
                <span className="tabular-nums">0–100 scale</span>
              </div>
              <div className="divide-y" style={{ borderColor: 'var(--border)' }}>
                {TIER_RULES.map((row) => (
                  <div
                    key={row.tier}
                    className="px-3.5 py-2.5 flex items-center justify-between gap-3 text-xs"
                    style={{ borderColor: 'var(--border)' }}
                  >
                    <div className="flex items-center gap-2.5 min-w-0">
                      <span
                        className="inline-flex items-center justify-center rounded-full px-2 py-0.5 font-semibold text-[11px] shrink-0"
                        style={
                          row.tone === 'hot'
                            ? { backgroundColor: 'var(--btn-primary-bg)', color: 'var(--btn-primary-text)' }
                            : row.tone === 'warm'
                              ? { backgroundColor: 'var(--accent-warm-soft)', color: 'var(--accent-warm)', border: '1px solid var(--accent-warm-border)' }
                              : { backgroundColor: 'var(--chip-bg)', color: 'var(--muted)', border: '1px solid var(--border)' }
                        }
                      >
                        {row.tier}
                      </span>
                      <span className="tabular-nums font-medium shrink-0" style={{ color: 'var(--text)' }}>
                        {row.range}
                      </span>
                    </div>
                    <span className="truncate" style={{ color: 'var(--muted)' }}>
                      {row.action}
                    </span>
                  </div>
                ))}
              </div>
              <div
                className="px-3.5 py-2 border-t flex items-center justify-between text-[11px]"
                style={{ borderColor: 'var(--border)', backgroundColor: 'var(--overdue-bg)', color: 'var(--overdue-text)' }}
              >
                <span className="font-medium">Waiting &gt; 24h unsent</span>
                <span>Flagged at top of tier</span>
              </div>
            </div>
          </div>
        ),
      },
      {
        id: 'fit-intent',
        colSpan: 2,
        rowSpan: 1,
        content: (
          <div className="flex flex-col h-full justify-between gap-3">
            <div className="space-y-1.5">
              <h3 className="font-display text-lg font-bold tracking-tight" style={{ color: 'var(--text)' }}>
                Fit &amp; Intent breakdown
              </h3>
              <p className="text-sm leading-relaxed" style={{ color: 'var(--muted)' }}>
                Separate bars for Firmographic Fit (40) and Behavioural Intent (60), every point reason shown, plus &ldquo;What would raise this score&rdquo; guidance.
              </p>
            </div>
            <div className="grid grid-cols-2 gap-3 pt-1">
              <div className="space-y-1">
                <div className="flex justify-between text-[11px] tabular-nums" style={{ color: 'var(--muted)' }}>
                  <span>Fit max</span>
                  <span style={{ color: 'var(--text)' }}>40 pts</span>
                </div>
                <div className="h-1.5 rounded-full overflow-hidden" style={{ backgroundColor: 'var(--bar-track)' }}>
                  <div className="h-full rounded-full" style={{ width: '40%', backgroundColor: 'var(--accent-warm)' }} />
                </div>
              </div>
              <div className="space-y-1">
                <div className="flex justify-between text-[11px] tabular-nums" style={{ color: 'var(--muted)' }}>
                  <span>Intent max</span>
                  <span style={{ color: 'var(--text)' }}>60 pts</span>
                </div>
                <div className="h-1.5 rounded-full overflow-hidden" style={{ backgroundColor: 'var(--bar-track)' }}>
                  <div className="h-full rounded-full" style={{ width: '60%', backgroundColor: 'var(--accent-cool)' }} />
                </div>
              </div>
            </div>
          </div>
        ),
      },
      {
        id: 'ai-drafts',
        colSpan: 1,
        rowSpan: 1,
        content: (
          <div className="flex flex-col h-full justify-between gap-2">
            <h3 className="font-display text-base font-bold tracking-tight" style={{ color: 'var(--text)' }}>
              AI drafts &amp; safety flags
            </h3>
            <p className="text-xs leading-relaxed" style={{ color: 'var(--muted)' }}>
              Gemini API with automatic template fallback, clear <code className="font-mono">ai</code> / <code className="font-mono">template</code> source label, and regex flags for prices or unverified claims.
            </p>
          </div>
        ),
      },
      {
        id: 'reminders',
        colSpan: 1,
        rowSpan: 1,
        content: (
          <div className="flex flex-col h-full justify-between gap-2">
            <h3 className="font-display text-base font-bold tracking-tight" style={{ color: 'var(--text)' }}>
              3-day follow-up queue
            </h3>
            <p className="text-xs leading-relaxed" style={{ color: 'var(--muted)' }}>
              Database-backed job queue schedules a second follow-up 3 days after send. Stops automatically on Qualified, Closed, or opted-out.
            </p>
          </div>
        ),
      },
      {
        id: 'email-modes',
        colSpan: 2,
        rowSpan: 1,
        content: (
          <div className="flex flex-col h-full justify-between gap-3">
            <div className="space-y-1.5">
              <h3 className="font-display text-lg font-bold tracking-tight" style={{ color: 'var(--text)' }}>
                Mode-gated email delivery
              </h3>
              <p className="text-sm leading-relaxed" style={{ color: 'var(--muted)' }}>
                Simulated by default, Test allowlist, or Live Brevo HTTP API — only after human approval. Checks <code className="text-xs font-mono">opted_in</code> consent in live mode, sets Reply-To to your account, appends unsubscribe links, and enforces suppression lists and daily caps.
              </p>
            </div>
            <div className="flex flex-wrap gap-1.5 text-[11px] font-medium">
              {['Simulated', 'Test allowlist', 'Live (Brevo)'].map((label) => (
                <span
                  key={label}
                  className="rounded-full px-2.5 py-0.5"
                  style={{ backgroundColor: 'var(--chip-bg)', color: 'var(--text)', border: '1px solid var(--border)' }}
                >
                  {label}
                </span>
              ))}
            </div>
          </div>
        ),
      },
      {
        id: 'outcomes-crm',
        colSpan: 2,
        rowSpan: 1,
        content: (
          <div className="flex flex-col h-full justify-between gap-3">
            <div className="space-y-1.5">
              <h3 className="font-display text-lg font-bold tracking-tight" style={{ color: 'var(--text)' }}>
                Outcomes, calibration &amp; CRM
              </h3>
              <p className="text-sm leading-relaxed" style={{ color: 'var(--muted)' }}>
                Won/Lost reasons when closing leads, owner-scoped analytics, HubSpot/Salesforce webhook mapping, and CSV export. Advisory calibration suggestions unlock only after 50 non-synthetic closed leads — weights never change automatically.
              </p>
            </div>
            <div className="text-[11px] tabular-nums" style={{ color: 'var(--muted)' }}>
              Synthetic demo leads are excluded from calibration.
            </div>
          </div>
        ),
      },
    ],
    []
  );

  const allowDynamicHero = prefs.allowMotion && !prefs.isPhone;
  const allowMagnetic = prefs.allowMotion && !prefs.isCoarsePointer;
  const allowScrollExpand = prefs.allowMotion && !prefs.isPhone;

  return (
    <div className="min-h-screen relative overflow-x-clip" style={{ backgroundColor: 'var(--bg)', color: 'var(--text)' }}>
      {/* Sticky Navigation */}
      <header className="sticky top-4 z-40 px-4">
        <nav
          aria-label="Main navigation"
          className="pill-nav mx-auto max-w-4xl rounded-full px-3 py-2 flex items-center justify-between gap-2 shadow-sm"
        >
          <div className="flex items-center gap-1 sm:gap-2 min-w-0">
            <a
              href="/"
              className="rounded-full px-2.5 py-1.5 inline-flex items-center gap-2 font-display text-sm font-semibold tracking-tight whitespace-nowrap"
              style={{ color: 'var(--text)' }}
            >
              <BrandMark />
              <span>CloseLine</span>
            </a>
            <a
              href="#how-it-works"
              className="hidden sm:inline-flex rounded-full px-3 py-1.5 text-sm font-medium transition-colors whitespace-nowrap hover:bg-[var(--pill-active)]"
              style={{ color: 'var(--muted)' }}
            >
              How it works
            </a>
            <a
              href="#features"
              className="hidden sm:inline-flex rounded-full px-3 py-1.5 text-sm font-medium transition-colors whitespace-nowrap hover:bg-[var(--pill-active)]"
              style={{ color: 'var(--muted)' }}
            >
              Features
            </a>
          </div>
          <div className="flex items-center gap-1.5 sm:gap-2 shrink-0">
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
            <a
              href="/app"
              className="btn-primary rounded-full px-3.5 sm:px-4 py-1.5 text-xs sm:text-sm font-semibold whitespace-nowrap"
            >
              Open dashboard
            </a>
          </div>
        </nav>
      </header>

      {/* Hero Stage (Signature Bold Moment: SideRays + FoldText headline) */}
      <section className="relative -mt-16 pt-28 pb-16 sm:pt-36 sm:pb-24 overflow-hidden">
        <CloseLineRays theme={theme} variant="hero" origin="top-right" />

        <div className="relative z-10 max-w-6xl mx-auto px-6 grid grid-cols-1 lg:grid-cols-12 gap-12 lg:gap-10 items-center">
          <div className="lg:col-span-7 space-y-7">
            <h1 className="font-display font-bold tracking-tight" style={{ lineHeight: 1.02 }}>
              {allowDynamicHero ? (
                <Suspense fallback={<StaticHeadline />}>
                  <LazyFoldText
                    text={HERO_HEADLINE}
                    foldStyle="paper"
                    splitBy="char"
                    hinge="top"
                    trigger="mount"
                    foldAngle={88}
                    duration={0.46}
                    stagger={0.014}
                    ease="power3.out"
                    hoverRefold={!prefs.isCoarsePointer}
                    refoldRadius={130}
                    refoldAngle={38}
                    perspective={700}
                    creaseShading={0.45}
                    fontSize="clamp(2.5rem, 5.2vw, 4.35rem)"
                    fontWeight={700}
                  />
                </Suspense>
              ) : (
                <StaticHeadline />
              )}
            </h1>

            <p className="text-base sm:text-lg leading-relaxed max-w-xl" style={{ color: 'var(--muted)' }}>
              CloseLine scores every incoming inquiry on a transparent Fit + Intent scale, orders who waits longest first, and drafts the follow-up for your review.
            </p>

            <div className="flex flex-wrap items-center gap-3 pt-1">
              <Magnet padding={90} magnetStrength={2.2} disabled={!allowMagnetic}>
                <a
                  href="/app"
                  className="btn-primary rounded-xl px-5 py-3 text-sm font-semibold inline-flex items-center gap-2 whitespace-nowrap"
                >
                  Open dashboard
                  <span aria-hidden="true">→</span>
                </a>
              </Magnet>
              <Magnet padding={90} magnetStrength={2.6} disabled={!allowMagnetic}>
                <a
                  href="#how-it-works"
                  className="btn-secondary rounded-xl px-5 py-3 text-sm font-medium inline-flex items-center whitespace-nowrap"
                >
                  See how it works
                </a>
              </Magnet>
            </div>

            <p className="text-xs pt-1" style={{ color: 'var(--muted)' }}>
              Rule-based scoring · Human approval required · Simulated email by default
            </p>
          </div>

          {/* Grounded Example Lead Card (clearly labelled synthetic) */}
          <div className="lg:col-span-5">
            <div className="glass-panel rounded-3xl p-6 space-y-5">
              <div className="flex items-start justify-between gap-3">
                <div className="space-y-1 min-w-0">
                  <span
                    className="inline-flex items-center rounded-full px-2.5 py-0.5 text-[11px] font-medium"
                    style={{
                      backgroundColor: 'var(--chip-bg)',
                      color: 'var(--muted)',
                      border: '1px solid var(--border)',
                    }}
                  >
                    Example · Synthetic lead
                  </span>
                  <h2 className="font-display text-xl font-bold tracking-tight pt-1" style={{ color: 'var(--text)' }}>
                    Priya Nair
                  </h2>
                  <p className="text-sm" style={{ color: 'var(--muted)' }}>
                    VP Marketing · Acme FinTech
                  </p>
                </div>
                <div className="text-right space-y-1 shrink-0">
                  <span className="btn-primary inline-flex items-center rounded-full px-3 py-1 text-xs font-semibold tabular-nums">
                    94/100 · Hot
                  </span>
                  <div className="text-xs font-medium" style={{ color: 'var(--accent-warm)' }}>
                    Call today
                  </div>
                </div>
              </div>

              <div className="space-y-3 py-4 border-y" style={{ borderColor: 'var(--border)' }}>
                <div>
                  <div className="flex justify-between text-xs font-medium mb-1.5">
                    <span style={{ color: 'var(--muted)' }}>Firmographic fit</span>
                    <span className="tabular-nums font-semibold" style={{ color: 'var(--text)' }}>
                      37/40
                    </span>
                  </div>
                  <div className="h-1.5 rounded-full overflow-hidden" style={{ backgroundColor: 'var(--bar-track)' }}>
                    <div
                      className="h-full rounded-full"
                      style={{ width: '92.5%', backgroundColor: 'var(--accent-warm)' }}
                    />
                  </div>
                </div>
                <div>
                  <div className="flex justify-between text-xs font-medium mb-1.5">
                    <span style={{ color: 'var(--muted)' }}>Behavioural intent</span>
                    <span className="tabular-nums font-semibold" style={{ color: 'var(--text)' }}>
                      57/60
                    </span>
                  </div>
                  <div className="h-1.5 rounded-full overflow-hidden" style={{ backgroundColor: 'var(--bar-track)' }}>
                    <div
                      className="h-full rounded-full"
                      style={{ width: '95%', backgroundColor: 'var(--accent-cool)' }}
                    />
                  </div>
                </div>
                <ul className="flex flex-wrap gap-1.5 pt-1">
                  {EXAMPLE_REASONS.map((reason) => (
                    <li
                      key={reason}
                      className="rounded-md px-2 py-0.5 text-[11px] tabular-nums"
                      style={{
                        backgroundColor: 'var(--chip-bg)',
                        color: 'var(--text)',
                        border: '1px solid var(--border)',
                      }}
                    >
                      {reason}
                    </li>
                  ))}
                </ul>
              </div>

              <div
                className="rounded-2xl p-4 space-y-2 text-sm"
                style={{ backgroundColor: 'var(--bg)', border: '1px solid var(--border)' }}
              >
                <div className="flex items-center justify-between gap-2 text-[11px]" style={{ color: 'var(--muted)' }}>
                  <span className="font-semibold" style={{ color: 'var(--text)' }}>
                    Follow-up draft · Template
                  </span>
                  <span>Human approval required</span>
                </div>
                <div className="font-semibold text-sm" style={{ color: 'var(--text)' }}>
                  Priya, faster lead follow-up at Acme FinTech
                </div>
                <p className="text-xs leading-relaxed" style={{ color: 'var(--muted)' }}>
                  Hi Priya, thank you for your interest. CloseLine helps FinTech teams see which leads to contact first and follow up quickly. Could we book 20 minutes this week?
                </p>
              </div>
            </div>
          </div>
        </div>
      </section>

      <main className="relative z-10 space-y-24 sm:space-y-32 pb-20">
        {/* Real App Preview (ScrollExpand on desktop/tablet with motion; static frame on phone/reduced-motion) */}
        <section aria-labelledby="preview-heading" className="space-y-6">
          <div className="max-w-6xl mx-auto px-6 space-y-2">
            <h2
              id="preview-heading"
              className="font-display text-3xl sm:text-4xl font-bold tracking-tight"
              style={{ color: 'var(--text)' }}
            >
              See the queue before you sign in.
            </h2>
            <p className="text-sm sm:text-base max-w-2xl" style={{ color: 'var(--muted)' }}>
              A real capture of the Contact now queue showing unsent leads ordered Hot first, then longest waiting, with &gt; 24h waits flagged.
            </p>
          </div>

          {allowScrollExpand ? (
            <div className="queue-scroll-expand max-w-6xl mx-auto px-4 sm:px-6">
              <ScrollExpand
                src={queuePreviewImg}
                alt="CloseLine Contact now queue sorted Hot first then longest waiting"
                scrollHint="Scroll to expand the Contact now queue"
                useWindowScroll={true}
                startWidth={82}
                startHeight={76}
                startRadius={20}
                endRadius={16}
                mediaZoom={1.06}
                scrollDistance={0.38}
                holdDistance={0.04}
                overlayScrim={0.04}
              />
            </div>
          ) : (
            <div className="max-w-6xl mx-auto px-6">
              <figure className="space-y-2.5">
                <div
                  className="rounded-2xl overflow-hidden border shadow-xl"
                  style={{ borderColor: 'var(--border)', backgroundColor: 'var(--surface)' }}
                >
                  <img
                    src={queuePreviewImg}
                    alt="CloseLine Contact now queue sorted Hot first then longest waiting"
                    className="w-full h-auto block"
                  />
                </div>
                <figcaption className="text-xs" style={{ color: 'var(--muted)' }}>
                  CloseLine Contact now queue screenshot (seeded synthetic demo leads).
                </figcaption>
              </figure>
            </div>
          )}
        </section>

        {/* How It Works — Editorial 3-column ruled layout */}
        <section id="how-it-works" className="scroll-mt-24 max-w-6xl mx-auto px-6 space-y-10">
          <div className="max-w-2xl space-y-2.5">
            <h2 className="font-display text-3xl sm:text-4xl font-bold tracking-tight" style={{ color: 'var(--text)' }}>
              From raw inquiry to reviewed reply.
            </h2>
            <p className="text-sm sm:text-base" style={{ color: 'var(--muted)' }}>
              Three clear steps with no black-box scoring or unapproved sends.
            </p>
          </div>

          <div
            className="grid grid-cols-1 md:grid-cols-3 border-t md:divide-x divide-y md:divide-y-0"
            style={{ borderColor: 'var(--border)' }}
          >
            {STEPS.map((step) => (
              <div
                key={step.num}
                className="py-7 md:py-8 md:px-7 first:md:pl-0 last:md:pr-0 space-y-3"
                style={{ borderColor: 'var(--border)' }}
              >
                <div
                  className="font-display text-2xl font-bold tabular-nums"
                  style={{ color: 'var(--accent-warm)' }}
                >
                  {step.num}
                </div>
                <h3 className="font-display text-xl font-bold tracking-tight" style={{ color: 'var(--text)' }}>
                  {step.title}
                </h3>
                <p className="text-sm leading-relaxed" style={{ color: 'var(--muted)' }}>
                  {step.body}
                </p>
              </div>
            ))}
          </div>
        </section>

        {/* Feature Bento Grid — MagicBento (real CloseLine features only) */}
        <section id="features" className="scroll-mt-24 max-w-6xl mx-auto px-6 space-y-10">
          <div className="max-w-2xl space-y-2.5">
            <h2 className="font-display text-3xl sm:text-4xl font-bold tracking-tight" style={{ color: 'var(--text)' }}>
              Everything built for transparent triage.
            </h2>
            <p className="text-sm sm:text-base" style={{ color: 'var(--muted)' }}>
              Features shipped in this repository today — no placeholder roadmap claims.
            </p>
          </div>

          <MagicBento
            items={bentoItems}
            theme={theme}
            glowColor={theme === 'dark' ? '#FFC46B' : '#B45309'}
            columns={4}
            rowHeight={208}
            gap={12}
            radius={20}
            textAutoHide={false}
            enableBorderGlow={!prefs.isPhone}
            enableSpotlight={!prefs.isPhone}
            spotlightRadius={300}
            clickEffect={prefs.allowMotion}
            intro={false}
            disableAnimations={prefs.reducedMotion}
          />
        </section>

        {/* Closing Editorial CTA */}
        <section className="max-w-6xl mx-auto px-6">
          <div
            className="relative overflow-hidden border-t pt-14 pb-6 flex flex-col sm:flex-row items-start sm:items-end justify-between gap-8"
            style={{ borderColor: 'var(--border)' }}
          >
            <div className="space-y-3 max-w-xl">
              <h2 className="font-display text-3xl sm:text-4xl font-bold tracking-tight" style={{ color: 'var(--text)' }}>
                Your next best lead shouldn&rsquo;t wait behind a flat inbox.
              </h2>
              <p className="text-sm" style={{ color: 'var(--muted)' }}>
                Runs on SQLite or PostgreSQL · Seeded demo leads are synthetic · Sends require human approval
              </p>
            </div>
            <Magnet padding={90} magnetStrength={2.4} disabled={!allowMagnetic}>
              <a
                href="/app"
                className="btn-primary rounded-xl px-6 py-3 text-sm font-semibold whitespace-nowrap inline-flex items-center gap-2"
              >
                Open dashboard
                <span aria-hidden="true">→</span>
              </a>
            </Magnet>
          </div>
        </section>
      </main>

      <footer className="max-w-6xl mx-auto px-6 pb-10 pt-4 border-t flex flex-wrap items-center justify-between gap-3 text-xs" style={{ borderColor: 'var(--border)', color: 'var(--muted)' }}>
        <div className="inline-flex items-center gap-2">
          <BrandMark />
          <span>CloseLine · Transparent rule-based lead triage</span>
        </div>
        <div className="flex items-center gap-4">
          <a href="#how-it-works" className="hover:underline">How it works</a>
          <a href="#features" className="hover:underline">Features</a>
          <a href="/app" className="hover:underline" style={{ color: 'var(--text)' }}>Dashboard</a>
        </div>
      </footer>
    </div>
  );
}
