import 'server-only';

import { Sha256 } from '@aws-crypto/sha256-js';
import { HttpRequest } from '@smithy/protocol-http';
import { SignatureV4 } from '@smithy/signature-v4';

import { credentials, region } from './config';

export type SignedService = 'bedrock-agentcore' | 'execute-api';

export interface SignedRequest {
  service: SignedService;
  method: string;
  url: string;
  headers?: Record<string, string>;
  body?: string;
  signal?: AbortSignal;
}

/**
 * Send a SigV4-signed request.
 *
 * Headers must be passed in here rather than added afterwards: SigV4 covers the
 * headers present at signing time, and adding one later invalidates the
 * signature.
 */
export async function signedFetch(request: SignedRequest): Promise<Response> {
  const url = new URL(request.url);

  const signer = new SignatureV4({
    service: request.service,
    region,
    credentials: credentials(),
    sha256: Sha256,
    // uriEscapePath stays at its default of true. SigV4 requires the canonical
    // URI to be the path encoded a *second* time for every service except S3,
    // so the AgentCore path -- which already carries a percent-encoded runtime
    // ARN (arn%3Aaws%3A...) -- must be double-encoded when signing even though
    // the wire path is not. The canonical string is meant to differ from the
    // wire; AWS double-encodes when computing the signature it expects.
    //
    // Setting this to false looks correct when you see an encoded path and is
    // the reason chat returned SignatureDoesNotMatch while the API kept
    // working: an API Gateway path has nothing to escape, so single and double
    // encoding are identical there and it hid the bug.
  });

  const signed = await signer.sign(
    new HttpRequest({
      method: request.method,
      protocol: url.protocol,
      hostname: url.hostname,
      path: url.pathname,
      query: Object.fromEntries(url.searchParams),
      headers: { host: url.hostname, ...request.headers },
      body: request.body,
    }),
  );

  return fetch(request.url, {
    method: request.method,
    headers: signed.headers,
    body: request.body,
    signal: request.signal,
  });
}
