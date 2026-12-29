export const base = (import.meta.env.VITE_API_BASE_URL ?? '').replace(/\/$/, '')
export const sample = 'samples/CMU-1-Small-Region.svs'
export const backends = { onnx_cpu: 'ONNX CPU', local_cpu: 'PyTorch CPU', modal_gpu: 'Modal GPU' }
export type Backend = keyof typeof backends
type Status =
  | 'QUEUED'
  | 'QC'
  | 'TILING'
  | 'INFERRING'
  | 'AGGREGATING'
  | 'COMPLETED'
  | 'QC_REJECTED'
  | 'FAILED'
export type Patient = {
  case_id?: string | null
  patient_id?: string | null
  age?: number | null
  psa?: number | null
  biopsy_site?: string | null
}
export type Tile = { x: number; y: number; width: number; height: number; attention: number }
type Event = {
  id: number
  job_id: string
  status: Status
  attempt: number
  message: string
  metadata: Record<string, unknown>
  created_at: string
}
export interface Job {
  id: string
  slide_filename: string
  slide_path: string
  slide_sha256: string | null
  patient_metadata: Patient | null
  backend: Backend
  max_tiles: number | null
  status: Status
  qc_result: {
    status: string
    warnings?: string[]
    reason?: string | null
    stain_status?: string | null
    fold_fraction?: number | null
    median_luminance?: number | null
    median_saturation?: number | null
    thumbnail_size?: number[]
    laplacian_variance?: number
    tissue_coverage_pct?: number
    error?: string
  } | null
  risk_score: number | null
  tile_count: number
  tiles_payload: {
    dimensions: [number, number]
    tiles: Tile[]
    tiler_version?: string
    mpp_x?: number | null
    mpp_y?: number | null
    coverage_complete?: boolean
    total_candidate_tiles?: number
    selected_tiles?: number
    margin_rescue_tiles?: number
  } | null
  timings: Partial<
    Record<
      'qc_s' | 'tiling_s' | 'model_load_s' | 'embedding_s' | 'aggregation_s' | 'hash_s' | 'total_s',
      number
    >
  > & { modal_calls?: Record<string, unknown>[] }
  model_version: string
  attempt: number
  error_message: string | null
  created_at: string
  updated_at: string
  job_events: Event[]
}
export const active = (j: Job) => !['COMPLETED', 'FAILED', 'QC_REJECTED'].includes(j.status)
export async function api<T>(suffix = '', options?: RequestInit): Promise<T> {
  const response = await fetch(base + '/api/jobs' + suffix, options)
  if (!response.ok) {
    const error = await response.json().catch(() => null)
    throw new Error(
      error?.detail?.error || error?.detail || 'Request failed (' + response.status + ')',
    )
  }
  return response.json()
}
export function time(s: string) {
  return new Date(s).toLocaleTimeString([], {
    hour12: false,
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
  })
}

export type RuntimeConfig = {
  dev_mode: boolean
  default_backend: Backend
  allow_partial_scans: boolean
}

export function isPartial(job: Job) {
  if (job.status !== 'COMPLETED') return false
  const payload = job.tiles_payload
  return (
    payload?.coverage_complete === false ||
    job.qc_result?.warnings?.includes('partial_scan') === true ||
    (payload?.coverage_complete == null && job.max_tiles != null)
  )
}
