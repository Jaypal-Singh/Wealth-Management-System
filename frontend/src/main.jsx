import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import './index.css'
import App from './App.jsx'

// Global error logger for debugging runtime crashes
const logErrorToBackend = (error) => {
  const message = error instanceof Error ? error.stack || error.message : String(error);
  
  // 1. Send to backend
  fetch('http://localhost:5000/api/log_error', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ error: message })
  }).catch(err => console.error("Failed to log error to backend:", err));

  // 2. Render visually on screen
  try {
    const errDiv = document.createElement('div');
    errDiv.style.position = 'fixed';
    errDiv.style.top = '0';
    errDiv.style.left = '0';
    errDiv.style.width = '100vw';
    errDiv.style.height = '100vh';
    errDiv.style.backgroundColor = '#1a0000';
    errDiv.style.color = '#ff6666';
    errDiv.style.padding = '20px';
    errDiv.style.fontFamily = 'monospace';
    errDiv.style.zIndex = '999999';
    errDiv.style.overflow = 'auto';
    errDiv.innerHTML = `
      <h1 style="color: #ff3333; margin-bottom: 20px;">🔴 FRONTEND RUNTIME CRASH DETECTED</h1>
      <pre style="white-space: pre-wrap; font-size: 14px; line-height: 1.5;">${message}</pre>
    `;
    document.body.appendChild(errDiv);
  } catch (e) {
    console.error("Failed to render visual error:", e);
  }
};

window.onerror = (message, source, lineno, colno, error) => {
  logErrorToBackend(error || message);
  return false;
};

window.addEventListener('unhandledrejection', (event) => {
  logErrorToBackend(event.reason);
});

createRoot(document.getElementById('root')).render(
  <StrictMode>
    <App />
  </StrictMode>
)
