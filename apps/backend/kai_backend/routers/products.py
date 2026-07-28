"""The intelligence table: precomputed facts with their provenance."""

from fastapi import APIRouter, HTTPException
from kai_core import store
from kai_core.corpus import PRODUCTS
from kai_core.models import Fact
from pydantic import BaseModel

router = APIRouter(tags=["products"])


class ProductFacts(BaseModel):
    product: str
    facts: list[Fact]


class ProductsResponse(BaseModel):
    products: list[ProductFacts]
    count: int


@router.get("/products", response_model=ProductsResponse)
def list_products() -> ProductsResponse:
    products = [
        ProductFacts(product=product, facts=store.get_facts(product)) for product in PRODUCTS
    ]
    return ProductsResponse(products=products, count=sum(len(entry.facts) for entry in products))


@router.get("/products/{product_id}", response_model=ProductFacts)
def get_product(product_id: str, attribute: str | None = None) -> ProductFacts:
    if product_id not in PRODUCTS:
        raise HTTPException(
            status_code=404,
            detail=f"unknown product {product_id!r}; known products: {', '.join(PRODUCTS)}",
        )
    return ProductFacts(product=product_id, facts=store.get_facts(product_id, attribute))
