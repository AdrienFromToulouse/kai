"""The kai intelligence API."""

from fastapi import FastAPI

from kai_backend.routers import flags, health, ingest, products

app = FastAPI(
    title="kai intelligence API",
    description=(
        "Ingest the product corpus, then serve the precomputed intelligence table "
        "and the flags report. Every row carries the source file and the exact "
        "snippet it came from."
    ),
    version="0.1.0",
)

app.include_router(health.router)
app.include_router(ingest.router)
app.include_router(products.router)
app.include_router(flags.router)
