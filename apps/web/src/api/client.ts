export type Ping = { status: 'ok'; service: string; contract_version: string };

export async function checkBackend(signal?: AbortSignal): Promise<Ping> {
  const response = await fetch('/api/v1/ping', { signal });
  if (!response.ok) throw new Error(`Backend returned HTTP ${response.status}`);
  const body: unknown = await response.json();
  if (!body || typeof body !== 'object' || !('status' in body) || body.status !== 'ok'
    || !('contract_version' in body) || typeof body.contract_version !== 'string'
    || !('service' in body) || typeof body.service !== 'string') {
    throw new Error('Backend response does not match contract v1');
  }
  return body as Ping;
}
