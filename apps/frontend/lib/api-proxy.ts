import 'server-only';

import { apiUrl, isLocalApi } from './config';
import { signedFetch } from './sigv4';

/**
 * Forward a request to the intelligence API.
 *
 * The API uses IAM auth, so the browser cannot call it directly; these routes
 * are the only place credentials exist. A localhost API (uvicorn during
 * development) is called unsigned.
 */
export async function proxyToApi(
  path: string,
  init: { method?: string; body?: string } = {},
): Promise<Response> {
  const method = init.method ?? 'GET';
  const url = `${apiUrl.replace(/\/$/, '')}${path}`;
  const headers: Record<string, string> = { accept: 'application/json' };
  if (init.body) headers['content-type'] = 'application/json';

  try {
    const upstream = isLocalApi
      ? await fetch(url, { method, headers, body: init.body, cache: 'no-store' })
      : await signedFetch({ service: 'execute-api', method, url, headers, body: init.body });

    const payload = await upstream.text();
    return new Response(payload, {
      status: upstream.status,
      headers: { 'content-type': 'application/json', 'cache-control': 'no-store' },
    });
  } catch (error) {
    const message = error instanceof Error ? error.message : String(error);
    return Response.json({ error: message }, { status: 502 });
  }
}
