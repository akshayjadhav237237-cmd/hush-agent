import React from 'react';
import ReactDOM from 'react-dom/client';
import '@/v2/styles/v2.css';
import App from './App';

const root = document.getElementById('root')!;
const app = (
  <React.StrictMode>
    <App />
  </React.StrictMode>
);

// The built page already holds the first screens as HTML (tools/prerender.mjs), so React takes that markup over.
// Under `vite dev` the container is empty and the page is drawn from scratch.
if (root.hasChildNodes()) {
  ReactDOM.hydrateRoot(root, app);
} else {
  ReactDOM.createRoot(root).render(app);
}
