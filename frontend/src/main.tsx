// SPDX-License-Identifier: Apache-2.0
import React from 'react'
import ReactDOM from 'react-dom/client'
import App from './App'
import { startUrlSync } from './state/urlSync'
import './index.css'

const stopUrlSync = startUrlSync()

if (import.meta.hot) {
  import.meta.hot.dispose(stopUrlSync)
}

ReactDOM.createRoot(document.getElementById('root')!).render(
  <React.StrictMode>
    <App />
  </React.StrictMode>,
)
