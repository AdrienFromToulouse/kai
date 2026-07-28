# kai — development and deployment entrypoints.
#
# Deployment targets are documented and ready but have not been run; see
# docs/operations/deploy.md for the order of operations and manual prerequisites.

export AWS_PROFILE ?= personal
ENV     ?= prod
REGION  ?= eu-west-1
STACK    = kai-$(ENV)
CFN      = infra/cloudformation

.PHONY: help install lock test lint format typecheck check dev-agent dev-backend \
        docker-agent backend-reqs sam-validate sam-build clean \
        deploy-infra bootstrap-vectors deploy-agent deploy-backend \
        deploy-frontend-caller seed

help:
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) \
		| awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-22s\033[0m %s\n", $$1, $$2}'

# ---------------------------------------------------------------- development

install:  ## Sync the uv workspace (all members, dev group included)
	uv sync --all-packages

lock:  ## Re-resolve the shared lockfile
	uv lock

test:  ## Run every Python suite (no AWS calls)
	uv run pytest

lint:  ## Ruff check + format check
	uv run ruff check .
	uv run ruff format --check .

format:  ## Apply Ruff formatting and autofixes
	uv run ruff check --fix .
	uv run ruff format .

typecheck:  ## Mypy over the source trees
	uv run mypy packages/kai_core/src apps/agent/kai_agent apps/backend/kai_backend

check: lint typecheck test  ## Everything CI would run

dev-agent:  ## Serve the chat agent locally on :8080 (calls real Bedrock)
	cd apps/agent && uv run python -m kai_agent.main

dev-backend:  ## Serve the intelligence API locally on :8085
	cd apps/backend && uv run uvicorn kai_backend.app:app --reload --port 8085

docker-agent:  ## Build the agent container the way AgentCore runs it
	docker build --platform linux/arm64 -f apps/agent/Dockerfile -t kai-agent .

# ------------------------------------------------------------------ packaging

backend-reqs:  ## Stage the Lambda's third-party deps and the kai_core wheel
	uv export --frozen --no-dev --no-emit-workspace --package backend \
		-o apps/backend/requirements.txt
	@grep -q '^kai-core' apps/backend/requirements.txt \
		&& { echo "error: kai-core must not be in requirements.txt (it ships as a wheel)"; exit 1; } \
		|| true
	rm -rf apps/backend/vendor
	uv build --wheel packages/kai_core -o apps/backend/vendor

# SAM resolves samconfig.toml next to the template, so every sam command runs
# from apps/backend. Build and deploy must share a directory: sam deploy picks
# up .aws-sam/build/template.yaml relative to where it runs.
sam-validate: ## Lint the SAM template
	cd apps/backend && sam validate --lint --region $(REGION)

sam-build: backend-reqs  ## Build the Lambda bundle
	cd apps/backend && sam build

clean:
	rm -rf apps/backend/.aws-sam apps/backend/vendor apps/backend/requirements.txt \
		apps/agent/cdk/cdk.out .pytest_cache

# ----------------------------------------------------------------- deployment
# Nothing below has been run yet. Read docs/operations/deploy.md first.

deploy-infra:  ## Data plane: DynamoDB table + raw-docs bucket
	aws cloudformation deploy --template-file $(CFN)/dynamodb.yaml \
		--stack-name $(STACK)-dynamodb --parameter-overrides Environment=$(ENV) \
		--region $(REGION)
	aws cloudformation deploy --template-file $(CFN)/raw-docs-bucket.yaml \
		--stack-name $(STACK)-raw-docs --parameter-overrides Environment=$(ENV) \
		--region $(REGION)

bootstrap-vectors:  ## Create the S3 Vectors bucket and index (no CFN support yet)
	KAI_ENV=$(ENV) AWS_REGION=$(REGION) uv run python scripts/bootstrap_vectors.py \
		--env $(ENV) --region $(REGION)

deploy-agent:  ## CDK: build+push the arm64 image and deploy the AgentCore runtime
	cd apps/agent/cdk && npm ci && npx cdk deploy kai-AgentCoreStack-$(ENV) \
		-c env=$(ENV) --require-approval never

deploy-backend: backend-reqs  ## SAM: build and deploy the intelligence API
	cd apps/backend && sam build && sam deploy --config-env $(ENV)

deploy-frontend-caller:  ## IAM user for the Vercel server routes (needs API_ID=...)
	@test -n "$(API_ID)" || { echo "usage: make deploy-frontend-caller API_ID=<rest-api-id>"; exit 1; }
	aws cloudformation deploy --template-file $(CFN)/frontend-caller.yaml \
		--stack-name $(STACK)-frontend-caller \
		--parameter-overrides Environment=$(ENV) ApiId=$(API_ID) \
		--capabilities CAPABILITY_NAMED_IAM --region $(REGION)

seed:  ## Upload the corpus to the raw-docs bucket
	KAI_ENV=$(ENV) AWS_REGION=$(REGION) uv run python scripts/seed.py --region $(REGION)
