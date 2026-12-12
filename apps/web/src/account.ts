import type {Session} from './api'

export type Mode = 'login' | 'signup' | 'reset' | 'verify'

export function authFailure(step: Mode | 'delivery', error: unknown) {
  const code = (error as {code?: string})?.code
  if (code === 'auth/too-many-requests') return 'Please wait a few minutes before trying again.'
  if (code === 'auth/network-request-failed') return 'Check your connection and retry.'
  return {
    reset: 'Unable to send the password reset link. Check your email address and try again.',
    delivery: 'Unable to send the verification email. Request another link below.',
    verify: 'Unable to check your verification. Please try again.',
    signup: 'Unable to create account. Try signing in or use another email.',
    login: 'Unable to sign in. Check your credentials or reset your password.',
  }[step]
}

// Retry a transient failure once, always using the original workspace selection.
export async function restoreWorkspace(id: string, load: (id: string) => Promise<Session>) {
  for (let attempt = 0; ; attempt++) {
    try {
      return {session: await load(id), notice: ''}
    } catch (error) {
      const status = (error as {status?: number})?.status
      if (id && status === 403) {
        return {
          session: await load(''),
          notice: 'You no longer have access to the selected workspace. Your personal workspace is open.',
        }
      }
      if (attempt || (status && status < 500)) throw error
    }
  }
}

export function accountError(error: unknown) {
  const message = error instanceof Error ? error.message : ''
  if (message.startsWith('uid —')) return 'For the member ID (uid), use 8–128 letters A–Z, numbers, hyphens or underscores.'
  if (message.startsWith('supplier_id —')) return 'For the supplier ID (supplier_id), use 1–64 letters A–Z, numbers, hyphens or underscores.'
  if (message.startsWith('name —')) return 'Use 2–64 characters for the workspace name, excluding surrounding spaces.'
  return message || 'Please check your connection and try again.'
}

export async function saveAndRefresh(save: () => Promise<void>, refresh: () => Promise<void>, confirmation: string) {
  await save()
  try {
    await refresh()
    return confirmation
  } catch (error) {
    return confirmation + ' Refresh failed. ' + accountError(error) + ' Reload to see the latest changes.'
  }
}
