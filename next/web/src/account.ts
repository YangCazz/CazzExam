export interface LocalAccount {
  id: string
  username: string
}

type Credentials = { username: string; password: string }

export const accountSessionChanged = 'cazzexam-account-changed'

function notifySessionChange() {
  window.dispatchEvent(new Event(accountSessionChanged))
  try {
    localStorage.setItem(accountSessionChanged, crypto.randomUUID())
  } catch {
    // The browser can disallow storage. The active tab still receives the event.
  }
}

async function requestAccount(path: string, options: RequestInit) {
  const fallback = '暂时无法连接账户服务，请稍后重试。'
  const response = await fetch('/api/v1/account' + path, {
    credentials: 'same-origin',
    cache: 'no-store',
    ...options,
  }).catch(error => {
    if (options.signal?.aborted) throw error
    throw new Error(fallback)
  })
  const payload = await response.json().catch(() => null)
  if (!response.ok || !payload || typeof payload !== 'object' || !('account' in payload)) {
    throw new Error(typeof payload?.detail === 'string' ? payload.detail : fallback)
  }
  options.signal?.throwIfAborted()
  return (payload as { account: LocalAccount | null }).account
}

export function getAccount(signal?: AbortSignal) {
  return requestAccount('', { signal })
}

export async function authenticateAccount(mode: 'login' | 'register', credentials: Credentials) {
  const account = await requestAccount('/' + mode, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(credentials),
  })
  if (!account) throw new Error('账户状态暂未更新，请重试。')
  notifySessionChange()
  return account
}

export async function logoutAccount() {
  await requestAccount('/logout', { method: 'POST' })
  notifySessionChange()
}
