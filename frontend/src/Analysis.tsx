import { Dialog, DialogContent, DialogTitle, DialogDescription } from '@/components/ui/dialog'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import {
  Select,
  SelectTrigger,
  SelectValue,
  SelectContent,
  SelectItem,
} from '@/components/ui/select'
import { useState, type FormEvent } from 'react'
import { ArrowRight, Cloud, ChevronDown } from 'lucide-react'
import { api, backends, sample, type Backend, type Patient, type RuntimeConfig } from './api'

export function Analysis({
  dev,
  config,
  close,
  created,
}: {
  dev: boolean
  config: RuntimeConfig | null
  close: () => void
  created: (id: string) => void
}) {
  const [upload, setUpload] = useState(true)
  const [override, setBackend] = useState<Backend>()
  const backend = override ?? config?.default_backend ?? 'onnx_cpu'
  const canOverride = config?.dev_mode === true
  const canCap = canOverride && config.allow_partial_scans
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault()
    const data = new FormData(e.currentTarget)
    const value = (key: string) => String(data.get(key) ?? '').trim()
    const patient: Patient = {}
    for (const key of ['age', 'psa'] as const) if (value(key)) patient[key] = Number(value(key))
    for (const key of ['case_id', 'patient_id', 'biopsy_site'] as const)
      if (value(key)) patient[key] = value(key)
    const max_tiles = canCap && value('max_tiles') ? Number(value('max_tiles')) : undefined
    const patient_metadata = Object.keys(patient).length ? patient : undefined
    const form = new FormData()
    if (upload) {
      const file = data.get('file')
      if (!(file instanceof File) || !/\.svs$/i.test(file.name))
        return setError('Choose an .svs file.')
      form.append('file', file)
      if (canOverride) form.append('backend', backend)
      if (max_tiles !== undefined) form.append('max_tiles', String(max_tiles))
      if (patient_metadata) form.append('patient_metadata', JSON.stringify(patient_metadata))
    }
    setBusy(true)
    setError('')
    try {
      const result = await api<{ job_id: string }>('', {
        method: 'POST',
        ...(upload
          ? { body: form }
          : {
              headers: { 'Content-Type': 'application/json' },
              body: JSON.stringify({
                slide_path: sample,
                ...(canOverride ? { backend, max_tiles } : {}),
                patient_metadata,
              }),
            }),
      })
      created(result.job_id)
    } catch (err) {
      setError(String(err))
      setBusy(false)
    }
  }
  return (
    <Dialog
      open
      onOpenChange={(open) => {
        if (!open && !busy) close()
      }}
    >
      <DialogContent className="max-h-[92dvh] overflow-auto">
        <DialogTitle>New slide analysis</DialogTitle>
        <DialogDescription>Select a slide and add any available case details.</DialogDescription>
        <form className="analysis" onSubmit={submit}>
          <div className="source">
            <div className="row">
              <strong>{upload ? 'Slide file (.svs)' : 'Demo biopsy'}</strong>
              <button
                type="button"
                onClick={() => {
                  setUpload(!upload)
                  setError('')
                }}
              >
                {upload ? 'Load demo biopsy' : 'Use my own slide'}
              </button>
            </div>
            {upload ? (
              <Input type="file" name="file" aria-label="Slide file" accept=".svs" required />
            ) : (
              <div className="sample">{sample.split('/')[1]}</div>
            )}
          </div>
          <fieldset>
            <legend>
              Clinical context <span>Optional</span>
            </legend>
            <div className="fields">
              <label>
                Case ID
                <Input name="case_id" />
              </label>
              <label>
                Patient ID
                <Input name="patient_id" />
              </label>
              <label>
                Age
                <Input name="age" type="number" min="0" />
              </label>
              <label>
                PSA
                <Input name="psa" type="number" step="any" min="0" />
              </label>
              <label>
                Biopsy site
                <Input name="biopsy_site" />
              </label>
            </div>
          </fieldset>
          {dev && (
            <details className="developer">
              <summary>
                Developer &amp; Testing <ChevronDown size={16} />
              </summary>
              {!canOverride && (
                <p className="sub">Preview only. The server has disabled overrides.</p>
              )}
              <div className="fields">
                <label>
                  Backend
                  <Select
                    disabled={!canOverride}
                    value={backend}
                    onValueChange={(v) => setBackend(v as Backend)}
                  >
                    <SelectTrigger className="w-full">
                      <SelectValue />
                    </SelectTrigger>
                    <SelectContent>
                      {Object.entries(backends).map(([k, v]) => (
                        <SelectItem key={k} value={k}>
                          {v}
                        </SelectItem>
                      ))}
                    </SelectContent>
                  </Select>
                </label>
                <label>
                  Max tiles · optional
                  <Input
                    type="number"
                    name="max_tiles"
                    disabled={!canCap}
                    min="1"
                    placeholder="Full slide"
                  />
                </label>
              </div>
              {backend === 'modal_gpu' && (
                <p className="notice">
                  <Cloud />
                  Modal bills GPU usage. Leaving the tile limit blank sends every selected tile for
                  processing.
                </p>
              )}
            </details>
          )}
          {error && <p role="alert">{error}</p>}
          <Button type="submit" disabled={busy}>
            {busy ? 'Submitting…' : 'Start analysis'}
            <ArrowRight />
          </Button>
        </form>
      </DialogContent>
    </Dialog>
  )
}
