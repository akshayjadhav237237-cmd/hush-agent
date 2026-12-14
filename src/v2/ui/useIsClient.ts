import { useSyncExternalStore } from 'react';

const subscribe = () => () => {};

/**
 * False while the page is rendered on the server and while the browser hydrates that markup, true afterwards.
 *
 * The landing page is pre-rendered (see tools/prerender.mjs). Anything that depends on the browser (a video, the visitor's
 * motion preference, code that is loaded later) has to render the same thing as the server on the first pass, or React
 * reports a mismatch. Reading this hook is the way to wait until that pass is over.
 */
export function useIsClient(): boolean {
  return useSyncExternalStore(subscribe, () => true, () => false);
}
