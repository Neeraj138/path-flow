import { Button } from '@/components/ui/button'
import { Slider } from '@/components/ui/slider'
import { useEffect, useId, useRef, useState } from 'react'
import OSD from 'openseadragon'
import {
  AlertCircle,
  MousePointer2,
  Grid2X2,
  Layers,
  LoaderCircle,
  Minus,
  Plus,
  Scan,
  X,
} from 'lucide-react'
import { active, base, type Job, type Tile } from './api'

function heatColor(t: number) {
  const stops = [
    [15, 91, 109],
    [39, 182, 162],
    [254, 220, 83],
    [248, 70, 60],
  ]
  const i = Math.min(2, Math.floor(t * 3))
  return (
    'rgb(' +
    stops[i].map((v, k) => Math.round(v + (stops[i + 1][k] - v) * (t * 3 - i))).join(',') +
    ')'
  )
}

type Props = { job: Job; jump: { index: number } | null }
export function Viewer({ job, jump }: Props) {
  if (job.status !== 'COMPLETED') {
    return (
      <div className="empty" role="status">
        {active(job) ? <LoaderCircle className="spin" /> : <AlertCircle />}
        <h2>
          {active(job)
            ? 'Analysis in progress'
            : job.status === 'QC_REJECTED'
              ? 'Quality control rejected'
              : 'Analysis failed'}
        </h2>
        <p>
          {job.error_message ||
            job.qc_result?.error ||
            job.qc_result?.reason ||
            (job.status === 'QC_REJECTED' ? job.qc_result?.status : job.job_events.at(-1)?.message)}
        </p>
      </div>
    )
  }
  return <Slide jump={jump} job={job} key={job.id} />
}

function Slide({ job, jump }: Props) {
  const host = useRef<HTMLDivElement>(null)
  const frame = useRef<HTMLDivElement>(null)
  const ruler = useRef<HTMLDivElement>(null)
  const canvas = useRef<HTMLCanvasElement>(null)
  const viewer = useRef<OSD.Viewer | null>(null)
  const [heat, setHeat] = useState(false)
  const [grid, setGrid] = useState(false)
  const [opacity, setOpacity] = useState(40)
  const [selected, setSelected] = useState(-1)
  const [zoom, setZoom] = useState(1)
  const [fullSlide, setFullSlide] = useState(true)
  const mapId = useId()
  const mapHost = useRef<HTMLDivElement>(null)
  const [state, setState] = useState<'loading' | 'ready' | 'error'>('loading')
  const tiles = job.tiles_payload?.tiles
  const mpp = job.tiles_payload?.mpp_x
  const calibrated = mpp != null && Number.isFinite(mpp) && mpp > 0
  const unitsPerPixel = calibrated ? mpp : 1
  const tile = tiles?.[selected]
  const paint = useRef<() => void>(() => {})
  const options = useRef({ heat, grid, opacity, selected, tiles })
  useEffect(() => {
    options.current = { heat, grid, opacity, selected, tiles }
    paint.current()
  }, [heat, grid, opacity, selected, tiles])

  useEffect(() => {
    const el = host.current!,
      layer = canvas.current!
    const ctx = layer.getContext('2d')!
    // OpenSeadragon removes its navigator on destroy, including StrictMode cleanup.
    const navigator = document.createElement('div')
    navigator.id = mapId
    navigator.className = 'slide-map'
    mapHost.current!.replaceChildren(navigator)
    const v = OSD({
      element: el,
      tileSources: base + '/api/jobs/' + job.id + '/slide.dzi',
      showNavigationControl: false,
      showNavigator: true,
      navigatorId: mapId,
      navigatorAutoFade: false,
      navigatorOpacity: 1,
      navigatorBorderColor: 'transparent',
      navigatorDisplayRegionColor: '#e6753e',
      animationTime: 0.45,
      blendTime: 0.1,
      gestureSettingsMouse: { clickToZoom: false, dblClickToZoom: true },
      maxZoomPixelRatio: 5,
      ...{ drawer: 'canvas' },
    })
    viewer.current = v
    let ready = false
    const mapResize = new ResizeObserver(() => {
      if (ready) v.navigator.updateSize()
    })
    mapResize.observe(navigator)
    // Keep the entire slide visible when a responsive layout change resizes the stage.
    let atHome = true
    v.addHandler('resize', () => {
      if (ready && atHome)
        queueMicrotask(() => {
          if (ready) v.viewport.goHome(true)
        })
    })
    function draw() {
      if (!ready) return
      const vp = v.viewport
      const w = el.clientWidth,
        h = el.clientHeight,
        dpr = window.devicePixelRatio || 1
      if (!w || !h) return
      if (layer.width !== Math.round(w * dpr) || layer.height !== Math.round(h * dpr)) {
        layer.width = Math.round(w * dpr)
        layer.height = Math.round(h * dpr)
      }
      ctx.setTransform(layer.width / w, 0, 0, layer.height / h, 0, 0)
      ctx.clearRect(0, 0, w, h)
      // Frame only the visible image, including the viewport edge when zoomed in.
      if (frame.current) {
        const bounds = vp.viewportToViewerElementRectangle(v.world.getItemAt(0).getBounds(true))
        const left = Math.max(0, bounds.x)
        const top = Math.max(0, bounds.y)
        const right = Math.min(w, bounds.x + bounds.width)
        const bottom = Math.min(h, bounds.y + bounds.height)
        setFullSlide(
          bounds.x >= -1 &&
            bounds.y >= -1 &&
            bounds.x + bounds.width <= w + 1 &&
            bounds.y + bounds.height <= h + 1,
        )
        frame.current.hidden = right <= left || bottom <= top
        frame.current.style.inset = `${top}px ${w - right}px ${h - bottom}px ${left}px`
      }
      // Project horizontal level-0 spacing into CSS pixels per µm (or px).
      if (ruler.current) {
        const unit =
          vp.viewportToViewerElementRectangle(vp.imageToViewportRectangle(0, 0, 1, 1)).width /
          unitsPerPixel
        const exponent = Math.pow(10, Math.floor(Math.log10(120 / unit)))
        const pixels = [5, 2, 1].map((k) => k * exponent).find((n) => n * unit <= 120) ?? exponent
        ruler.current.style.width = pixels * unit + 'px'
        ruler.current.textContent = Number(pixels.toPrecision(6)) + (calibrated ? ' µm' : ' px')
      }
      atHome =
        Math.abs(vp.getZoom(true) / vp.getHomeZoom() - 1) < 0.001 &&
        vp.getCenter(true).distanceTo(vp.getHomeBounds().getCenter()) < 0.001
      setZoom(Number((vp.getZoom(true) / vp.getHomeZoom()).toFixed(2)))
      const { tiles, heat, grid, opacity, selected } = options.current
      if (!tiles?.length || (!heat && !grid && selected < 0)) return
      let min = Infinity,
        max = -Infinity
      for (const { attention: a } of tiles) {
        min = Math.min(a, min)
        max = Math.max(a, max)
      }
      const project = (t: Tile) =>
        vp.viewportToViewerElementRectangle(
          vp.imageToViewportRectangle(t.x, t.y, t.width, t.height),
        )
      if (heat || grid)
        for (const t of tiles) {
          const { x, y, width, height } = project(t)
          if (x > w || y > h || x + width < 0 || y + height < 0) continue
          if (heat) {
            // In overlaps the last drawn tile owns the pixel, matching hit testing.
            ctx.clearRect(x, y, width, height)
            ctx.globalAlpha = opacity / 100
            ctx.fillStyle = heatColor(max === min ? 0.5 : (t.attention - min) / (max - min))
            ctx.fillRect(x, y, width, height)
            ctx.globalAlpha = 1
          }
          if (grid) {
            ctx.strokeStyle = '#007966'
            ctx.lineWidth = 1.25
            ctx.strokeRect(x, y, width, height)
          }
        }
      if (tiles[selected]) {
        const r = project(tiles[selected])
        ctx.lineWidth = 5
        ctx.strokeStyle = '#fff'
        ctx.strokeRect(r.x, r.y, r.width, r.height)
        ctx.lineWidth = 2.5
        ctx.strokeStyle = '#ff7c39'
        ctx.strokeRect(r.x, r.y, r.width, r.height)
      }
    }
    paint.current = draw
    v.addHandler('open', () => {
      ready = true
      setState('ready')
      draw()
    })
    v.addHandler('open-failed', () => setState('error'))
    for (const event of ['animation', 'update-viewport', 'resize'] as const)
      v.addHandler(event, draw)
    v.addHandler('canvas-click', (e: OSD.CanvasClickEvent) => {
      if (!ready || !e.quick) return
      const p = v.viewport.viewportToImageCoordinates(v.viewport.pointFromPixel(e.position, true))
      setSelected(
        options.current.tiles?.findLastIndex(
          (t) => p.x >= t.x && p.x < t.x + t.width && p.y >= t.y && p.y < t.y + t.height,
        ) ?? -1,
      )
    })
    window.addEventListener('resize', draw)
    return () => {
      ready = false
      mapResize.disconnect()
      window.removeEventListener('resize', draw)
      paint.current = () => {}
      viewer.current = null
      v.destroy()
      navigator.remove()
    }
  }, [job.id, calibrated, unitsPerPixel, mapId])
  useEffect(() => {
    if (!jump || state !== 'ready') return
    const t = options.current.tiles?.[jump.index]
    const vp = viewer.current?.viewport
    if (!t || !vp) return
    if (matchMedia('(max-width: 850px)').matches) host.current?.scrollIntoView({ block: 'center' })
    setSelected(jump.index)
    vp.fitBounds(
      vp.imageToViewportRectangle(t.x - t.width, t.y - t.height, t.width * 3, t.height * 3),
    )
  }, [jump, state])

  function reset() {
    viewer.current?.viewport.goHome()
    setSelected(-1)
  }
  useEffect(() => {
    function shortcut(e: KeyboardEvent) {
      if (
        e.repeat ||
        e.metaKey ||
        e.ctrlKey ||
        e.altKey ||
        document.querySelector('[role="dialog"],[role="listbox"]') ||
        (e.target instanceof HTMLElement &&
          e.target.closest('input:not([role=switch]),textarea,select,[contenteditable]'))
      )
        return
      if (e.key === '0') reset()
      if (!tiles?.length) return
      if (e.key.toLowerCase() === 'h') setHeat((on) => !on)
      if (e.key.toLowerCase() === 'g') setGrid((on) => !on)
    }
    window.addEventListener('keydown', shortcut)
    return () => window.removeEventListener('keydown', shortcut)
  }, [tiles])
  function zoomBy(factor: number) {
    viewer.current?.viewport.zoomBy(factor)
    viewer.current?.viewport.applyConstraints()
  }
  return (
    <>
      <div
        ref={ruler}
        className="ruler"
        title={calibrated ? mpp + ' µm per horizontal pixel' : 'Level-0 image pixels'}
      />
      <div className="slide-area" data-zoomed={zoom > 1.05}>
        <div className="osd" ref={host} />
        <div className="slide-frame" ref={frame} aria-hidden="true" hidden />
        <canvas className="overlay" ref={canvas} aria-hidden="true" />
        {state !== 'ready' && (
          <div className="empty">
            {state === 'loading' ? 'Opening slide…' : 'Could not open the Deep Zoom slide.'}
          </div>
        )}
        {state === 'ready' && (
          <>
            {tile && (
              <div className="dock inspection" role="status">
                <div className="row">
                  <b>Tile #{selected + 1}</b>
                  <Button
                    variant="ghost"
                    size="sm"
                    aria-label="Clear selection"
                    onClick={() => setSelected(-1)}
                  >
                    <X />
                  </Button>
                </div>
                <span>
                  Level 0 · ({tile.x}, {tile.y})
                </span>
                <span>Attention · {tile.attention}</span>
              </div>
            )}
          </>
        )}
      </div>
      <div
        role="group"
        className="view-controls"
        aria-label="Slide controls"
        style={{ visibility: state === 'ready' ? 'visible' : 'hidden' }}
      >
        <div className="map-wrap" data-zoomed={!fullSlide}>
          <div className="map-heading">
            <strong>Overview</strong>
            <span>{fullSlide ? 'Full slide' : 'Drag to pan'}</span>
          </div>
          <div className="map-host" ref={mapHost} title="Click or drag to move around the slide" />
        </div>
        <div className="navigation">
          <div className="zoom">
            <Button
              variant="ghost"
              size="icon"
              title="Zoom out"
              aria-label="Zoom out"
              onClick={() => zoomBy(1 / 1.4)}
            >
              <Minus />
            </Button>
            <span aria-label="Zoom relative to full slide">{zoom.toFixed(2)}×</span>
            <Button
              variant="ghost"
              size="icon"
              title="Zoom in"
              aria-label="Zoom in"
              onClick={() => zoomBy(1.4)}
            >
              <Plus />
            </Button>
          </div>
          <Button variant="outline" onClick={reset} aria-keyshortcuts="0">
            <Scan />
            Reset view
          </Button>
        </div>
        <div className="layers">
          <label>
            <Layers />
            Heatmap
            <input
              type="checkbox"
              role="switch"
              aria-keyshortcuts="H"
              disabled={!tiles?.length}
              checked={heat}
              onChange={(e) => setHeat(e.target.checked)}
            />
          </label>
          <label>
            <Grid2X2 />
            Tile grid
            <input
              type="checkbox"
              role="switch"
              aria-keyshortcuts="G"
              disabled={!tiles?.length}
              checked={grid}
              onChange={(e) => setGrid(e.target.checked)}
            />
          </label>
        </div>
        {heat && (
          <div className="heatsettings">
            <div className="legend">
              Low
              <i />
              High
            </div>
            <div className="row">
              Opacity <span>{opacity}%</span>
            </div>
            <Slider
              aria-label="Heatmap opacity"
              value={[opacity]}
              onValueChange={(v) => setOpacity(v[0])}
            />
          </div>
        )}
      </div>
      <div className="viewer-bottom">
        <span>
          <MousePointer2 />
          {tiles?.length ? 'Click a tile to inspect' : 'No tiles available'}
        </span>
      </div>
    </>
  )
}
