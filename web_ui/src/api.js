import { useCallback, useEffect, useRef, useState } from 'react'

const post = (name, params) => fetch(`/api/${name}`, {
  method: 'POST', headers: { 'Content-Type': 'application/json', 'X-Audit-Lite': '1' },
  body: JSON.stringify(params || {}),
}).catch(() => { throw new Error('Audit Lite is not answering. Reopen the app.') })

async function check(r) {
  if (r.ok) return r
  let msg = `Error ${r.status}`
  try { msg = (await r.json()).error || msg } catch { /* not JSON */ }
  throw new Error(msg)
}

export const api = async (name, params) => (await check(await post(name, params))).json()

export async function download(name, params) {
  const r = await check(await post(name, params))
  const cd = r.headers.get('Content-Disposition') || ''
  const file = decodeURIComponent((cd.match(/filename\*=UTF-8''(.+)$/) || [])[1] || 'download')
  const url = URL.createObjectURL(await r.blob())
  const a = Object.assign(document.createElement('a'), { href: url, download: file })
  document.body.appendChild(a); a.click(); a.remove()
  setTimeout(() => URL.revokeObjectURL(url), 10000)
}

export const readFile = (f) => new Promise((ok, no) => {
  const r = new FileReader()
  r.onload = () => ok({ name: f.name, data: String(r.result).split(',')[1] || '' })
  r.onerror = () => no(new Error('Could not read that file.'))
  r.readAsDataURL(f)
})

// Load data when params change; the previous data stays visible while loading.
// params null = do not load.
export function useApi(name, params) {
  const key = params === null ? null : JSON.stringify(params)
  const [st, setSt] = useState({ data: null, error: '', loading: key !== null })
  const seq = useRef(0)
  const load = useCallback(() => {
    const id = ++seq.current
    if (key === null) { setSt({ data: null, error: '', loading: false }); return Promise.resolve() }
    setSt((s) => ({ ...s, loading: true }))
    return api(name, JSON.parse(key)).then(
      (data) => { if (id === seq.current) setSt({ data, error: '', loading: false }) },
      (e) => { if (id === seq.current) setSt({ data: null, error: e.message, loading: false }) })
  }, [name, key])
  useEffect(() => { load(); return () => { seq.current++ } }, [load])
  return { ...st, reload: load }
}
