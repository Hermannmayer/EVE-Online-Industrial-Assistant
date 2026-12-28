/**
 * Gate an incrementing SSE event counter behind page visibility so hidden Keep-Alive pages
 * stay idle in the background and catch up with one refresh when reactivated.
 */

import { useEffect, useState } from "react";

/**
 * Pass through `signal` while `active` is true; freeze while false and emit the latest value on reactivation.
 */
export function useActiveSignal(signal: number, active: boolean): number {
  const [effectiveSignal, setEffectiveSignal] = useState(signal);

  useEffect(() => {
    if (!active) return;
    setEffectiveSignal((prev) => (prev === signal ? prev : signal));
  }, [active, signal]);

  return active ? signal : effectiveSignal;
}
