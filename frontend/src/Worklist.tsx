import { useEffect, useState } from 'react'
import { Command } from 'cmdk'
import {
  ChevronDown,
  FileClock,
  FileX2,
  Search,
  RefreshCw,
  PanelLeftClose,
  Plus,
  Maximize2,
  Sun,
  Moon,
  CornerDownLeft,
} from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Dialog, DialogTitle, DialogDescription, DialogContent } from '@/components/ui/dialog'
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from '@/components/ui/collapsible'
import { active, base, backends, isPartial, time, type Job } from './api'

export const nameOf = (j: Job) =>
  j.patient_metadata?.case_id || j.slide_filename.replace(/\.svs$/i, '')
const label = (j: Job) =>
  j.status === 'QC'
    ? 'QC'
    : j.status === 'QC_REJECTED'
      ? 'QC rejected'
      : j.status[0] + j.status.slice(1).toLowerCase()
export function Status({ job: j }: { job: Job }) {
  const partial = isPartial(j)
  return (
    <span title={label(j)} className={'status ' + (partial ? 'warning' : j.status)}>
      {partial ? 'Partial scan' : label(j)}
    </span>
  )
}
const hasWarning = (j: Job) =>
  j.qc_result?.status === 'PASS_WITH_WARNINGS' || !!j.qc_result?.warnings?.length
const filters = [
  { name: 'All', accepts: () => true },
  { name: 'Active', accepts: active },
  { name: 'Ready', accepts: (j: Job) => j.status === 'COMPLETED' },
  {
    name: 'Issues',
    accepts: (j: Job) =>
      j.status === 'QC_REJECTED' || j.status === 'FAILED' || isPartial(j) || hasWarning(j),
  },
]
const groups = ['Processing', 'Completed', 'QC rejected', 'Failed']
function group(j: Job) {
  return active(j) ? 0 : j.status === 'COMPLETED' ? 1 : j.status === 'QC_REJECTED' ? 2 : 3
}
export function matches(j: Job, query: string) {
  return [
    j.slide_filename,
    j.id,
    j.patient_metadata?.case_id,
    j.patient_metadata?.patient_id,
    j.status,
    j.backend,
  ]
    .join(' ')
    .toLowerCase()
    .includes(query.trim().toLowerCase())
}
type ListProps = { jobs: Job[]; select: (id: string) => void; selected: string }
export function Worklist({
  dev,
  jobs,
  selected,
  select,
  refresh,
  close,
  error,
}: ListProps & { dev: boolean; refresh: () => void; close: () => void; error: string }) {
  const [query, setQuery] = useState('')
  const [filter, setFilter] = useState(0)
  const [hidden, hide] = useState<number[]>([])
  useEffect(() => {
    const chosen = jobs.find((j) => j.id === selected)
    if (chosen && !matches(chosen, query)) setQuery('')
    if (chosen && !filters[filter].accepts(chosen)) setFilter(0)
    if (chosen) hide((items) => items.filter((i) => i !== group(chosen)))
  }, [selected])
  const results = jobs.filter((j) => matches(j, query) && filters[filter].accepts(j))
  return (
    <aside className="queue">
      <div className="queue-top">
        <div className="row">
          <h2>
            Slide tray <small>{jobs.length}</small>
          </h2>
          <Button variant="ghost" size="icon-sm" title="Refresh queue" onClick={refresh}>
            <RefreshCw />
          </Button>
          <Button variant="ghost" size="icon-sm" title="Close slide tray" onClick={close}>
            <PanelLeftClose />
          </Button>
        </div>
        <div className="search">
          <Search />
          <input
            type="search"
            placeholder="Find a case…"
            aria-label="Search cases"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
          />
        </div>
        <div className="filters" role="group" aria-label="Filter slides">
          {filters.map(({ name }, i) => (
            <button key={name} aria-pressed={i === filter} onClick={() => setFilter(i)}>
              {name}
            </button>
          ))}
        </div>
      </div>
      <div className="scroll cases">
        {error && <p role="alert">{error}</p>}
        {groups.map((name, i) => {
          const rows = results.filter((j) => group(j) === i)
          if (!rows.length) return null
          return (
            <Collapsible
              key={name}
              open={!!query || !hidden.includes(i)}
              onOpenChange={(open) => hide(open ? hidden.filter((k) => k !== i) : [...hidden, i])}
            >
              <CollapsibleTrigger className="group-title">
                <ChevronDown />
                {name}
                <span>{rows.length}</span>
              </CollapsibleTrigger>
              <CollapsibleContent>
                {rows.map((j) => (
                  <button
                    key={j.id}
                    className="case"
                    aria-current={selected === j.id}
                    onClick={() => select(j.id)}
                  >
                    <div className="thumb">
                      {group(j) === 1 ? (
                        <img
                          loading="lazy"
                          src={base + '/api/jobs/' + j.id + '/slide_files/7/0_0.jpeg'}
                          alt=""
                        />
                      ) : active(j) ? (
                        <FileClock />
                      ) : (
                        <FileX2 />
                      )}
                    </div>
                    <div className="min-w-0 grow">
                      <b title={j.slide_filename}>{nameOf(j)}</b>
                      {!dev && j.patient_metadata?.case_id && (
                        <div className="sub truncate" title={j.slide_filename}>
                          {j.slide_filename}
                        </div>
                      )}
                      <div className="sub" title={new Date(j.created_at).toLocaleString()}>
                        {dev ? backends[j.backend] : new Date(j.created_at).toLocaleDateString()}{' '}
                        <span>·</span> {time(j.created_at)}
                      </div>
                      <div className="row">
                        {j.status === 'COMPLETED' && hasWarning(j) && !isPartial(j) ? (
                          <span className="status warning">QC warning</span>
                        ) : (
                          <Status job={j} />
                        )}
                        <strong>{j.risk_score?.toFixed(3) ?? '—'}</strong>
                      </div>
                    </div>
                  </button>
                ))}
              </CollapsibleContent>
            </Collapsible>
          )
        })}
        {!results.length && !error && (
          <div className="no-slides" role="status">
            <p>
              {query
                ? 'No matching slides'
                : [
                    'No slides yet',
                    'No analyses in progress',
                    'No completed slides',
                    'No issues found',
                  ][filter]}
            </p>
            {(query || filter !== 0) && (
              <button
                onClick={() => {
                  setQuery('')
                  setFilter(0)
                }}
              >
                Show all slides
              </button>
            )}
          </div>
        )}
      </div>
    </aside>
  )
}

export function Finder({
  jobs,
  select,
  selected,
  close,
  create,
  focus,
  theme,
  dark,
}: ListProps & {
  close: () => void
  create: () => void
  focus: () => void
  theme: () => void
  dark: boolean
}) {
  return (
    <Dialog open onOpenChange={(v) => !v && close()}>
      <DialogContent className="finder">
        <DialogTitle className="sr-only">Find slides and actions</DialogTitle>
        <DialogDescription className="sr-only">
          Use the arrow keys to choose a result and Enter to open it.
        </DialogDescription>
        <Command>
          <div className="find-input">
            <Search />
            <Command.Input autoFocus placeholder="Search slides or actions…" />
          </div>
          <Command.List>
            <Command.Empty>No matches</Command.Empty>
            <Command.Group heading="Workspace">
              <Command.Item onSelect={create}>
                <Plus />
                New analysis
              </Command.Item>
              {selected && (
                <Command.Item onSelect={focus}>
                  <Maximize2 />
                  Toggle focus mode
                </Command.Item>
              )}
              <Command.Item onSelect={theme}>
                {dark ? <Sun /> : <Moon />}Switch to {dark ? 'light' : 'dark'} mode
              </Command.Item>
            </Command.Group>
            <Command.Group heading="Slides">
              {jobs.map((j) => (
                <Command.Item
                  key={j.id}
                  value={[
                    j.id,
                    nameOf(j),
                    j.slide_filename,
                    j.patient_metadata?.patient_id,
                    j.backend,
                    j.status,
                  ].join(' ')}
                  onSelect={() => select(j.id)}
                >
                  <b>{nameOf(j)}</b>
                  <span>{time(j.created_at)}</span>
                  <Status job={j} />
                </Command.Item>
              ))}
            </Command.Group>
          </Command.List>
          <footer>
            ↑ ↓ Navigate <CornerDownLeft /> Open
          </footer>
        </Command>
      </DialogContent>
    </Dialog>
  )
}
