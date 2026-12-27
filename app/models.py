from sqlalchemy import JSON, ForeignKey
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base

# All times are seconds since 1970 (time.time()), so there are no timezone bugs.


class Restaurant(Base):
    __tablename__ = "restaurants"

    id: Mapped[str] = mapped_column(primary_key=True)  # R001 to R120
    name: Mapped[str]
    city: Mapped[str] = mapped_column(index=True)
    cuisine: Mapped[str]
    description: Mapped[str]  # written by restaurants, so never trust it
    lat: Mapped[float]
    lng: Mapped[float]
    rating: Mapped[float]
    open_hours: Mapped[str]
    is_open: Mapped[bool]
    price_band: Mapped[int]

    dishes: Mapped[list["Dish"]] = relationship(back_populates="restaurant")


class Dish(Base):
    __tablename__ = "dishes"

    id: Mapped[str] = mapped_column(primary_key=True)  # D0001 to D3000
    restaurant_id: Mapped[str] = mapped_column(ForeignKey("restaurants.id"), index=True)
    name: Mapped[str]
    veg_type: Mapped[str]  # veg, egg or nonveg
    jain_friendly: Mapped[bool]
    spice_level: Mapped[int]  # 0 to 5 (the dataset README says 1 to 5, the data has 0s)
    allergens: Mapped[list[str]] = mapped_column(JSON)
    price: Mapped[int]  # whole rupees
    prep_minutes: Mapped[int]
    rating: Mapped[float]

    restaurant: Mapped[Restaurant] = relationship(back_populates="dishes")


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(unique=True)
    password_hash: Mapped[str]
    address: Mapped[str]
    city: Mapped[str]
    lat: Mapped[float]
    lng: Mapped[float]
    diet: Mapped[str]  # veg, jain, eggetarian or nonveg
    allergens: Mapped[list[str]] = mapped_column(JSON)
    budget: Mapped[int]


class Token(Base):
    __tablename__ = "tokens"

    token_hash: Mapped[str] = mapped_column(primary_key=True)  # never the token itself
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    expires_at: Mapped[float]


class CartItem(Base):
    __tablename__ = "cart_items"

    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), primary_key=True)
    dish_id: Mapped[str] = mapped_column(ForeignKey("dishes.id"), primary_key=True)
    quantity: Mapped[int]

    dish: Mapped[Dish] = relationship()


class Confirmation(Base):
    __tablename__ = "confirmations"

    id: Mapped[str] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    snapshot: Mapped[dict] = mapped_column(JSON)  # what the user saw in the preview
    expires_at: Mapped[float]
    asked_twice: Mapped[bool] = mapped_column(default=False)
    used_at: Mapped[float | None]


class Order(Base):
    __tablename__ = "orders"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    restaurant_id: Mapped[str] = mapped_column(ForeignKey("restaurants.id"))
    address: Mapped[str]
    total: Mapped[int]
    prep_minutes: Mapped[int]
    eta_minutes: Mapped[int]
    placed_at: Mapped[float]
    cancelled_at: Mapped[float | None]

    restaurant: Mapped[Restaurant] = relationship()
    items: Mapped[list["OrderItem"]] = relationship()


class OrderItem(Base):
    __tablename__ = "order_items"

    order_id: Mapped[int] = mapped_column(ForeignKey("orders.id"), primary_key=True)
    dish_id: Mapped[str] = mapped_column(ForeignKey("dishes.id"), primary_key=True)
    name: Mapped[str]
    price: Mapped[int]  # copied, so a later price change doesn't rewrite old orders
    quantity: Mapped[int]


class Chat(Base):
    __tablename__ = "chats"

    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), primary_key=True)
    messages: Mapped[list[dict]] = mapped_column(JSON)
    avoid: Mapped[list[str]] = mapped_column(JSON)  # allergens mentioned in this chat
