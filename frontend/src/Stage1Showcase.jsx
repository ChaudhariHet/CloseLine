import React, { useState } from 'react';
import CloseLineRays from './components/CloseLineRays.jsx';
import FoldText from './components/reactbits/FoldText.jsx';
import Magnet from './components/reactbits/Magnet.jsx';
import MagicBento from './components/reactbits/MagicBento.jsx';
import GlassSurface from './components/reactbits/GlassSurface.jsx';
import ScrollExpand from './components/reactbits/ScrollExpand.jsx';
import { ThemeIcon } from './components.jsx';
import { useVisualPrefs } from './hooks/useVisualPrefs.js';

const BENTO_DEMO_ITEMS = [
  {
    id: 'queue',
    label: 'Queue',
    title: 'Contact now queue',
    description: 'Unsent leads sorted Hot first, then longest waiting, flagging > 24h waits.',
    colSpan: 2,
  },
  {
    id: 'score',
    label: 'Scoring',
    title: 'Fit + Intent breakdown',
    description: 'Deterministic Fit (40) and Intent (60) points with every signal listed.',
    colSpan: 2,
  },
  {
    id: 'drafts',
    label: 'Drafts',
    title: 'AI or template replies',
    description: 'Gemini drafting with automatic template fallback and safety checks.',
    colSpan: 1,
  },
  {
    id: 'approval',
    label: 'Safety',
    title: 'Human approval gate',
    description: 'Mode-gated sending with consent tracking and suppression lists.',
    colSpan: 2,
  },
  {
    id: 'outcomes',
    label: 'Outcomes',
    title: 'Calibration report',
    description: 'Advisory suggestions unlock only after 50 non-synthetic closed leads.',
    colSpan: 1,
  },
];

export default function Stage1Showcase() {
  const [theme, setTheme] = useState(() => document.documentElement.dataset.theme || 'dark');
  const prefs = useVisualPrefs();

  function toggleTheme() {
    const next = theme === 'light' ? 'dark' : 'light';
    document.documentElement.dataset.theme = next;
    setTheme(next);
  }

  return (
    <div className="min-h-screen relative" style={{ backgroundColor: 'var(--bg)', color: 'var(--text)' }}>
      <section className="relative min-h-[540px] flex flex-col justify-between overflow-hidden border-b" style={{ borderColor: 'var(--border)' }}>
        <CloseLineRays theme={theme} variant="hero" origin="top-right" />

        <div className="relative z-10 max-w-6xl w-full mx-auto px-6 pt-6 flex items-center justify-between gap-4">
          <div className="font-display text-sm font-semibold tracking-tight">CloseLine · Stage 1 Isolation Showcase</div>
          <div className="flex items-center gap-2">
            <span
              className="rounded-full px-2.5 py-1 text-[11px] font-medium tabular-nums"
              style={{ backgroundColor: 'var(--pill-bg)', border: '1px solid var(--border)', color: 'var(--muted)' }}
            >
              {prefs.disableHeavyEffects ? 'Fallback mode' : 'WebGL2 active'} · reduced:{String(prefs.reducedMotion)} · phone:{String(prefs.isPhone)}
            </span>
            <button
              type="button"
              onClick={toggleTheme}
              aria-label="Toggle color theme"
              className="pill-nav rounded-full p-2 inline-flex items-center justify-center"
              style={{ color: 'var(--text)' }}
            >
              <ThemeIcon theme={theme} />
            </button>
          </div>
        </div>

        <div className="relative z-10 max-w-6xl w-full mx-auto px-6 py-20 space-y-8">
          <h1 className="font-display font-bold tracking-tight max-w-4xl" style={{ lineHeight: 0.98 }}>
            <FoldText
              text="Know who to contact first."
              foldStyle="paper"
              splitBy="char"
              hinge="top"
              trigger="mount"
              foldAngle={92}
              duration={0.55}
              stagger={0.025}
              hoverRefold={prefs.allowMotion && !prefs.isCoarsePointer}
              fontSize="clamp(2.5rem, 6vw, 4.75rem)"
              fontWeight={700}
            />
          </h1>
          <p className="text-base sm:text-lg max-w-xl" style={{ color: 'var(--muted)' }}>
            DEV-only showcase validating SideRays, FoldText, Magnet, MagicBento, GlassSurface, and ScrollExpand in both themes.
          </p>
          <div className="flex flex-wrap items-center gap-4">
            <Magnet padding={80} magnetStrength={2.5} disabled={!prefs.allowMotion || prefs.isCoarsePointer}>
              <button type="button" className="btn-primary rounded-xl px-5 py-3 text-sm font-semibold">
                Primary Magnet CTA
              </button>
            </Magnet>
            <Magnet padding={80} magnetStrength={3} disabled={!prefs.allowMotion || prefs.isCoarsePointer}>
              <button type="button" className="btn-secondary rounded-xl px-5 py-3 text-sm font-medium">
                Secondary CTA
              </button>
            </Magnet>
          </div>
        </div>
      </section>

      <main className="max-w-6xl mx-auto px-6 py-16 space-y-20">
        <section className="space-y-4">
          <h2 className="font-display text-2xl font-bold tracking-tight">MagicBento (Real CloseLine features)</h2>
          <MagicBento
            items={BENTO_DEMO_ITEMS}
            theme={theme}
            glowColor={theme === 'dark' ? '#FFC46B' : '#B45309'}
            columns={4}
            rowHeight={168}
            gap={12}
            radius={20}
            enableBorderGlow={!prefs.isPhone}
            enableSpotlight={!prefs.isPhone}
            spotlightRadius={280}
            clickEffect={prefs.allowMotion}
            intro={prefs.allowMotion}
            disableAnimations={prefs.reducedMotion}
          />
        </section>

        <section className="space-y-4">
          <h2 className="font-display text-2xl font-bold tracking-tight">GlassSurface panel</h2>
          <div className="relative rounded-3xl overflow-hidden p-8 sm:p-12 flex items-center justify-center border" style={{ borderColor: 'var(--border)' }}>
            <CloseLineRays theme={theme} variant="auth" origin="top-left" />
            <div className="relative z-10 w-full max-w-md">
              <GlassSurface
                width="100%"
                height="auto"
                borderRadius={24}
                distortionScale={-120}
                displace={0.4}
                backgroundOpacity={theme === 'dark' ? 0.28 : 0.42}
                refraction={!prefs.disableHeavyEffects}
                className="w-full"
                style={{ minHeight: '140px' }}
              >
                <div className="w-full p-5 space-y-2 text-left">
                  <div className="font-display text-lg font-bold" style={{ color: 'var(--text)' }}>
                    Glass Surface Form Shell
                  </div>
                  <p className="text-sm" style={{ color: 'var(--muted)' }}>
                    Uses SVG/WebGL refraction on desktop and falls back cleanly to frosted glass on phones or low-power devices.
                  </p>
                </div>
              </GlassSurface>
            </div>
          </div>
        </section>

        <section className="space-y-4">
          <h2 className="font-display text-2xl font-bold tracking-tight">ScrollExpand (embedded container)</h2>
          <div className="rounded-3xl overflow-hidden border" style={{ borderColor: 'var(--border)', height: '380px' }}>
            <ScrollExpand
              src="data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='1200' height='720' viewBox='0 0 1200 720'%3E%3Crect width='1200' height='720' fill='%23111114'/%3E%3Crect x='48' y='48' width='1104' height='624' rx='24' fill='%2318181c' stroke='%23242429' stroke-width='2'/%3E%3Ctext x='600' y='350' fill='%23FFC46B' font-family='sans-serif' font-size='32' font-weight='700' text-anchor='middle'%3ECloseLine ScrollExpand Harness%3C/text%3E%3Ctext x='600' y='395' fill='%23A1A1AA' font-family='sans-serif' font-size='18' text-anchor='middle'%3E(Stage 2 uses the real app screenshot)%3C/text%3E%3C/svg%3E"
              alt="Stage 1 ScrollExpand test canvas"
              title="Queue Preview"
              scrollHint="Scroll inside container"
              startWidth={56}
              startHeight={68}
              startRadius={20}
              endRadius={0}
              mediaZoom={1.2}
              scrollDistance={0.8}
              holdDistance={0.25}
              enabled={prefs.allowMotion && !prefs.isPhone}
            />
          </div>
        </section>
      </main>
    </div>
  );
}
