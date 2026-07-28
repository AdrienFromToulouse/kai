# Deploying kai

Target: **eu-west-1**, personal AWS account, AWS CLI profile **`personal`**, single
environment **`prod`** (every resource is named `kai-prod-*`).

> Nothing in this document has been run yet. The templates, stacks and scripts
> are written and validated, but no AWS resource has been created.

Every `make` target below defaults to `AWS_PROFILE=personal`, `ENV=prod` and
`REGION=eu-west-1`; override with e.g. `make deploy-infra ENV=dev`.

## Manual prerequisites

1. **Enable Bedrock model access** in eu-west-1 (console → Bedrock → Model
   access): **Amazon Nova 2 Lite** and **Titan Text Embeddings V2**. Nothing
   below works without this, and it cannot be automated.
2. **Bootstrap CDK** once per account/region — the agent image is published to
   the CDK assets repository:
   ```bash
   cd apps/agent/cdk && npx cdk bootstrap aws://<account-id>/eu-west-1 --profile personal
   ```
3. **Docker** must be running: `make deploy-agent` builds a linux/arm64 image.

## Order of operations

The steps are ordered by dependency; each one needs the ones above it.

```bash
# 1. Data plane — DynamoDB table + raw-docs bucket
make deploy-infra

# 2. Knowledge base — S3 Vectors bucket and index
#    A script rather than CloudFormation: S3 Vectors is in preview and has no
#    CFN resource types yet. Idempotent.
make bootstrap-vectors

# 3. Chat agent — CDK builds the arm64 image, publishes it, and creates the
#    AgentCore runtime, its endpoint and the execution role.
make deploy-agent
#    Note the AgentRuntimeArn output.

# 4. Intelligence API — SAM. Stages the dependency bundle first.
make deploy-backend
#    Note the ApiUrl and ApiId outputs.

# 5. Frontend identity — scoped to the runtime ARN and the API id from above.
make deploy-frontend-caller API_ID=<ApiId>

# 6. Access key for the frontend. It is deliberately not in any template.
aws iam create-access-key --user-name kai-prod-frontend --profile personal

# 7. Upload the corpus, then build the knowledge base and intelligence table.
make seed
#    Then POST /ingest (the "Run ingest" button in the UI, or curl with SigV4).
```

Ingest is asynchronous: `POST /ingest` returns `202` with a `run_id`, and
`GET /ingest/{run_id}` reports progress. A full run over eight documents is a
few minutes, most of it Bedrock extraction calls.

## Frontend

The frontend deploys to Vercel from `apps/frontend`. Set these environment
variables in the Vercel project:

| Variable | Value |
| --- | --- |
| `KAI_AWS_ACCESS_KEY_ID` | from step 6 |
| `KAI_AWS_SECRET_ACCESS_KEY` | from step 6 |
| `KAI_AWS_REGION` | `eu-west-1` |
| `AGENT_RUNTIME_ARN` | `AgentRuntimeArn` output from step 3 |
| `KAI_API_URL` | `ApiUrl` output from step 4 |

**The `KAI_`-prefixed AWS names are mandatory on Vercel.** Vercel functions run
on AWS Lambda, so the runtime has *already* set `AWS_REGION`,
`AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY` and `AWS_SESSION_TOKEN` — to
Vercel's own infrastructure values. Those names are also reserved, so you cannot
override them. Reading them would sign requests as somebody else's principal in
the wrong region, so `lib/config.ts` ignores the unprefixed names entirely when
`VERCEL` is set and fails with an explicit message instead. Outside Vercel the
plain names still work for local development.

Credentials are read as a set: the id, secret and optional session token all
come from the same prefix. Mixing them — a `KAI_AWS_ACCESS_KEY_ID` paired with
the runtime's `AWS_SESSION_TOKEN` — yields `The security token included in the
request is invalid`.

**Environment variables only reach a deployment built after they were added.**
Adding or changing one requires a redeploy; the running functions do not pick it
up.

If the UI reports that products or flags could not be loaded, the Vercel
function log now carries the diagnosis — an `[api-proxy]` line naming the target
URL, the upstream status, the signing region and which access key was used
(`AKIA…` is a long-lived user key, `ASIA…` a temporary one).

**A signature mismatch on `/api/chat` while `/api/products` works is path
encoding, not credentials.** Only the AgentCore URL carries percent-encoded
characters — the runtime ARN sits in its path — and SigV4 requires the canonical
URI to be encoded a second time for every service except S3. An API Gateway path
has nothing to escape, so it signs identically either way and stays healthy while
chat fails. `lib/sigv4.ts` therefore leaves `uriEscapePath` at its default;
setting it to `false` produces exactly this 403.

`aws bedrock-agentcore invoke-agent-runtime` is the control that separates our
signing from the runtime: if the CLI answers and the browser does not, the fault
is in the signing.

**A bare 500 with no Lambda invocation means caller-credentials invocation.**
SAM defaults `Auth.InvokeRole` to `CALLER_CREDENTIALS`, which makes API Gateway
invoke the function *as the caller*, so every client would need
`lambda:InvokeFunction` in addition to `execute-api:Invoke`. A least-privilege
caller then gets `{"message": "Internal server error"}` and the function is
never reached — which looks exactly like a broken backend, and survives every
credential and IAM check because `execute-api:Invoke` really is allowed.
`apps/backend/template.yaml` sets `InvokeRole: NONE` to avoid this; verify with:

```bash
aws apigateway get-integration --rest-api-id <api-id> --resource-id <proxy-id> \
  --http-method ANY --query 'credentials'   # must be None
```

## Updating

- **Agent code or prompt** — `make deploy-agent`. CDK rebuilds the image,
  publishes a new runtime version, and repoints the `LIVE` endpoint at it.
- **API or shared library** — `make deploy-backend`.
- **Corpus** — `make seed`, then run ingest again. Re-ingesting replaces facts
  and flags rather than appending, so it is safe to repeat.

## Costs

Idle cost is close to zero: S3 Vectors, DynamoDB on-demand and Lambda all bill
per use. AgentCore Runtime bills for the time an invocation is being served.
The recurring spend is Bedrock tokens, and the corpus is eight small documents.

## Tearing down

Reverse order. The buckets are versioned and CloudFormation will not delete a
non-empty bucket, so empty them first.

```bash
aws cloudformation delete-stack --stack-name kai-prod-frontend-caller --profile personal
aws cloudformation delete-stack --stack-name kai-prod-backend --profile personal
cd apps/agent/cdk && npx cdk destroy kai-AgentCoreStack-prod -c env=prod
# S3 Vectors has no CFN stack: delete the index and bucket with the s3vectors API.
aws s3 rm s3://kai-prod-raw-docs --recursive --profile personal
aws cloudformation delete-stack --stack-name kai-prod-raw-docs --profile personal
aws cloudformation delete-stack --stack-name kai-prod-dynamodb --profile personal
aws iam delete-access-key --user-name kai-prod-frontend --access-key-id <id> --profile personal
```

## Running locally instead

No AWS deployment is needed to exercise the agent and the UI, but Bedrock,
DynamoDB and S3 Vectors calls are real, so steps 1, 2 and 7 above must have run
and your shell needs credentials.

```bash
make dev-agent      # agent on :8080
make dev-backend    # intelligence API on :8085

cd apps/frontend
cp .env.local.example .env.local   # uncomment the local-mode block
pnpm dev                            # UI on :3000, requests unsigned
```
