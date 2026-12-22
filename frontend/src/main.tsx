import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { createBrowserRouter } from 'react-router-dom'
import { App, createClient, routes } from './app'
import './index.css'

createRoot(document.getElementById('root')!).render(<StrictMode><App client={createClient()} router={createBrowserRouter(routes)} /></StrictMode>)
