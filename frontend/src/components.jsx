import React from 'react';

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
        ? { backgroundColor: 'var(--chip-bg)', color: 'var(--text)', border: '1px solid var(--border)' }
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
          <div className="h-full rounded-full" style={{ width: `${(fit / 40) * 100}%`, backgroundColor: 'var(--text)' }} />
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
          <div className="h-full rounded-full" style={{ width: `${(intent / 60) * 100}%`, backgroundColor: 'var(--muted)' }} />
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
