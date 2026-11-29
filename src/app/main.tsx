import React from 'react';
import ReactDOM from 'react-dom/client';
import '@fontsource-variable/geist/index.css';
import '@fontsource-variable/geist-mono/index.css';
import '@/styles/tokens.css';
import { ControlApp } from './ControlApp';

ReactDOM.createRoot(document.getElementById('root')!).render(
  <React.StrictMode>
    <ControlApp />
  </React.StrictMode>
);
