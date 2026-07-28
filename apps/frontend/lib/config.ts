import 'server-only';

/**
 * Server-side configuration. None of this is ever sent to the browser.
 *
 * Vercel reserves AWS_ACCESS_KEY_ID / AWS_SECRET_ACCESS_KEY / AWS_REGION for its
 * own runtime, so the KAI_-prefixed names take precedence and are what you set
 * in the Vercel dashboard. Locally the plain names work.
 */

function env(...names: string[]): string | undefined {
  for (const name of names) {
    const value = process.env[name];
    if (value) return value;
  }
  return undefined;
}

export const region = env('KAI_AWS_REGION', 'AWS_REGION') ?? 'eu-west-1';

/** Points at a locally running agent; when set, requests are not signed. */
export const localAgentUrl = env('KAI_AGENT_URL');

/** Base URL of the intelligence API, or a local uvicorn instance. */
export const apiUrl = env('KAI_API_URL') ?? 'http://localhost:8085';

export const agentRuntimeArn = env('AGENT_RUNTIME_ARN');
export const agentQualifier = env('AGENT_QUALIFIER') ?? 'DEFAULT';

export const isLocalApi = /^https?:\/\/(localhost|127\.0\.0\.1)/.test(apiUrl);
export const isLocalAgent = Boolean(localAgentUrl);

export function credentials(): { accessKeyId: string; secretAccessKey: string; sessionToken?: string } {
  const accessKeyId = env('KAI_AWS_ACCESS_KEY_ID', 'AWS_ACCESS_KEY_ID');
  const secretAccessKey = env('KAI_AWS_SECRET_ACCESS_KEY', 'AWS_SECRET_ACCESS_KEY');

  if (!accessKeyId || !secretAccessKey) {
    throw new Error(
      'Missing AWS credentials. Set KAI_AWS_ACCESS_KEY_ID and KAI_AWS_SECRET_ACCESS_KEY ' +
        '(or the unprefixed names outside Vercel), or point KAI_AGENT_URL / KAI_API_URL at ' +
        'local servers to run without AWS.',
    );
  }

  return {
    accessKeyId,
    secretAccessKey,
    sessionToken: env('KAI_AWS_SESSION_TOKEN', 'AWS_SESSION_TOKEN'),
  };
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
