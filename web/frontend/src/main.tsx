import React from 'react';
import ReactDOM from 'react-dom/client';
import { ApprovalScreen } from './Account';
import { App } from './App';
import './styles.css';

// Fragments stay out of request logs. Opening the email alone never activates an account.
const token = window.location.hash.match(/^#approve=([A-Za-z0-9_-]{43})$/)?.[1];
if (token) window.history.replaceState(null, '', '/');

ReactDOM.createRoot(document.getElementById('root')!).render(
  <React.StrictMode>{token ? <ApprovalScreen token={token} /> : <App />}</React.StrictMode>,
);
