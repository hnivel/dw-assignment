export type Row = Record<string, unknown>

let currentUser = 'analyst'
export const setUser = (userId: string) => { currentUser = userId }

async function request<T>(method: string, path: string, body?: unknown): Promise<T> {
  const response = await fetch(path, {
    method,
    headers: { 'Content-Type': 'application/json', 'X-User': currentUser },
    body: body === undefined ? undefined : JSON.stringify(body),
  })
  if (!response.ok) {
    const detail = await response.json().catch(() => ({ detail: response.statusText }))
    throw new Error(typeof detail.detail === 'string' ? detail.detail : 'The request was not accepted')
  }
  return response.json() as Promise<T>
}

export const api = {
  get: <T = Row[]>(path: string) => request<T>('GET', path),
  post: <T = Row>(path: string, body: unknown = {}) => request<T>('POST', path, body),
}
