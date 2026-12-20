export const TIER_RANK = { Hot: 0, Warm: 1, Cold: 2 };
export const STAGES = ['New', 'Contacted', 'Qualified', 'Closed'];
export const STATUS_LABEL = {
  new: 'New',
  drafted: 'Draft ready',
  sent: 'Sent (simulated)',
};

export const DEFAULT_EMAIL_CONFIG = {
  mode: 'simulated',
  mode_label: 'Simulated',
  provider: 'simulated',
  ready: true,
  missing: [],
  daily_sends_used: 0,
  daily_send_limit: 50,
};

export function waitMins(iso) {
  if (!iso) return 0;
  return Math.max(0, Math.floor((Date.now() - Date.parse(iso)) / 60000));
}

export function isOver24h(lead) {
  return lead && lead.status !== 'sent' && waitMins(lead.created_at) > 24 * 60;
}

export function fmtWait(iso) {
  const m = waitMins(iso);
  const hr = Math.floor(m / 60);
  const d = Math.floor(hr / 24);
  if (d >= 1) return `${d}d ${hr % 24}h`;
  if (hr >= 1) return `${hr}h ${m % 60}m`;
  return `${m}m`;
}

export function fmtDurationMins(mins) {
  if (mins === null || mins === undefined) return '—';
  const total = Math.round(mins);
  const hr = Math.floor(total / 60);
  const d = Math.floor(hr / 24);
  if (d >= 1) return `${d}d ${hr % 24}h`;
  if (hr >= 1) return `${hr}h ${total % 60}m`;
  return `${total}m`;
}

export function fmtRate(rate) {
  if (rate === null || rate === undefined) return 'No data';
  return `${Math.round(rate * 100)}%`;
}

export function topReason(reasons) {
  if (!reasons || !reasons.length) return '—';
  return [...reasons].sort((a, b) => {
    const pa = Number((a.match(/\(\+(\d+)\)/) || [0, 0])[1]);
    const pb = Number((b.match(/\(\+(\d+)\)/) || [0, 0])[1]);
    return pb - pa;
  })[0];
}

const SAFETY_RULES = [
  [/(?:[\$€£₹]\s*\d+|\b(?:usd|eur|gbp|inr)\s*\d+|\b\d+(?:[.,]\d+)?\s*(?:usd|eur|gbp|inr|dollars?|euros?|pounds?|rupees?)\b|\b\d+\s*\/\s*(?:mo|month|yr|year|seat|user)\b|\bper\s+(?:month|year|seat|user)\b|\bstarts?\s+at\s+\d+)/i, 'Mentions pricing or monetary figures — verify nothing was invented.'],
  [/\b\d+(?:\.\d+)?\s*(?:%|percent\b)/i, 'Contains a percentage figure — verify it is not an invented statistic.'],
  [/\b(?:thanks?\s+for\s+(?:your\s+)?repl(?:y|ying)|thank\s+you\s+for\s+(?:your\s+)?repl(?:y|ying)|your\s+(?:recent\s+)?repl(?:y|ies)|got\s+your\s+(?:repl(?:y|ies)|response)|appreciate\s+your\s+response|following\s+up\s+on\s+your\s+repl(?:y|response))\b/i, 'Claims or implies the lead replied to an earlier message.'],
  [/\b(?:saw\s+(?:that\s+)?you\s+(?:opened|read|viewed|clicked)|noticed\s+(?:that\s+)?you\s+(?:opened|read|viewed|clicked)|you\s+(?:opened|read)\s+(?:my|our)\s+(?:last\s+|previous\s+)?(?:email|note|message)|since\s+you\s+(?:opened|read)\s+(?:my|our))\b/i, 'Claims or implies the lead opened or read an email.'],
];

export function checkDraftFlags(subject, body, serverFlags) {
  const text = `${subject || ''}\n${body || ''}`;
  if (!text.trim()) return [];
  const found = SAFETY_RULES.filter(([rx]) => rx.test(text)).map(([, msg]) => msg);
  if (found.length) return found;
  return Array.isArray(serverFlags) ? serverFlags : [];
}
