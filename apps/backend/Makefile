# Invoked by `sam build` (Metadata.BuildMethod: makefile) inside a scratch copy
# of CodeUri, so it can only use files that live in apps/backend.
#
# requirements.txt and vendor/*.whl are produced beforehand by the repo-root
# `make backend-reqs` target, which is where the uv workspace is visible.
#
# --python-platform pins manylinux aarch64 wheels regardless of the build host,
# so no Docker container is needed to produce a Lambda-compatible bundle.

.PHONY: build-KaiBackendFunction

build-KaiBackendFunction:
	uv pip install -r requirements.txt --target "$(ARTIFACTS_DIR)" \
		--python-platform aarch64-manylinux2014 --python-version 3.13 --link-mode copy
	uv pip install vendor/*.whl --no-deps --target "$(ARTIFACTS_DIR)" --link-mode copy
	cp -r kai_backend "$(ARTIFACTS_DIR)/kai_backend"
