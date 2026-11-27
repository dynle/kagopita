from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, StrictInt


class ProductInput(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    name: str = Field(min_length=1, max_length=120)
    price_jpy: StrictInt = Field(ge=0, le=10_000_000)
    jan_code: str = Field(pattern=r"^(?:[0-9]{8}|[0-9]{13})$")
    tax_category: Literal["standard", "reduced", "exempt"]
    category: str = Field(min_length=1, max_length=80)


class Product(ProductInput):
    id: str = Field(pattern=r"^[a-f0-9]{32}$")
    image_name: str = Field(default="", pattern=r"^(?:[a-f0-9]{32}\.jpg)?$")
    created_at: str


class BasketLine(BaseModel):
    model_config = ConfigDict(extra="forbid")
    product_id: str
    quantity: StrictInt = Field(ge=1, le=99)


class BasketInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    items: list[BasketLine] = Field(max_length=100)
