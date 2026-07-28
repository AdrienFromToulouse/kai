import 'server-only';

import { accessKeyFingerprint, apiUrl, isLocalApi, region } from './config';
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

    if (!upstream.ok) {
      // Relaying the upstream body alone is useless for diagnosis: API Gateway
      // answers every kind of failure with {"message": "Internal server error"},
      // which is indistinguishable from a broken backend. Log what we actually
      // asked for -- this is what shows up in the Vercel function log -- and
      // name the request in the response.
      console.error(
        `[api-proxy] ${method} ${url} -> ${upstream.status} ` +
          `(signed=${!isLocalApi}, region=${region}, key=${accessKeyFingerprint()}) ` +
          payload.slice(0, 200),
      );
      return Response.json(
        {
          error: `intelligence API returned ${upstream.status}`,
          url,
          upstream: payload.slice(0, 500),
        },
        { status: upstream.status },
      );
    }

    return new Response(payload, {
      status: upstream.status,
      headers: { 'content-type': 'application/json', 'cache-control': 'no-store' },
    });
  } catch (error) {
    const message = error instanceof Error ? error.message : String(error);
    console.error(`[api-proxy] ${method} ${url} threw: ${message}`);
    return Response.json({ error: message, url }, { status: 502 });
  }
}
