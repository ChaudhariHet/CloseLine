import React, { Component, Suspense, lazy, useState } from 'react';
import { useVisualPrefs } from '../hooks/useVisualPrefs.js';

const LazySideRays = lazy(() => import('./reactbits/SideRays.jsx'));

class RaysErrorBoundary extends Component {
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
    if (this.state.hasError) return null;
    return this.props.children;
  }
}

const PRESETS = {
  hero: {
    dark: {
      rayColor1: '#FFC46B',
      rayColor2: '#96c8ff',
      blend: 0.56,
      speed: 2.2,
      intensity: 1.75,
      spread: 2.0,
      density: 5,
      sharpness: 0.48,
      glow: 0.85,
      opacity: 0.78,
      lightMode: false,
      followMouse: true,
    },
    light: {
      rayColor1: '#D98B2B',
      rayColor2: '#3B82D6',
      blend: 0.54,
      speed: 2.0,
      intensity: 1.35,
      spread: 2.1,
      density: 5,
      sharpness: 0.42,
      glow: 0.65,
      opacity: 0.36,
      lightMode: true,
      followMouse: true,
    },
  },
  auth: {
    dark: {
      rayColor1: '#FFC46B',
      rayColor2: '#96c8ff',
      blend: 0.58,
      speed: 1.6,
      intensity: 1.5,
      spread: 2.2,
      density: 4.5,
      sharpness: 0.42,
      glow: 0.7,
      opacity: 0.62,
      lightMode: false,
      followMouse: true,
    },
    light: {
      rayColor1: '#D98B2B',
      rayColor2: '#3B82D6',
      blend: 0.55,
      speed: 1.5,
      intensity: 1.2,
      spread: 2.2,
      density: 4.5,
      sharpness: 0.38,
      glow: 0.55,
      opacity: 0.30,
      lightMode: true,
      followMouse: true,
    },
  },
  subtle: {
    dark: {
      rayColor1: '#FFC46B',
      rayColor2: '#96c8ff',
      blend: 0.6,
      speed: 1.0,
      intensity: 1.1,
      spread: 2.4,
      density: 4,
      sharpness: 0.35,
      glow: 0.5,
      opacity: 0.32,
      lightMode: false,
      followMouse: false,
    },
    light: {
      rayColor1: '#D98B2B',
      rayColor2: '#3B82D6',
      blend: 0.58,
      speed: 1.0,
      intensity: 0.9,
      spread: 2.4,
      density: 4,
      sharpness: 0.32,
      glow: 0.4,
      opacity: 0.18,
      lightMode: true,
      followMouse: false,
    },
  },
};

export default function CloseLineRays({
  theme = 'dark',
  variant = 'hero',
  origin = 'top-right',
  className = '',
  style,
}) {
  const { disableHeavyEffects } = useVisualPrefs();
  const [webglFailed, setWebglFailed] = useState(false);

  const mode = theme === 'light' ? 'light' : 'dark';
  const preset = (PRESETS[variant] || PRESETS.hero)[mode];
  const fallbackOpacity = variant === 'subtle' ? (mode === 'light' ? 0.55 : 0.45) : mode === 'light' ? 0.72 : 0.9;
  const shouldRenderWebGL = !disableHeavyEffects && !webglFailed;

  return (
    <div
      aria-hidden="true"
      className={`pointer-events-none select-none overflow-hidden ${className}`}
      style={{ position: 'absolute', inset: 0, ...style }}
    >
      <div className="closeline-rays-fallback" style={{ opacity: fallbackOpacity }} />
      {shouldRenderWebGL && (
        <RaysErrorBoundary onError={() => setWebglFailed(true)}>
          <Suspense fallback={null}>
            <div
              style={{
                position: 'absolute',
                inset: 0,
                WebkitMaskImage:
                  'linear-gradient(to bottom, rgba(0,0,0,1) 0%, rgba(0,0,0,0.85) 62%, rgba(0,0,0,0) 100%)',
                maskImage:
                  'linear-gradient(to bottom, rgba(0,0,0,1) 0%, rgba(0,0,0,0.85) 62%, rgba(0,0,0,0) 100%)',
              }}
            >
              <LazySideRays
                {...preset}
                origin={origin}
                maxDevicePixelRatio={1.5}
                onUnsupported={() => setWebglFailed(true)}
              />
            </div>
          </Suspense>
        </RaysErrorBoundary>
      )}
    </div>
  );
}
