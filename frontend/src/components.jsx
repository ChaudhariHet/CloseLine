import React from 'react';

export function BrandMark({ size = 18 }) {
  return (
    <svg
      width={size}
      height={size}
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

export function DraftSafetyBox({ flags }) {
  if (!flags || !flags.length) return null;
  return (
    <div
      role="alert"
      className="rounded-xl p-3 space-y-1.5 text-xs"
      style={{ backgroundColor: 'var(--chip-bg)', border: '1px solid var(--text)' }}
    >
      <div className="font-semibold uppercase tracking-wider" style={{ color: 'var(--text)' }}>
        Flagged for human review
      </div>
      <ul className="list-disc pl-4 space-y-1" style={{ color: 'var(--muted)' }}>
        {flags.map((f) => (
          <li key={f}>{f}</li>
        ))}
      </ul>
    </div>
  );
}

export function TierBadge({ tier, score }) {
  const style =
    tier === 'Hot'
      ? { backgroundColor: 'var(--btn-primary-bg)', color: 'var(--btn-primary-text)', border: '1px solid transparent' }
      : tier === 'Warm'
        ? {
            backgroundColor: 'var(--accent-warm-soft)',
            color: 'var(--accent-warm)',
            border: '1px solid var(--accent-warm-border)',
          }
        : { backgroundColor: 'transparent', color: 'var(--muted)', border: '1px solid var(--border)' };

  return (
    <span
      className="inline-flex items-center rounded-full px-2.5 py-0.5 text-xs font-semibold tabular-nums whitespace-nowrap"
      style={style}
    >
      {score} · {tier}
    </span>
  );
}

export function ScoreBreakdown({ lead }) {
  const fit = lead.fit_score ?? 0;
  const intent = lead.intent_score ?? 0;
  const fitReasons = lead.fit_reasons || [];
  const intentReasons = lead.intent_reasons || [];

  return (
    <div className="space-y-4 py-4 border-y" style={{ borderColor: 'var(--border)' }}>
      <div>
        <div className="flex justify-between text-xs font-semibold mb-1.5">
          <span style={{ color: 'var(--text)' }}>Firmographic fit</span>
          <span className="tabular-nums" style={{ color: 'var(--text)' }}>{fit}/40</span>
        </div>
        <div className="h-1.5 rounded-full overflow-hidden" style={{ backgroundColor: 'var(--bar-track)' }}>
          <div className="h-full rounded-full" style={{ width: `${(fit / 40) * 100}%`, backgroundColor: 'var(--accent-warm)' }} />
        </div>
        <ul className="flex flex-wrap gap-1.5 mt-2">
          {fitReasons.length ? (
            fitReasons.map((r) => (
              <li
                key={r}
                className="rounded-md px-2 py-0.5 text-xs"
                style={{ backgroundColor: 'var(--chip-bg)', color: 'var(--text)', border: '1px solid var(--border)' }}
              >
                {r}
              </li>
            ))
          ) : (
            <li className="text-xs" style={{ color: 'var(--muted)' }}>No fit signals</li>
          )}
        </ul>
      </div>

      <div>
        <div className="flex justify-between text-xs font-semibold mb-1.5">
          <span style={{ color: 'var(--text)' }}>Behavioural intent</span>
          <span className="tabular-nums" style={{ color: 'var(--text)' }}>{intent}/60</span>
        </div>
        <div className="h-1.5 rounded-full overflow-hidden" style={{ backgroundColor: 'var(--bar-track)' }}>
          <div className="h-full rounded-full" style={{ width: `${(intent / 60) * 100}%`, backgroundColor: 'var(--accent-cool)' }} />
        </div>
        <ul className="flex flex-wrap gap-1.5 mt-2">
          {intentReasons.length ? (
            intentReasons.map((r) => (
              <li
                key={r}
                className="rounded-md px-2 py-0.5 text-xs"
                style={{ backgroundColor: 'var(--chip-bg)', color: 'var(--text)', border: '1px solid var(--border)' }}
              >
                {r}
              </li>
            ))
          ) : (
            <li className="text-xs" style={{ color: 'var(--muted)' }}>No recent intent signals</li>
          )}
        </ul>
      </div>
    </div>
  );
}

export function EmptyStatePanel({ title, description, children }) {
  return (
    <div className="surface-card rounded-2xl relative overflow-hidden p-8 sm:p-10 text-center space-y-3">
      <div
        aria-hidden="true"
        className="closeline-rays-fallback"
        style={{ height: '140px', bottom: 'auto', opacity: 0.45 }}
      />
      <div className="relative z-10 space-y-2 max-w-md mx-auto">
        <p className="font-display text-lg font-semibold tracking-tight" style={{ color: 'var(--text)' }}>
          {title}
        </p>
        {description && (
          <p className="text-sm leading-relaxed" style={{ color: 'var(--muted)' }}>
            {description}
          </p>
        )}
        {children && <div className="flex flex-wrap justify-center gap-2.5 pt-2">{children}</div>}
      </div>
    </div>
  );
}

export function NavIcon({ id }) {
  const common = {
    className: 'w-[18px] h-[18px]',
    viewBox: '0 0 24 24',
    fill: 'none',
    stroke: 'currentColor',
    strokeWidth: '1.8',
    strokeLinecap: 'round',
    strokeLinejoin: 'round',
    'aria-hidden': 'true',
  };
  switch (id) {
    case 'queue':
      return (
        <svg {...common}>
          <path d="M4 6h16M4 12h10M4 18h6" />
          <circle cx="18" cy="15" r="3" />
        </svg>
      );
    case 'due':
      return (
        <svg {...common}>
          <circle cx="12" cy="12" r="9" />
          <path d="M12 7v5l3 2" />
        </svg>
      );
    case 'all':
      return (
        <svg {...common}>
          <path d="M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2" />
          <circle cx="9" cy="7" r="4" />
          <path d="M22 21v-2a4 4 0 0 0-3-3.87M16 3.13a4 4 0 0 1 0 7.75" />
        </svg>
      );
    case 'analytics':
      return (
        <svg {...common}>
          <path d="M4 20V10M10 20V4M16 20v-7M22 20H2" />
        </svg>
      );
    case 'outcomes':
      return (
        <svg {...common}>
          <circle cx="12" cy="12" r="9" />
          <path d="m8.5 12.5 2.5 2.5 4.5-5" />
        </svg>
      );
    case 'live':
    default:
      return (
        <svg {...common}>
          <path d="M13 2 3 14h7l-1 8 10-12h-7l1-8Z" />
        </svg>
      );
  }
}

export function DashboardSkeleton() {
  return (
    <div role="status" aria-label="Loading leads" className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div className="space-y-2">
          <div className="skeleton-block h-9 w-48 rounded-xl" />
          <div className="skeleton-block h-4 w-72 max-w-full rounded-lg" />
        </div>
        <div className="flex gap-2">
          <div className="skeleton-block h-7 w-24 rounded-full" />
          <div className="skeleton-block h-7 w-32 rounded-full" />
        </div>
      </div>

      <div className="flex flex-wrap gap-2.5">
        <div className="skeleton-block h-10 flex-1 min-w-[200px] rounded-xl" />
        <div className="skeleton-block h-10 w-28 rounded-xl" />
        <div className="skeleton-block h-10 w-32 rounded-xl" />
      </div>

      <div className="surface-card rounded-2xl divide-y overflow-hidden" style={{ borderColor: 'var(--border)' }}>
        {[0, 1, 2, 3, 4, 5].map((idx) => (
          <div
            key={idx}
            className="p-4 flex items-center justify-between gap-4"
            style={{ borderColor: 'var(--border)' }}
          >
            <div className="space-y-2 flex-1 min-w-0">
              <div className="skeleton-block h-4 w-40 rounded" />
              <div className="skeleton-block h-3 w-28 rounded" />
            </div>
            <div className="hidden sm:block skeleton-block h-6 w-20 rounded-full" />
            <div className="hidden md:block skeleton-block h-6 w-16 rounded-full" />
            <div className="skeleton-block h-8 w-24 rounded-lg" />
          </div>
        ))}
      </div>
      <span className="sr-only">Loading leads...</span>
    </div>
  );
}

export function ThemeIcon({ theme }) {
  if (theme === 'dark') {
    return (
      <svg
        className="w-4 h-4"
        viewBox="0 0 24 24"
        fill="none"
        stroke="currentColor"
        strokeWidth="2"
        strokeLinecap="round"
        strokeLinejoin="round"
        aria-hidden="true"
      >
        <circle cx="12" cy="12" r="4" />
        <path d="M12 2v2M12 20v2M4.93 4.93l1.41 1.41M17.66 17.66l1.41 1.41M2 12h2M20 12h2M6.34 17.66l-1.41 1.41M19.07 4.93l-1.41 1.41" />
      </svg>
    );
  }
  return (
    <svg
      className="w-4 h-4"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="2"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      <path d="M21 12.79A9 9 0 1 1 11.21 3 7 7 0 0 0 21 12.79z" />
    </svg>
  );
}
