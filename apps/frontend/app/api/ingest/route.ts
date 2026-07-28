import { proxyToApi } from '@/lib/api-proxy';

export const runtime = 'nodejs';
export const dynamic = 'force-dynamic';

export async function POST(): Promise<Response> {
  return proxyToApi('/ingest', { method: 'POST', body: '{}' });
}

/** The most recent run, so its summary survives a page reload. */
export async function GET(): Promise<Response> {
  return proxyToApi('/ingest');
}
