import 'server-only';

/**
 * Server-side configuration. None of this is ever sent to the browser.
 *
 * Vercel reserves AWS_ACCESS_KEY_ID / AWS_SECRET_ACCESS_KEY / AWS_REGION for its
 * own runtime, so the KAI_-prefixed names take precedence and are what you set
 * in the Vercel dashboard. Locally the plain names work.
 */

/**
 * Values are trimmed: pasting into a dashboard picks up stray whitespace or a
 * newline surprisingly often, and on a secret key that surfaces only as
 * "the request signature we calculated does not match" — which reads like a
 * signing bug rather than a typo.
 */
function env(...names: string[]): string | undefined {
  for (const name of names) {
    const value = process.env[name]?.trim();
    if (value) return value;
  }
  return undefined;
}

/**
 * True on Vercel, where the function runs on AWS Lambda and the runtime has
 * already populated AWS_REGION, AWS_ACCESS_KEY_ID, AWS_SECRET_ACCESS_KEY and
 * AWS_SESSION_TOKEN with *Vercel's own* infrastructure values. Reading those
 * would silently sign as somebody else's principal, so there the KAI_ names are
 * the only ones honoured.
 */
const onVercel = Boolean(process.env.VERCEL);

export const region =
  (onVercel ? env('KAI_AWS_REGION') : env('KAI_AWS_REGION', 'AWS_REGION')) ?? 'eu-west-1';

/** Points at a locally running agent; when set, requests are not signed. */
export const localAgentUrl = env('KAI_AGENT_URL');

/** Base URL of the intelligence API, or a local uvicorn instance. */
export const apiUrl = env('KAI_API_URL') ?? 'http://localhost:8085';

export const agentRuntimeArn = env('AGENT_RUNTIME_ARN');
export const agentQualifier = env('AGENT_QUALIFIER') ?? 'DEFAULT';

export const isLocalApi = /^https?:\/\/(localhost|127\.0\.0\.1)/.test(apiUrl);
export const isLocalAgent = Boolean(localAgentUrl);

interface Credentials {
  accessKeyId: string;
  secretAccessKey: string;
  sessionToken?: string;
}

/**
 * All three values from one prefix, or nothing.
 *
 * A credential set has to come from a single source. Taking the key from one
 * and the session token from another produces a signature AWS rejects -- and
 * that is not hypothetical: on Vercel a correctly-set KAI_AWS_ACCESS_KEY_ID
 * used to be paired with the runtime's own AWS_SESSION_TOKEN, which the API
 * answers with "The security token included in the request is invalid".
 */
function credentialSet(prefix: 'KAI_' | ''): Credentials | undefined {
  const accessKeyId = process.env[`${prefix}AWS_ACCESS_KEY_ID`]?.trim();
  const secretAccessKey = process.env[`${prefix}AWS_SECRET_ACCESS_KEY`]?.trim();
  if (!accessKeyId || !secretAccessKey) return undefined;
  return {
    accessKeyId,
    secretAccessKey,
    sessionToken: process.env[`${prefix}AWS_SESSION_TOKEN`]?.trim() || undefined,
  };
}

export function credentials(): Credentials {
  const resolved = credentialSet('KAI_') ?? (onVercel ? undefined : credentialSet(''));

  if (!resolved) {
    throw new Error(
      onVercel
        ? 'Missing KAI_AWS_ACCESS_KEY_ID / KAI_AWS_SECRET_ACCESS_KEY. On Vercel the ' +
          'unprefixed AWS_* names cannot be used: they are reserved, and the runtime ' +
          'already fills them with Vercel’s own credentials.'
        : 'Missing AWS credentials. Set KAI_AWS_ACCESS_KEY_ID and KAI_AWS_SECRET_ACCESS_KEY ' +
          '(or the unprefixed names), or point KAI_AGENT_URL / KAI_API_URL at local servers ' +
          'to run without AWS.',
    );
  }

  return resolved;
}

/**
 * Identifies which key is signing, for logs. An access key *id* is an
 * identifier rather than a secret, but it is masked anyway; the prefix is the
 * informative part -- AKIA is a long-lived user key, ASIA a temporary one such
 * as Vercel's own runtime credentials.
 */
export function accessKeyFingerprint(): string {
  const id = credentialSet('KAI_')?.accessKeyId ?? credentialSet('')?.accessKeyId;
  if (!id) return 'none';
  return `${id.slice(0, 4)}…${id.slice(-4)}`;
}

/** The AgentCore invocation endpoint for the configured runtime. */
export function agentInvocationUrl(): string {
  if (localAgentUrl) return localAgentUrl;

  if (!agentRuntimeArn) {
    throw new Error(
      'Missing AGENT_RUNTIME_ARN. Take it from the agent CDK stack output, or set ' +
        'KAI_AGENT_URL=http://localhost:8080/invocations to use a local agent.',
    );
  }

  // The ARN is URL-encoded into the path; see lib/sigv4.ts for why that matters
  // when signing.
  return (
    `https://bedrock-agentcore.${region}.amazonaws.com` +
    `/runtimes/${encodeURIComponent(agentRuntimeArn)}/invocations` +
    `?qualifier=${encodeURIComponent(agentQualifier)}`
  );
}
