import { useEffect, useState } from 'react';

function readBool(query) {
  if (typeof window === 'undefined' || !window.matchMedia) return false;
  return window.matchMedia(query).matches;
}

function detectLowPower() {
  if (typeof navigator === 'undefined') return false;
  const cores = typeof navigator.hardwareConcurrency === 'number' ? navigator.hardwareConcurrency : 4;
  const mem = typeof navigator.deviceMemory === 'number' ? navigator.deviceMemory : 4;
  const saveData = Boolean(navigator.connection && navigator.connection.saveData);
  return cores <= 2 || mem <= 2 || saveData;
}

export function useVisualPrefs() {
  const [reducedMotion, setReducedMotion] = useState(() => readBool('(prefers-reduced-motion: reduce)'));
  const [isPhone, setIsPhone] = useState(() => readBool('(max-width: 639px)'));
  const [isCoarsePointer, setIsCoarsePointer] = useState(() => readBool('(pointer: coarse)'));
  const [isLowPower] = useState(() => detectLowPower());

  useEffect(() => {
    if (typeof window === 'undefined' || !window.matchMedia) return undefined;
    const mqReduce = window.matchMedia('(prefers-reduced-motion: reduce)');
    const mqPhone = window.matchMedia('(max-width: 639px)');
    const mqCoarse = window.matchMedia('(pointer: coarse)');

    const syncReduce = (e) => setReducedMotion(e.matches);
    const syncPhone = (e) => setIsPhone(e.matches);
    const syncCoarse = (e) => setIsCoarsePointer(e.matches);

    mqReduce.addEventListener('change', syncReduce);
    mqPhone.addEventListener('change', syncPhone);
    mqCoarse.addEventListener('change', syncCoarse);
    return () => {
      mqReduce.removeEventListener('change', syncReduce);
      mqPhone.removeEventListener('change', syncPhone);
      mqCoarse.removeEventListener('change', syncCoarse);
    };
  }, []);

  const disableHeavyEffects = reducedMotion || isLowPower || isPhone;
  const allowMotion = !reducedMotion;

  return {
    reducedMotion,
    isPhone,
    isCoarsePointer,
    isLowPower,
    disableHeavyEffects,
    allowMotion,
  };
}
