import React from 'react';
import { renderToString } from 'react-dom/server';
import App from './App';

/** The landing page as HTML, for tools/prerender.mjs to put inside <div id="root">. Never loaded by the browser. */
export function render(): string {
  return renderToString(
    <React.StrictMode>
      <App />
    </React.StrictMode>,
  );
}
