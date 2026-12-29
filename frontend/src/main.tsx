import { lazy, Suspense, StrictMode, useEffect, useState } from 'react'
import { createRoot } from 'react-dom/client'
import {
  Sun,
  Moon,
  Plus,
  Search,
  PanelLeftOpen,
  Maximize2,
  Minimize2,
  Keyboard,
  ChevronRight,
} from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Tooltip, TooltipContent, TooltipTrigger, TooltipProvider } from '@/components/ui/tooltip'
import { Popover, PopoverTrigger, PopoverContent } from '@/components/ui/popover'
import { Worklist, Finder, Status } from './Worklist'
import './theme.css'
import { active, api, backends, base, type RuntimeConfig, type Job } from './api'
import { Analysis } from './Analysis'
import { Report } from './Report'
const Viewer = lazy(() => import('./Viewer').then(({ Viewer }) => ({ default: Viewer })))
import './style.css'

function App() {
  const [dark, setDark] = useState(() => document.documentElement.classList.contains('dark'))
  const [focus, setFocus] = useState(false)
  useEffect(() => {
    document.documentElement.classList.toggle('dark', dark)
  }, [dark])
  useEffect(() => {
    const exit = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setFocus(false)
    }
    window.addEventListener('keydown', exit)
    return () => window.removeEventListener('keydown', exit)
  }, [])
  const [jump, setJump] = useState<{ id: string; index: number } | null>(null)
  const [jobs, setJobs] = useState<Job[]>([])
  const [selected, setSelected] = useState('')
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(true)
  const [revision, refresh] = useState(0)
  const [modal, setModal] = useState(false)
  const [config, setConfig] = useState<RuntimeConfig | null>(null)
  const dev =
    config?.dev_mode === true || (import.meta.env.DEV && import.meta.env.VITE_DEV_MODE === 'true')
  useEffect(() => {
    let controller: AbortController | undefined
    async function loadConfig() {
      controller?.abort()
      controller = new AbortController()
      const { signal } = controller
      try {
        const res = await fetch(base + '/api/config', { signal, cache: 'no-store' })
        if (!res.ok) throw new Error('Configuration unavailable')
        const data: RuntimeConfig = await res.json()
        if (!signal.aborted) setConfig(data)
      } catch {
        if (!signal.aborted) setConfig(null)
      }
    }
    loadConfig()
    window.addEventListener('focus', loadConfig)
    return () => {
      controller?.abort()
      window.removeEventListener('focus', loadConfig)
    }
  }, [modal])
  const [finder, setFinder] = useState(false)
  const [tray, setTray] = useState(() => !matchMedia('(max-width:1080px)').matches)
  useEffect(() => {
    const narrow = matchMedia('(max-width:1080px)')
    const resize = () => setTray(!narrow.matches)
    narrow.addEventListener('change', resize)
    return () => narrow.removeEventListener('change', resize)
  }, [])
  function theme() {
    localStorage.setItem('pathflow-theme', dark ? 'light' : 'dark')
    setDark(!dark)
  }
  function select(id: string) {
    setSelected(id)
    setJump(null)
    setFinder(false)
    if (matchMedia('(max-width:1080px)').matches) setTray(false)
  }
  useEffect(() => {
    const key = (e: KeyboardEvent) => {
      if (e.key.toLowerCase() === 'k' && (e.metaKey || e.ctrlKey)) {
        e.preventDefault()
        if (!document.querySelector('[role=dialog]')) setFinder(true)
      }
      if (e.key === 'Escape' && matchMedia('(max-width:1080px)').matches) setTray(false)
    }
    window.addEventListener('keydown', key)
    return () => window.removeEventListener('keydown', key)
  }, [])
  useEffect(() => {
    const controller = new AbortController()
    let timer: number
    async function load() {
      try {
        const list = await api<Job[]>('', { signal: controller.signal })
        if (controller.signal.aborted) return
        setJobs(list)
        setSelected((id) =>
          list.some((j) => j.id === id)
            ? id
            : ((list.find((j) => j.status === 'COMPLETED') ?? list[0])?.id ?? ''),
        )
        setError('')
        if (list.some(active)) timer = window.setTimeout(load, 1500)
      } catch (err) {
        if (controller.signal.aborted) return
        setError(String(err))
        timer = window.setTimeout(load, 3000)
      } finally {
        if (!controller.signal.aborted) setLoading(false)
      }
    }
    load()
    return () => {
      controller.abort()
      clearTimeout(timer)
    }
  }, [revision])
  useEffect(() => {
    const navigate = (event: KeyboardEvent) => {
      if (
        event.altKey ||
        event.metaKey ||
        event.ctrlKey ||
        event.shiftKey ||
        document.querySelector('[role=dialog],[role=listbox]') ||
        (event.target instanceof HTMLElement &&
          event.target.closest('input,select,textarea,[contenteditable]'))
      )
        return
      const direction = event.key === 'j' ? 1 : event.key === 'k' ? -1 : 0
      if (!direction) return
      const rows = Array.from(document.querySelectorAll<HTMLButtonElement>('.case'))
      const currentIndex = rows.findIndex((row) => row.getAttribute('aria-current') === 'true')
      rows[currentIndex < 0 ? 0 : currentIndex + direction]?.click()
    }
    window.addEventListener('keydown', navigate)
    return () => window.removeEventListener('keydown', navigate)
  }, [])
  const current = jobs.find((j) => j.id === selected)
  useEffect(() => {
    document.querySelector('.case[aria-current=true]')?.scrollIntoView({ block: 'nearest' })
  }, [selected, tray, focus])
  return (
    <TooltipProvider delayDuration={300}>
      <header>
        <div className="logo">
          <svg viewBox="0 0 32 32" width="32" height="32" aria-hidden="true">
            <rect width="32" height="32" rx="9" fill="#10685b" />
            <g transform="rotate(32 16 16)" fill="none" strokeWidth="3.6" strokeLinecap="round">
              <path d="M8 16v8M14 9v17M20 6v13" stroke="#fff" />
              <path d="M26 9v4" stroke="#a3f0bc" />
            </g>
          </svg>
          PathFlow
        </div>
        {dev && <span className="dev-pill">DEV</span>}
        <button
          className="launcher"
          onClick={() => setFinder(true)}
          aria-label="Open command palette"
        >
          <Search />
          <span>Search slides or actions</span>
          <kbd>{navigator.platform.includes('Mac') ? '⌘' : 'Ctrl'} K</kbd>
        </button>
        <span className={'online ' + (error ? 'offline' : '')}>
          <i />
          {error ? 'Offline' : loading ? 'Connecting' : 'Connected'}
        </span>
        <Popover>
          <PopoverTrigger asChild>
            <Button variant="ghost" size="icon-sm" title="Keyboard shortcuts">
              <Keyboard />
            </Button>
          </PopoverTrigger>
          <PopoverContent align="end" className="keys">
            <h3>Keyboard shortcuts</h3>
            {[
              ['Search', 'Ctrl / ⌘ K'],
              ['Next / previous in tray', 'J / K'],
              ['Heatmap', 'H'],
              ['Tile grid', 'G'],
              ['Reset view', '0'],
              ['Exit focus', 'Esc'],
            ].map(([k, v]) => (
              <div className="row" key={k}>
                {k}
                <kbd>{v}</kbd>
              </div>
            ))}
          </PopoverContent>
        </Popover>
        <Button
          variant="ghost"
          size="icon-sm"
          title={dark ? 'Switch to light mode' : 'Switch to dark mode'}
          onClick={theme}
        >
          {dark ? <Sun /> : <Moon />}
        </Button>
        <Button className="new" onClick={() => setModal(true)}>
          <Plus />
          New analysis
        </Button>
      </header>
      <main className={focus && current ? 'focused' : tray ? 'with-tray' : ''}>
        {tray && !focus && (
          <>
            <button aria-label="Dismiss tray" className="scrim" onClick={() => setTray(false)} />
            <Worklist
              dev={dev}
              jobs={jobs}
              select={select}
              selected={selected}
              error={error}
              close={() => setTray(false)}
              refresh={() => refresh((r) => r + 1)}
            />
          </>
        )}
        <div className="stage">
          <div className="slide-title">
            {!tray && !focus && (
              <Button
                variant="ghost"
                size="icon-sm"
                title="Open slide tray"
                onClick={() => setTray(true)}
              >
                <PanelLeftOpen />
              </Button>
            )}
            {current && (
              <>
                <div className="identity">
                  <div className="row">
                    <b title={current.id}>
                      {current.patient_metadata?.case_id ||
                        (dev ? current.id.slice(0, 8) : 'Slide')}
                    </b>
                    <ChevronRight />
                    <span title={current.slide_filename}>{current.slide_filename}</span>
                  </div>
                  <div className="summary">
                    {dev ? (
                      <>
                        {current.tiles_payload?.dimensions.join(' × ')}
                        {current.tiles_payload ? ' px  ·  ' : ''}
                        {current.tile_count} tiles · {backends[current.backend]}
                      </>
                    ) : (
                      new Date(current.created_at).toLocaleString()
                    )}
                  </div>
                </div>
                <Status job={current} />
                <Tooltip>
                  <TooltipTrigger asChild>
                    <Button
                      variant="ghost"
                      size="icon-sm"
                      title={focus ? 'Exit focus mode' : 'Focus mode'}
                      onClick={() => setFocus(!focus)}
                    >
                      {focus ? <Minimize2 /> : <Maximize2 />}
                    </Button>
                  </TooltipTrigger>
                  <TooltipContent>{focus ? 'Exit focus (Esc)' : 'Hide side panels'}</TooltipContent>
                </Tooltip>
              </>
            )}
          </div>
          <div className="lightbox">
            {current ? (
              <Suspense fallback={<div className="empty">Opening viewer…</div>}>
                <Viewer job={current} jump={jump?.id === current.id ? jump : null} />
              </Suspense>
            ) : (
              <div className="empty">
                {loading
                  ? 'Loading slides…'
                  : error
                    ? 'Unable to reach the API'
                    : 'Start a new analysis to view a slide'}
              </div>
            )}
          </div>
        </div>
        {current && !focus && (
          <Report
            dev={dev}
            key={current.id}
            job={current}
            jump={(index) => setJump({ id: current.id, index })}
          />
        )}
      </main>
      {finder && (
        <Finder
          jobs={jobs}
          selected={selected}
          select={select}
          close={() => setFinder(false)}
          create={() => {
            setFinder(false)
            setModal(true)
          }}
          focus={() => {
            setFinder(false)
            setFocus(!focus)
          }}
          dark={dark}
          theme={() => {
            setFinder(false)
            theme()
          }}
        />
      )}
      {modal && (
        <Analysis
          dev={dev}
          config={config}
          close={() => setModal(false)}
          created={(id) => {
            setModal(false)
            select(id)
            refresh((r) => r + 1)
          }}
        />
      )}
    </TooltipProvider>
  )
}
createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <App />
  </StrictMode>,
)
