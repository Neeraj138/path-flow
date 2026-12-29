import { TriangleAlert, ChevronDown } from 'lucide-react'
import { Regions } from './Regions'
import { Tabs, TabsList, TabsTrigger, TabsContent } from '@/components/ui/tabs'
import { useState } from 'react'
import { Copy, Info } from 'lucide-react'
import { time, isPartial, type Job } from './api'

function seconds(n?: number) {
  if (n === undefined) return '—'
  if (n > 0 && n < 0.001) return (n * 1e6).toFixed(1) + ' µs'
  if (n < 0.1) return (n * 1e3).toFixed(1) + ' ms'
  return n.toFixed(2) + ' s'
}
const stages = [
  ['QC', 'qc_s'],
  ['Tiling', 'tiling_s'],
  ['Model load', 'model_load_s'],
  ['Embedding', 'embedding_s'],
  ['Aggregation', 'aggregation_s'],
] as const

function Audit({ job: j }: { job: Job }) {
  const [feedback, setFeedback] = useState('')
  const hash = j.slide_sha256
  return (
    <>
      <section>
        <h3>Provenance</h3>
        <dl>
          <dt>Slide SHA-256</dt>
          <dd>
            {hash ? (
              <button
                className="copy"
                title={hash}
                onClick={async () => {
                  try {
                    await navigator.clipboard.writeText(hash)
                    setFeedback('Copied')
                  } catch {
                    setFeedback(hash)
                  }
                }}
              >
                {hash.slice(0, 9)}…{hash.slice(-6)} <Copy />
              </button>
            ) : (
              '—'
            )}
          </dd>
          {feedback && <dd className="feedback">{feedback}</dd>}
          <dt>Backend</dt>
          <dd>{j.backend}</dd>
          <dt>Model version</dt>
          <dd>{j.model_version}</dd>
          <dt>Attempt</dt>
          <dd>{j.attempt}</dd>
          <dt>Job ID</dt>
          <dd>{j.id}</dd>
        </dl>
      </section>
      <section>
        <h3>Audit trail</h3>
        <ol>
          {j.job_events.map((e) => (
            <li key={e.id}>
              <div className="row">
                <b>{e.status}</b>
                <time title={new Date(e.created_at).toLocaleString()}>{time(e.created_at)}</time>
              </div>
              <p>{e.message}</p>
              {typeof e.metadata.model_cache_hit === 'boolean' && j.backend !== 'modal_gpu' && (
                <small>{e.metadata.model_cache_hit ? 'Warm cache' : 'Cold load'}</small>
              )}
            </li>
          ))}
        </ol>
      </section>
    </>
  )
}

function Gauge({ score }: { score: number | null }) {
  return (
    <div
      className="gauge"
      role="meter"
      aria-label="Risk score"
      aria-valuemin={0}
      aria-valuemax={1}
      aria-valuenow={score ?? undefined}
      title={String(score ?? '')}
    >
      <svg viewBox="0 0 250 140" aria-hidden="true">
        {Array.from({ length: 61 }, (_, i) => (
          <path
            key={i}
            d={'M 125 11 V ' + (i % 10 === 0 ? 31 : 25)}
            strokeWidth={3.2}
            strokeLinecap="round"
            stroke={score !== null && i < Math.round(score * 61) ? 'var(--accent)' : 'var(--line)'}
            transform={'rotate(' + (i * 3 - 90) + ' 125 125)'}
          />
        ))}
      </svg>
      <span>0.00</span>
      <div>
        <strong>{score?.toFixed(3) ?? '—'}</strong>Risk score
      </div>
      <span>1.00</span>
    </div>
  )
}

export function Report({
  dev,
  job: j,
  jump,
}: {
  dev: boolean
  job: Job
  jump: (i: number) => void
}) {
  const p = j.patient_metadata,
    q = j.qc_result,
    score = j.risk_score
  const payload = j.tiles_payload
  const qcStatus = q?.status.toUpperCase()
  const fold = q?.fold_fraction == null ? '—' : (100 * q.fold_fraction).toFixed(2) + '%'
  const flags = q?.warnings ?? []
  const folded = flags.includes('folded_tissue')
  const stainFlag = flags.includes('pale_stain') || flags.includes('over_stained')
  const partial = isPartial(j)
  const max = Math.max(0.000001, ...stages.map(([, k]) => j.timings[k] ?? 0))
  const hit = j.job_events.findLast((e) => e.status === 'AGGREGATING')?.metadata.model_cache_hit
  const timing = (
    <section>
      <h3>
        Stage timing <small>{seconds(j.timings.total_s)}</small>
      </h3>
      {stages.map(([name, k]) => (
        <div className="timing" key={k}>
          <span>{name}</span>
          <div>
            <i
              style={{
                width: (100 * (j.timings[k] ?? 0)) / max + '%',
                minWidth: j.timings[k] ? 2 : 0,
              }}
            />
          </div>
          <strong>{seconds(j.timings[k])}</strong>
        </div>
      ))}
      {typeof hit === 'boolean' && j.backend !== 'modal_gpu' && (
        <p className="cache">
          {hit ? 'Warm cache · model reused' : 'Cold load · model initialized'}
        </p>
      )}
    </section>
  )
  const measurements = (
    <>
      {' '}
      <dt>Laplacian variance</dt>
      <dd>{q?.laplacian_variance?.toFixed(2) ?? '—'}</dd>
      {payload?.mpp_x != null && (
        <>
          <dt>µm/px (X × Y)</dt>
          <dd>
            {payload.mpp_x} × {payload.mpp_y ?? '—'}
          </dd>
        </>
      )}
    </>
  )
  return (
    <aside className="report">
      <Tabs defaultValue="report" className="min-h-0 gap-0">
        <TabsList className="report-tabs" variant="line">
          <TabsTrigger value="report">Risk report</TabsTrigger>
          <TabsTrigger value="tiles">Tiles</TabsTrigger>
          <TabsTrigger value="audit">Audit trail</TabsTrigger>
        </TabsList>
        <TabsContent className="scroll" value="tiles">
          <Regions job={j} jump={jump} />
        </TabsContent>
        <TabsContent className="scroll" value="audit">
          {!dev && (
            <>
              {timing}
              <section>
                <h3>Image measurements</h3>
                <dl>{measurements}</dl>
              </section>
            </>
          )}
          <Audit key={j.id} job={j} />
        </TabsContent>
        <TabsContent className="scroll" value="report">
          <section className="score">
            <Gauge score={score} />
            <div className="notice">
              <Info />
              Research Demo — Untrained Attention-MIL Head (Not for Clinical Diagnosis)
            </div>
          </section>

          <section className="qc">
            <h3>
              Quality control
              {q && (
                <small
                  className={
                    qcStatus === 'PASS'
                      ? 'COMPLETED'
                      : qcStatus === 'PASS_WITH_WARNINGS'
                        ? 'flagged'
                        : 'FAILED'
                  }
                >
                  {qcStatus === 'PASS_WITH_WARNINGS'
                    ? 'Pass · ' + flags.length + (flags.length === 1 ? ' warning' : ' warnings')
                    : qcStatus === 'PASS'
                      ? 'Pass'
                      : q.status.replaceAll('_', ' ')}
                </small>
              )}
            </h3>
            <dl>
              {(payload?.total_candidate_tiles != null || partial) && (
                <>
                  <dt className={partial ? 'flagged' : ''}>
                    {partial ? (
                      <>
                        <TriangleAlert />
                        Partial scan
                      </>
                    ) : (
                      'Tiles analyzed'
                    )}
                  </dt>
                  <dd>
                    {payload?.selected_tiles ?? j.tile_count} /{' '}
                    {payload?.total_candidate_tiles ?? 'Unknown'}
                  </dd>
                </>
              )}
              <dt>Tissue coverage</dt>
              <dd>
                {q?.tissue_coverage_pct === undefined
                  ? '—'
                  : q.tissue_coverage_pct.toFixed(2) + '%'}
              </dd>
              {q?.stain_status && (
                <>
                  <dt className={stainFlag ? 'flagged' : ''}>
                    {stainFlag && <TriangleAlert />}H&amp;E stain
                  </dt>
                  <dd>
                    {q.stain_status === 'pale_stain'
                      ? 'Pale'
                      : q.stain_status === 'over_stained'
                        ? 'Over-stained'
                        : 'Normal'}
                  </dd>
                  <dt
                    className={folded ? 'flagged' : ''}
                    title="Fraction of foreground with dark, saturated pixels"
                  >
                    {folded ? (
                      <>
                        <TriangleAlert />
                        Possible tissue folds
                      </>
                    ) : (
                      'Possible tissue folds'
                    )}
                  </dt>
                  <dd>{fold}</dd>
                </>
              )}
              <dt>Optical focus</dt>
              <dd>
                {q?.reason === 'blurry'
                  ? 'Blurred'
                  : q?.laplacian_variance != null &&
                      (qcStatus === 'PASS' || qcStatus === 'PASS_WITH_WARNINGS')
                    ? 'Pass'
                    : '—'}
              </dd>
              {dev && measurements}
            </dl>
            {q?.reason && <p className="qc-note">{q.reason.replaceAll('_', ' ')}</p>}
            {payload?.coverage_complete === true && !payload.tiler_version && (
              <p className="qc-note">Earlier tiler · rerun to include all margins</p>
            )}
          </section>
          {dev && timing}
          <section>
            <details open={!!p}>
              <summary>
                Clinical context <ChevronDown />
              </summary>
              <dl>
                <dt>Case ID</dt>
                <dd>{p?.case_id ?? '—'}</dd>
                <dt>Patient ID</dt>
                <dd>{p?.patient_id ?? '—'}</dd>
                <dt>Age</dt>
                <dd>{p?.age ?? '—'}</dd>
                <dt>PSA</dt>
                <dd>{p?.psa ?? '—'}</dd>
                <dt>Biopsy site</dt>
                <dd>{p?.biopsy_site ?? '—'}</dd>
              </dl>
            </details>
          </section>
        </TabsContent>
      </Tabs>
    </aside>
  )
}
