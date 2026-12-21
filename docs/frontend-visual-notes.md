# CloseLine Frontend Visual Identity Notes

Branch: `frontend-visual-identity` (never merge to `main` automatically; Render deploys from `main`).

## Design Direction
- **Signature element**: React Bits `SideRays` directional light rays tuned to CloseLine's warm-amber and ice-blue palette (`#FFC46B` + `#96c8ff` in dark mode; `#D98B2B` + `#3B82D6` with reduced opacity in light mode).
- **Restraint**: One bold moment per page (hero rays + display headline). Working dashboard screens stay high-contrast, scannable, and quiet.
- **Anti-generic guardrails**: No purple-cyan glows, no identical rounded cards everywhere, no scattered fade-ins on every section, no all-caps eyebrow labels above every heading, no fake stats/testimonials/logos.
- **Typography**: Self-hosted **Space Grotesk** (display headings, weights 500/600/700) and **Inter** (UI body & tabular numerals, weights 400/500/600/700) via `@fontsource` so the app complies with CloseLine's strict CSP without external font CDNs.

## Theme Tokens (`frontend/src/index.css`)
| Token | Dark | Light | Role |
| --- | --- | --- | --- |
| `--bg` | `#09090B` | `#FAF9F6` | Page background |
| `--surface` | `#111114` | `#FFFFFF` | Cards, panels, modals |
| `--border` | `#242429` | `#E4E2DC` | Hairline borders |
| `--text` | `#FAFAFA` | `#111113` | Primary text |
| `--muted` | `#A1A1AA` | `#52525B` | Secondary text |
| `--accent-warm` | `#FFC46B` | `#B45309` | Signature amber accent & focus ring |
| `--accent-cool` | `#96C8FF` | `#1D4ED8` | Secondary ice-blue accent |
| `--ray-color-1` / `--ray-color-2` | `#FFC46B` / `#96c8ff` | `#D98B2B` / `#3B82D6` | `SideRays` shader colours |

## Component Decisions (React Bits JS-CSS)
All component sources were reviewed from `https://reactbits.dev/r/<Name>-JS-CSS.json` before copying into `frontend/src/components/reactbits/`.

| Component | Decision | Where / Why |
| --- | --- | --- |
| **SideRays** | **Used** (lazy-loaded) | Signature background behind hero (`variant="hero"`), login/signup (`variant="auth"`), and subtle dashboard header tint (`variant="subtle"`). Built-in WebGL2 `lightMode` + static CSS conic/radial fallback via `CloseLineRays.jsx`. Zero external dependencies. |
| **FoldText** | **Used** | Landing page hero headline (`trigger="mount"`, subtle paper unfold on desktop; instant flat text under `prefers-reduced-motion`). Uses `gsap`. |
| **Magnet** | **Used** | Subtle magnetic pull on landing page primary/secondary CTAs only (disabled on coarse pointers and reduced motion). Zero dependencies. |
| **MagicBento** | **Used** (stripped demo code) | Landing page feature grid displaying real CloseLine capabilities only. Stripped `@hugeicons/react` and `@hugeicons/core-free-icons` plus unused demo visuals so zero extra icon packages are installed. |
| **ScrollExpand** | **Used** | Landing page real app screenshot showcase (real CloseLine screenshot, no stock images). Disabled/flattened gracefully on phones and reduced motion. Zero dependencies. |
| **GlassSurface** | **Used** | Login/signup form shell and selective floating elements (refractive on capable desktop browsers, frosted CSS fallback on phones/low-power devices). Zero dependencies. |
| **Particles** | **Skipped** | Competes directly with the signature `SideRays` background and would add a second WebGL2 context and GPU cost without helping readability on B2B workflows. |
| **Dock** | **Skipped** | A macOS-style magnifying icon dock hurts label scannability for 6 B2B triage tabs (`Queue`, `Follow-ups due`, `All leads`, `Analytics`, `Outcomes`, `Try it live`). Keeping a clean pill/top bar on desktop and a native bottom nav bar on phones is clearer and more accessible. |
| **TargetCursor** | **Skipped** | Replacing the OS cursor with a rotating reticle interferes with B2B usability, text selection, and pointer precision. |

## Reduced-Motion, Low-Power & Phone Fallback Layer
Managed by `frontend/src/hooks/useVisualPrefs.js`:
- `reducedMotion`: `(prefers-reduced-motion: reduce)` — disables WebGL rays, `FoldText` rotation, `Magnet` pull, `MagicBento` intro/tilt, `ScrollExpand` motion, and forces near-instant CSS transitions.
- `isPhone`: `(max-width: 639px)` — skips WebGL2 `SideRays` and heavy SVG/WebGL refraction in `GlassSurface`; renders the static CSS directional ray gradient and frosted glass panel instead.
- `isLowPower`: `hardwareConcurrency <= 2`, `deviceMemory <= 2`, or `navigator.connection.saveData === true` — disables heavy WebGL2 / refraction effects.
- `CloseLineRays.jsx` wraps lazy-loaded `SideRays` in a React `ErrorBoundary` + `Suspense` and switches to CSS fallback if WebGL2 is unavailable or context is lost.

## Added npm Dependencies & License
| Package | Version | Why Required |
| --- | --- | --- |
| `gsap` | `^3.15.1` | Required by `FoldText` (`gsap` + `gsap/ScrollTrigger`) |
| `@fontsource/space-grotesk` | `^5.3.1` | Self-hosted display font (strict CSP compatibility) |
| `@fontsource/inter` | `^5.3.2` | Self-hosted body & tabular-numeral font (strict CSP compatibility) |

Not installed (avoided intentionally): `@hugeicons/react`, `@hugeicons/core-free-icons` (stripped from `MagicBento`).

**React Bits License**: `MIT + Commons Clause License Condition v1.0`, Copyright (c) 2026 David Haz (`https://github.com/DavidHDev/react-bits`). Permits use and modification inside applications, websites, and products (including commercial), while prohibiting selling, sublicensing, or redistributing the components themselves standalone. Attribution headers are preserved at the top of each file in `frontend/src/components/reactbits/`.

## Bundle Size Log
| Stage | `index.html` | Main CSS (raw / gzip) | Main JS (raw / gzip) | Lazy Chunks | Notes |
| --- | --- | --- | --- | --- | --- |
| Baseline (`main` @ `4f1d75d`) | `1.58 kB` (`0.85 kB` gz) | `17.19 kB` (`4.20 kB` gz) | `219.88 kB` (`60.62 kB` gz) | — | Pre-visual-identity baseline |
| Stage 1 | `1.86 kB` (`1.00 kB` gz) | `35.72 kB` (`6.83 kB` gz) | `219.89 kB` (`60.62 kB` gz) | — | 6 React Bits components added under `frontend/src/components/reactbits/`, `@fontsource` Space Grotesk + Inter self-hosted, `Stage1Showcase` DEV-only (tree-shaken out of prod build); delta `+0.00 kB` gz JS |
| Stage 2 | `landing.html`: `1.19 kB` (`0.67 kB` gz)<br>`index.html`: `1.95 kB` (`1.02 kB` gz) | `components.css`: `38.28 kB` (`7.28 kB` gz)<br>`landing.css`: `8.74 kB` (`2.08 kB` gz) | Dashboard init: `main` `14.29 kB` + `components` `46.73 kB` = `61.02 kB` gz<br>Landing init: `landing` `15.35 kB` + `components` `46.73 kB` = `62.08 kB` gz | `SideRays`: `11.39 kB` (`4.72 kB` gz)<br>`FoldText` (`gsap`): `121.39 kB` (`48.13 kB` gz) | Multi-page Vite build; `/` serves `dist/landing.html` (fallback `static/landing.html`); initial JS delta `+0.40 kB` gz (`/app`), `+1.46 kB` gz (`/`) |
| Stage 3 | `landing.html`: `1.19 kB` (`0.67 kB` gz)<br>`index.html`: `1.10 kB` (`0.64 kB` gz) | `CloseLineRays.css`: `39.19 kB` (`7.43 kB` gz)<br>`landing.css`: `8.74 kB` (`2.08 kB` gz) | Dashboard init: `main` `15.49 kB` + `CloseLineRays` `49.14 kB` = `64.63 kB` gz<br>Landing init: `landing` `13.65 kB` + `CloseLineRays` `49.14 kB` = `62.79 kB` gz | `SideRays`: `4.73 kB` gz<br>`GlassSurface`: `13.01 kB` gz<br>`FoldText` (`gsap`): `48.14 kB` gz | Login/signup `GlassPanel`, subtle dashboard `CloseLineRays`, responsive bottom nav (`< lg`), `EmptyStatePanel`, amber/blue Fit & Intent bars; initial JS delta `+4.01 kB` gz (`/app`), `+2.17 kB` gz (`/`) |
| Stage 4 | `landing.html`: `1.19 kB` (`0.67 kB` gz)<br>`index.html`: `1.10 kB` (`0.64 kB` gz) | `CloseLineRays.css`: `28.89 kB` (`6.58 kB` gz)<br>`landing.css`: `8.74 kB` (`2.08 kB` gz) | Dashboard init: `main` `15.62 kB` + `CloseLineRays` `49.45 kB` = `65.07 kB` gz<br>Landing init: `landing` `13.70 kB` + `CloseLineRays` `49.45 kB` = `63.15 kB` gz | `SideRays`: `4.73 kB` gz<br>`GlassSurface`: `13.01 kB` gz<br>`FoldText` (`gsap`): `48.14 kB` gz | Latin font subsetting (removed 56 unused font files, `−10.3 kB` CSS), `DashboardSkeleton`, subtle tab/drawer transitions, skip links, lead drawer auto-focus, refreshed `docs/screenshots/*`; initial JS delta `+4.45 kB` gz (`/app`), `+2.53 kB` gz (`/`) |

## Stage 4 Polish Summary
- **Performance**: Switched `@fontsource/space-grotesk` and `@fontsource/inter` imports to `latin-*.css` subsets (`dist/assets/` reduced from 70 font files to 14 Latin `woff2`/`woff` files; main CSS reduced from `39.23 kB` to `28.89 kB`).
- **Loading & transitions**: Added `DashboardSkeleton` with `role="status"` and reduced-motion-safe shimmer, `160ms` `.panel-enter` tab transition, and `180ms` `.drawer-enter` lead panel slide-in (all disabled under `prefers-reduced-motion: reduce`).
- **Accessibility**: Added `.skip-link` (`Skip to main content`) and `id="main-content"` targets on both Landing and Dashboard, `aria-current="page"` on active desktop and mobile navigation buttons, auto-focus on the `Close lead panel` button when opening the lead drawer, and crisp `#FFC46B` / `#B45309` `:focus-visible` outlines.
- **Screenshots & README**: Refreshed `docs/screenshots/{landing-dark,landing-light,queue,lead-panel,followups-due,analytics,try-it-live}.png` and bundled the updated `queue.png` as `frontend/src/assets/queue-preview.png` for `ScrollExpand`. Updated `README.md` captions and architecture/endpoint notes honestly.
