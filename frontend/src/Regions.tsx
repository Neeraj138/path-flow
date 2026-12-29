import { useMemo, useState } from 'react'
import { ChevronLeft, ChevronRight } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { base, type Job, type Tile } from './api'
import { ArrowUpRight } from 'lucide-react'

// Assemble an exact source crop from the full-resolution DZI level.
// Interior Deep Zoom JPEGs include one extra pixel on each adjoining edge.
function Crop({ job, tile: t }: { job: Job; tile: Tile }) {
  const [w, h] = job.tiles_payload!.dimensions
  const level = Math.ceil(Math.log2(Math.max(w, h)))
  const pieces = []
  const size = 254
  for (let x = Math.floor(t.x / size); x * size < t.x + t.width; x++)
    for (let y = Math.floor(t.y / size); y * size < t.y + t.height; y++) {
      const left = x * size - Number(x > 0),
        top = y * size - Number(y > 0)
      pieces.push(
        <image
          key={x + '-' + y}
          x={left}
          y={top}
          width={Math.min(w, (x + 1) * size + 1) - left}
          height={Math.min(h, (y + 1) * size + 1) - top}
          href={
            base + '/api/jobs/' + job.id + '/slide_files/' + level + '/' + x + '_' + y + '.jpeg'
          }
        />,
      )
    }
  return (
    <svg viewBox={[t.x, t.y, t.width, t.height].join(' ')} aria-hidden="true">
      {pieces}
    </svg>
  )
}

export function Regions({ job, jump }: { job: Job; jump: (i: number) => void }) {
  const [order, setOrder] = useState('id')
  const [page, setPage] = useState(0)
  const [selected, choose] = useState(-1)
  const all = useMemo(() => {
    const list = job.tiles_payload?.tiles.map((tile, i) => ({ tile, i })) ?? []
    if (order === 'attention') list.sort((a, b) => b.tile.attention - a.tile.attention)
    return list
  }, [job.tiles_payload, order])
  const size = 12
  const start = page * size
  if (!all.length) return <section>Tiles will appear after analysis.</section>
  return (
    <section className="regions">
      <div className="row">
        <h3>{all.length} tiles</h3>
        <select
          aria-label="Tile order"
          value={order}
          onChange={(e) => {
            setOrder(e.target.value)
            setPage(0)
          }}
        >
          <option value="attention">Highest attention</option>
          <option value="id">Tile number</option>
        </select>
      </div>
      <p>
        Choose a tile to locate it on the slide. Weights reflect demo attention, including sparse
        margins.
      </p>
      <div className="crops">
        {all.slice(start, start + size).map(({ tile, i }) => (
          <button
            key={i}
            aria-pressed={i === selected}
            onClick={() => {
              choose(i)
              jump(i)
            }}
            title={'Inspect tile #' + (i + 1) + ' · ' + tile.attention}
          >
            <Crop job={job} tile={tile} />
            <span>
              #{i + 1}
              <ArrowUpRight />
            </span>
            <small>{(tile.attention * 100).toFixed(2)}%</small>
          </button>
        ))}
      </div>
      <div className="row pages">
        <span>
          {start + 1}–{Math.min(start + size, all.length)} of {all.length}
        </span>
        <Button
          variant="outline"
          size="icon-sm"
          title="Previous tiles"
          disabled={!page}
          onClick={() => setPage(page - 1)}
        >
          <ChevronLeft />
        </Button>
        <Button
          variant="outline"
          size="icon-sm"
          title="Next tiles"
          disabled={start + size >= all.length}
          onClick={() => setPage(page + 1)}
        >
          <ChevronRight />
        </Button>
      </div>
    </section>
  )
}
