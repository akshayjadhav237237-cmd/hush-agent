import React from 'react';
import ReactDOM from 'react-dom/client';
import './app.css';
import { ControlApp } from './ControlApp';
import { ErrorBoundary } from './ErrorBoundary';
import { installMock } from './mock';
import { initTheme } from './theme';

initTheme();

/**
 * Use the simulated backend when the page is hosted statically (e.g. GitHub Pages, for judges),
 * or when opened with ?demo=1. On localhost the real control server is expected.
 */
async function boot(): Promise<void> {
  const local = ['localhost', '127.0.0.1', '[::1]', ''].includes(location.hostname);
  const forced = new URLSearchParams(location.search).has('demo');
  if (forced) {
    installMock();
  } else if (!local) {
    try {
      const r = await fetch('/api/status');
      const isServer = (r.ok || r.status === 401) && (r.headers.get('content-type') ?? '').includes('json');
      if (!isServer) installMock();
    } catch {
      installMock();
    }
  }
  ReactDOM.createRoot(document.getElementById('root')!).render(
    <React.StrictMode>
      <ErrorBoundary>
        <ControlApp />
      </ErrorBoundary>
    </React.StrictMode>
  );
}

void boot();
