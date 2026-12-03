export type Row = Record<string, unknown>

export type UserId = 'analyst' | 'approver' | 'finance'

let currentUser = (localStorage.getItem('dss-user') ?? 'analyst') as UserId
export const getUser = () => currentUser
export const setUser = (userId: UserId) => { currentUser = userId; localStorage.setItem('dss-user', userId) }

async function request<T>(method: string, path: string, body?: unknown): Promise<T> {
  const response = await fetch(path, {
    method,
    headers: { 'Content-Type': 'application/json', 'X-User': currentUser },
    body: body === undefined ? undefined : JSON.stringify(body),
  })
  if (!response.ok) {
    const { detail } = await response.json().catch(() => ({ detail: response.statusText }))
    throw new Error(typeof detail === 'string' ? detail
      : Array.isArray(detail) ? detail.map((d: { loc: unknown[]; msg: string }) => `${d.loc.filter((p) => p !== 'body').join('.')}: ${d.msg}`).join('; ')
      : 'The request was not accepted')
  }
  return response.json() as Promise<T>
}

export const api = {
  get: <T = Row[]>(path: string) => request<T>('GET', path),
  post: <T = Row>(path: string, body: unknown = {}) => request<T>('POST', path, body),
}

export const decide = (kind: 'runs' | 'plans', id: unknown, action: 'submit' | 'approve' | 'reject', comment = '') =>
  api.post(`/api/decisions/${kind}/${id}/${action}`, { comment })

