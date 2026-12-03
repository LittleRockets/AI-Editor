

export async function apiFetch<T = any>(
  url: string,
  options: RequestInit = {}
): Promise<T> {
  const headers = new Headers(options.headers || {})
  if (options.body && !(options.body instanceof FormData) && !headers.has('Content-Type')) {
    headers.set('Content-Type', 'application/json')
  }
  const resp = await fetch(url, {
    credentials: 'same-origin',
    ...options,
    headers,
  })

  const ct = resp.headers.get('content-type') || ''
  const data = ct.includes('application/json') ? await resp.json() : await resp.text()
  if (!resp.ok) {
    let msg = `请求失败 (${resp.status})`
    if (typeof data === 'object' && data !== null && 'detail' in data) {
      const detail = (data as any).detail
      if (Array.isArray(detail)) {
        msg = detail
          .map((item: any) => {
            const loc = Array.isArray(item?.loc) ? item.loc.slice(1).join('.') : ''
            return loc ? `${loc}: ${item?.msg || JSON.stringify(item)}` : String(item?.msg || JSON.stringify(item))
          })
          .join('；')
      } else if (typeof detail === 'string') {
        msg = detail
      } else {
        msg = JSON.stringify(detail)
      }
    } else if (typeof data === 'string' && data) {
      msg = data
    }
    throw new Error(msg)
  }
  return data as T
}

export function apiPost<T = any>(url: string, body: unknown, method = 'POST'): Promise<T> {
  return apiFetch<T>(url, {
    method,
    body: body instanceof FormData ? body : JSON.stringify(body),
  })
}
