import React, { Component, Suspense, lazy, useState } from 'react';
import { useVisualPrefs } from '../hooks/useVisualPrefs.js';

const LazyGlassSurface = lazy(() => import('./reactbits/GlassSurface.jsx'));

class GlassErrorBoundary extends Component {
  constructor(props) {
    super(props);
    this.state = { hasError: false };
  }

  static getDerivedStateFromError() {
    return { hasError: true };
  }

  componentDidCatch() {
    this.props.onError?.();
  }

  render() {
    if (this.state.hasError) return this.props.fallback;
    return this.props.children;
  }
}

export default function GlassPanel({
  theme = 'dark',
  borderRadius = 26,
  className = '',
  innerClassName = 'p-6 sm:p-8',
  children,
}) {
  const { disableHeavyEffects } = useVisualPrefs();
  const [failed, setFailed] = useState(false);

  const fallback = (
    <div
      className={`glass-panel ${className}`}
      style={{ borderRadius: `${borderRadius}px` }}
    >
      <div className={innerClassName}>{children}</div>
    </div>
  );

  if (disableHeavyEffects || failed) {
    return fallback;
  }

  const innerTint =
    theme === 'light'
      ? 'rgba(255, 255, 255, 0.78)'
      : 'rgba(17, 17, 20, 0.62)';

  return (
    <GlassErrorBoundary fallback={fallback} onError={() => setFailed(true)}>
      <Suspense fallback={fallback}>
        <LazyGlassSurface
          width="100%"
          height="auto"
          borderRadius={borderRadius}
          distortionScale={-100}
          displace={0.35}
          backgroundOpacity={theme === 'dark' ? 0.34 : 0.56}
          saturation={1.25}
          refraction={true}
          className={className}
        >
          <div
            className={`w-full text-left ${innerClassName}`}
            style={{
              backgroundColor: innerTint,
              borderRadius: `${Math.max(8, borderRadius - 6)}px`,
            }}
          >
            {children}
          </div>
        </LazyGlassSurface>
      </Suspense>
    </GlassErrorBoundary>
  );
}
