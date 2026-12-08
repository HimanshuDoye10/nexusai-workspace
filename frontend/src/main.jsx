import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import './index.css'
import App from './App.jsx'

// Feed the cursor position to the glass surfaces for their hover light.
const GLASS =
  '.card, .stat-tile, .kpi-card, .hero-banner, .agent-card, .prompt-card, .dept-card, .inbox-card, .doc-card, .result-card, .pending-card'

document.addEventListener('pointermove', (event) => {
  for (let el = event.target.closest?.(GLASS); el; el = el.parentElement?.closest(GLASS)) {
    const box = el.getBoundingClientRect()
    el.style.setProperty('--mx', `${event.clientX - box.left}px`)
    el.style.setProperty('--my', `${event.clientY - box.top}px`)
  }
})

document.addEventListener('pointerout', (event) => {
  const el = event.target.closest?.(GLASS)
  if (el && !el.contains(event.relatedTarget)) el.style.removeProperty('--mx')
})

createRoot(document.getElementById('root')).render(
  <StrictMode>
    <App />
  </StrictMode>,
)
