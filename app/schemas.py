from typing import Annotated, Literal

from pydantic import BaseModel, BeforeValidator, Field

from app.rules import clean_allergens, clean_city, clean_diet

Diet = Annotated[Literal["veg", "jain", "eggetarian", "nonveg"], BeforeValidator(clean_diet)]
Allergens = Annotated[list[str], BeforeValidator(clean_allergens)]
City = Annotated[str, BeforeValidator(clean_city)]


class Profile(BaseModel):
    diet: Diet = "veg"
    allergens: Allergens = []
    city: City
    budget: int = Field(500, gt=0, le=100_000)
    address: str = Field("", max_length=300)


class Signup(Profile):
    email: str = Field(max_length=200, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    password: str = Field(min_length=8, max_length=200)


class Login(BaseModel):
    email: str
    password: str


class TokenOut(BaseModel):
    token: str


class DishOut(BaseModel):
    dish_id: str
    name: str
    price: int = Field(description="Rupees")
    veg_type: str
    jain_friendly: bool
    spice_level: int = Field(description="0 (none) to 5 (very hot)")
    allergens: list[str]
    rating: float
    eta_minutes: int
    can_order: bool = Field(description="False if it breaks this user's diet or allergies")
    blocked_reason: str | None = None


class RestaurantOut(BaseModel):
    restaurant_id: str
    name: str
    cuisine: str
    rating: float
    is_open: bool
    open_hours: str
    distance_km: float


class SearchHit(RestaurantOut):
    dishes: list[DishOut] = Field(description="Best matching dishes this user can eat")


class SearchResult(BaseModel):
    city: str
    max_price_used: int
    restaurants_found: int
    restaurants: list[SearchHit]
    hidden: dict[str, int] = Field(description="Matching dishes left out for this user, by reason")
    note: str | None = None


class MenuOut(BaseModel):
    restaurant: RestaurantOut
    dishes: list[DishOut]


class CartLine(BaseModel):
    dish_id: str
    name: str
    price: int
    quantity: int
    line_total: int


class CartOut(BaseModel):
    restaurant_id: str | None = None
    restaurant: str | None = None
    items: list[CartLine] = []
    total: int = 0
    eta_minutes: int | None = None


class PreviewOut(BaseModel):
    confirmation_id: str = Field(description="Pass this to place_order after the user says yes")
    expires_in_minutes: int
    cart: CartOut
    address: str
    needs_second_yes: bool = Field(description="True above 2000 rupees: the user must agree twice")
    warnings: list[str] = []


class OrderOut(BaseModel):
    order_id: int
    status: Literal["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED", "CANCELLED"]
    restaurant: str
    items: list[CartLine]
    total: int
    address: str
    eta_minutes: int = Field(description="Promised delivery time when the order was placed")
    minutes_left: int
