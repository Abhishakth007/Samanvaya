import {describe, expect, it, vi} from 'vitest'
import {accountError, authFailure, restoreWorkspace, saveAndRefresh} from './account'
import type {Session} from './api'

const shared: Session = {
  uid: 'member-01', email: 'member@example.test', workspace_id: 'shared',
  workspace_name: 'Team', roles: ['buyer'], supplier_ids: [], voice: false, extraction: false,
}
const unavailable = Object.assign(new Error('Unavailable'), {status: 503})

describe('Workspace recovery', () => {
  it.each([unavailable, new TypeError('Network error')])('retries the saved ID on %s', async error => {
    const load = vi.fn().mockRejectedValueOnce(error).mockResolvedValue(shared)
    expect(await restoreWorkspace('shared', load)).toEqual({session: shared, notice: ''})
    expect(load.mock.calls).toEqual([['shared'], ['shared']])
  })
  it('surfaces persistent failure without leaving the chosen workspace', async () => {
    const load = vi.fn().mockRejectedValue(unavailable)
    await expect(restoreWorkspace('shared', load)).rejects.toBe(unavailable)
    expect(load.mock.calls).toEqual([['shared'], ['shared']])
  })
  it('only falls back with notice when the saved membership is denied', async () => {
    const home = {...shared, workspace_id: 'personal'}
    const load = vi.fn().mockRejectedValueOnce({status: 403}).mockResolvedValue(home)
    const result = await restoreWorkspace('shared', load)
    expect(result.session).toBe(home)
    expect(result.notice).toMatch(/personal workspace/)
    expect(load.mock.calls).toEqual([['shared'], ['']])
  })
  it.each([401, 422, 429])('does not retry or switch workspaces for status %i', async status => {
    const load = vi.fn().mockRejectedValue({status})
    await expect(restoreWorkspace('shared', load)).rejects.toEqual({status})
    expect(load.mock.calls).toEqual([['shared']])
  })
})

describe('Account changes', () => {
  it('reports a failed write without refreshing or claiming success', async () => {
    const refresh = vi.fn()
    await expect(saveAndRefresh(async () => {throw unavailable}, refresh, 'Saved.')).rejects.toBe(unavailable)
    expect(refresh).not.toHaveBeenCalled()
  })
  it.each(['Workspace renamed.', 'Access updated.', 'Member removed.'])('preserves "%s" when refresh fails', async message => {
    const save = vi.fn().mockResolvedValue(undefined)
    const result = await saveAndRefresh(save, async () => {throw unavailable}, message)
    expect(result).toContain(message)
    expect(result).toMatch(/Refresh failed.*Unavailable/)
    expect(save).toHaveBeenCalledTimes(1)
  })
  it.each(['uid', 'supplier_id'])('gives readable %s feedback without exposing the validation pattern', field => {
    const message = accountError(new Error(field + ' — String should match pattern'))
    expect(message).toMatch(/letters/)
    expect(message).not.toContain('pattern')
  })
})

describe('Authentication feedback', () => {
  it('distinguishes reset and delivery failures from sign-in and registration', () => {
    expect(authFailure('reset', {})).toMatch(/password reset/)
    expect(authFailure('delivery', {})).toMatch(/verification email/)
    expect(authFailure('delivery', {})).not.toMatch(/create account/)
  })
  it('offers actionable network and throttling feedback', () => {
    expect(authFailure('reset', {code:'auth/network-request-failed'})).toMatch(/connection/)
    expect(authFailure('login', {code:'auth/too-many-requests'})).toMatch(/wait/)
  })
})
