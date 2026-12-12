import { afterEach, expect, it, vi } from 'vitest';
import { checkBackend } from './client';

afterEach(() => vi.unstubAllGlobals());
it('accepts the agreed backend contract', async () => {
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response(JSON.stringify({status:'ok',service:'samanvaya',contract_version:'1'}))));
  expect((await checkBackend()).contract_version).toBe('1');
});
it('reports a server failure instead of claiming it is connected', async () => {
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response('Unavailable',{status:503})));
  await expect(checkBackend()).rejects.toThrow('503');
});
it('rejects a successful response with the wrong shape', async () => {
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response('{}')));
  await expect(checkBackend()).rejects.toThrow('contract');
});
