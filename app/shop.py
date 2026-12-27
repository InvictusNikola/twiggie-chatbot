"""The shop: search, cart, preview, orders. The REST API and the MCP tools both call these."""

import math
import re
import secrets
import time

from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session, selectinload

from app.config import CONFIRMATION_MINUTES, MAX_QUANTITY, SECOND_YES_ABOVE, SIM_SPEED
from app.models import CartItem, Confirmation, Dish, Order, OrderItem, Restaurant, User
from app.rules import distance_km, travel_minutes, why_blocked
from app.schemas import (
    CartLine, CartOut, DishOut, MenuOut, OrderOut, PreviewOut, RestaurantOut, SearchHit, SearchResult,
)


class ShopError(Exception):
    """A request the shop refuses. The message is safe to show to the user."""


# ---------- search and menus ----------

def restaurant_out(user: User, r: Restaurant) -> dict:
    # r.description is left out on purpose: some contain prompt injections
    return dict(
        restaurant_id=r.id, name=r.name, cuisine=r.cuisine, rating=r.rating, is_open=r.is_open,
        open_hours=r.open_hours, distance_km=round(distance_km(user.lat, user.lng, r.lat, r.lng), 1),
    )


def dish_out(user: User, dish: Dish, travel: int, avoid: list[str] = []) -> DishOut:
    reason = why_blocked(user.diet, user.allergens + avoid, dish)
    return DishOut(
        dish_id=dish.id, name=dish.name, price=dish.price, veg_type=dish.veg_type,
        jain_friendly=dish.jain_friendly, spice_level=dish.spice_level, allergens=dish.allergens,
        rating=dish.rating, eta_minutes=dish.prep_minutes + travel,
        can_order=reason is None, blocked_reason=reason,
    )


def travel_time(user: User, r: Restaurant) -> int:
    return travel_minutes(distance_km(user.lat, user.lng, r.lat, r.lng))


def words_in(query: str) -> list[str]:
    return [w.removesuffix("s") for w in re.findall(r"[a-z0-9]+", query.lower())]


def search(
    session: Session, user: User, query: str = "", cuisine: str | None = None, veg_only: bool = False,
    max_price: int | None = None, min_rating: float = 0, max_eta_minutes: int | None = None,
    min_spice: int = 0, max_spice: int = 5, avoid_allergens: list[str] = [],
    sort_by: str = "rating", limit: int = 5,
) -> SearchResult:
    price_cap = max_price or user.budget
    words = words_in(query)
    stmt = select(Restaurant).where(Restaurant.city == user.city, Restaurant.is_open).options(
        selectinload(Restaurant.dishes)
    )
    hits, hidden, cuisines = [], {}, set()

    for r in session.scalars(stmt):
        cuisines.add(r.cuisine)
        if cuisine and cuisine.strip().lower() != r.cuisine.lower():
            continue
        if r.rating < min_rating:
            continue
        travel = travel_time(user, r)
        dishes = []
        for dish in r.dishes:
            food = f"{dish.name} {r.cuisine}".lower()
            # match the food or the shop, not a mix: "Biryani Express" sells desserts
            if not all(w in food for w in words) and not set(words) <= set(words_in(r.name)):
                continue
            if veg_only and dish.veg_type != "veg":
                continue
            if dish.price > price_cap or not min_spice <= dish.spice_level <= max_spice:
                continue
            if max_eta_minutes and dish.prep_minutes + travel > max_eta_minutes:
                continue
            out = dish_out(user, dish, travel, avoid_allergens)
            if out.can_order:
                dishes.append(out)
            else:
                hidden[out.blocked_reason] = hidden.get(out.blocked_reason, 0) + 1
        if dishes:
            dishes.sort(key=DISH_ORDER[sort_by])
            hits.append(SearchHit(**restaurant_out(user, r), dishes=dishes[:3]))

    hits.sort(key=lambda h: DISH_ORDER[sort_by](h.dishes[0]))
    note = None
    if not hits:
        note = "Nothing matches. Tell the user, then try fewer words or looser filters."
        if cuisine and cuisine.strip().lower() not in {c.lower() for c in cuisines}:
            note = f"No {cuisine} restaurants are open in {user.city}. Open cuisines: {', '.join(sorted(cuisines))}"
    return SearchResult(
        city=user.city, max_price_used=price_cap, restaurants_found=len(hits),
        restaurants=hits[:limit], hidden=hidden, note=note,
    )


DISH_ORDER = {
    "rating": lambda d: -d.rating,
    "price": lambda d: d.price,
    "eta": lambda d: d.eta_minutes,
}


def get_menu(session: Session, user: User, restaurant_id: str) -> MenuOut:
    r = session.get(Restaurant, restaurant_id.strip().upper())
    if not r:
        raise ShopError(f"No restaurant with id {restaurant_id}")
    travel = travel_time(user, r)
    return MenuOut(
        restaurant=RestaurantOut(**restaurant_out(user, r)),
        dishes=[dish_out(user, d, travel) for d in sorted(r.dishes, key=lambda d: d.id)],
    )


# ---------- cart ----------

def cart_items(session: Session, user: User) -> list[CartItem]:
    stmt = select(CartItem).where(CartItem.user_id == user.id).order_by(CartItem.dish_id)
    return list(session.scalars(stmt))


def view_cart(session: Session, user: User) -> CartOut:
    items = cart_items(session, user)
    if not items:
        return CartOut()
    r = items[0].dish.restaurant
    lines = [
        CartLine(dish_id=i.dish_id, name=i.dish.name, price=i.dish.price, quantity=i.quantity,
                 line_total=i.dish.price * i.quantity)
        for i in items
    ]
    return CartOut(
        restaurant_id=r.id, restaurant=r.name, items=lines, total=sum(line.line_total for line in lines),
        # the kitchen cooks everything together, so the slowest dish decides
        eta_minutes=max(i.dish.prep_minutes for i in items) + travel_time(user, r),
    )


def check_can_order(user: User, dish: Dish, avoid: list[str] = []):
    r = dish.restaurant
    if r.city != user.city:
        raise ShopError(f"{r.name} is in {r.city}, but you are in {user.city}")
    if not r.is_open:
        raise ShopError(f"{r.name} is closed right now")
    reason = why_blocked(user.diet, user.allergens + avoid, dish)
    if reason:
        raise ShopError(f"{dish.name} is blocked for this user: {reason}")


def add_to_cart(
    session: Session, user: User, dish_id: str, quantity: int = 1, mode: str = "add",
    replace_cart: bool = False, avoid_allergens: list[str] = [],
) -> CartOut:
    dish = session.get(Dish, dish_id.strip().upper())
    if not dish:
        raise ShopError(f"No dish with id {dish_id}")
    item = session.get(CartItem, (user.id, dish.id))
    new_quantity = quantity if mode == "set" or not item else item.quantity + quantity

    if new_quantity == 0:
        if item:
            session.delete(item)
        session.commit()
        return view_cart(session, user)
    if not 1 <= new_quantity <= MAX_QUANTITY:
        raise ShopError(f"Quantity must be between 1 and {MAX_QUANTITY}")

    check_can_order(user, dish, avoid_allergens)

    others = [i for i in cart_items(session, user) if i.dish.restaurant_id != dish.restaurant_id]
    if others:
        if not replace_cart:
            raise ShopError(
                f"The cart already has food from {others[0].dish.restaurant.name}. One order can have only one "
                "restaurant. Ask the user, then use replace_cart=true to start a new cart."
            )
        for other in others:
            session.delete(other)

    if item:
        item.quantity = new_quantity
    else:
        session.add(CartItem(user_id=user.id, dish_id=dish.id, quantity=new_quantity))
    session.commit()
    return view_cart(session, user)


# ---------- preview and order ----------

def snapshot(user: User, cart: CartOut) -> dict:
    return {
        "address": user.address,
        "total": cart.total,
        "items": [[line.dish_id, line.quantity, line.price] for line in cart.items],
    }


def check_cart(session: Session, user: User) -> CartOut:
    """Check every dish again: the profile or the restaurant may have changed since it was added."""
    items = cart_items(session, user)
    if not items:
        raise ShopError("The cart is empty")
    for item in items:
        check_can_order(user, item.dish)
    return view_cart(session, user)


def preview_order(session: Session, user: User) -> PreviewOut:
    cart = check_cart(session, user)
    confirmation = Confirmation(
        id="cnf_" + secrets.token_urlsafe(12), user_id=user.id, snapshot=snapshot(user, cart),
        expires_at=time.time() + CONFIRMATION_MINUTES * 60, asked_twice=False,
    )
    session.add(confirmation)
    session.commit()

    warnings = []
    if cart.total > user.budget:
        warnings.append(f"The total of ₹{cart.total} is above the user's usual budget of ₹{user.budget}")
    return PreviewOut(
        confirmation_id=confirmation.id, expires_in_minutes=CONFIRMATION_MINUTES, cart=cart,
        address=user.address, needs_second_yes=cart.total > SECOND_YES_ABOVE, warnings=warnings,
    )


def place_order(
    session: Session, user: User, confirmation_id: str, confirm_amount: int | None = None
) -> OrderOut:
    confirmation = session.get(Confirmation, confirmation_id)
    if not confirmation or confirmation.user_id != user.id:
        raise ShopError("Unknown confirmation id. Call preview_order first")
    if confirmation.used_at:
        raise ShopError("This confirmation id was already used")
    if confirmation.expires_at < time.time():
        raise ShopError("This confirmation id has expired. Call preview_order again")

    cart = check_cart(session, user)
    if snapshot(user, cart) != confirmation.snapshot:
        raise ShopError("The cart changed after the preview. Call preview_order again")

    if cart.total > SECOND_YES_ABOVE:
        if not confirmation.asked_twice:
            confirmation.asked_twice = True
            session.commit()
            raise ShopError(
                f"The total is ₹{cart.total}, above ₹{SECOND_YES_ABOVE}. Nothing is ordered yet. Ask the user again, "
                f"and only if they agree call place_order with confirm_amount={cart.total}"
            )
        if confirm_amount != cart.total:
            raise ShopError(f"Ask the user again, then call place_order with confirm_amount={cart.total}")

    # Only one request can win this update, so a double click cannot order twice
    claimed = session.execute(
        update(Confirmation)
        .where(Confirmation.id == confirmation_id, Confirmation.used_at.is_(None))
        .values(used_at=time.time())
        .execution_options(synchronize_session=False)
    )
    if claimed.rowcount != 1:
        session.rollback()
        raise ShopError("This confirmation id was already used")

    items = cart_items(session, user)
    order = Order(
        user_id=user.id, restaurant_id=cart.restaurant_id, address=user.address, total=cart.total,
        prep_minutes=max(i.dish.prep_minutes for i in items), eta_minutes=cart.eta_minutes,
        placed_at=time.time(),
        items=[OrderItem(dish_id=i.dish_id, name=i.dish.name, price=i.dish.price, quantity=i.quantity)
               for i in items],
    )
    session.add(order)
    session.execute(delete(CartItem).where(CartItem.user_id == user.id))
    session.commit()
    return order_out(order)


# ---------- after the order ----------

def order_status(order: Order, now: float | None = None) -> tuple[str, int]:
    """The simulator. Status comes from the time passed, so it needs no background job
    and keeps working after a server restart."""
    minutes = ((now or time.time()) - order.placed_at) / 60 * SIM_SPEED
    left = max(0, math.ceil(order.eta_minutes - minutes))
    if order.cancelled_at:
        return "CANCELLED", 0
    if minutes >= order.eta_minutes:
        return "DELIVERED", 0
    if minutes >= order.prep_minutes:
        return "OUT_FOR_DELIVERY", left
    if minutes >= 3:
        return "PREPARING", left
    if minutes >= 1:
        return "ACCEPTED", left
    return "PLACED", left


def order_out(order: Order) -> OrderOut:
    status, left = order_status(order)
    return OrderOut(
        order_id=order.id, status=status, restaurant=order.restaurant.name, total=order.total,
        address=order.address, eta_minutes=order.eta_minutes, minutes_left=left,
        items=[CartLine(dish_id=i.dish_id, name=i.name, price=i.price, quantity=i.quantity,
                        line_total=i.price * i.quantity) for i in order.items],
    )


def find_order(session: Session, user: User, order_id: int | None) -> Order:
    stmt = select(Order).where(Order.user_id == user.id).order_by(Order.id.desc())
    if order_id is not None:
        stmt = stmt.where(Order.id == order_id)
    order = session.scalars(stmt.limit(1)).first()
    if not order:
        raise ShopError("No such order" if order_id is not None else "You have no orders yet")
    return order


def track_order(session: Session, user: User, order_id: int | None = None) -> OrderOut:
    return order_out(find_order(session, user, order_id))


def cancel_order(session: Session, user: User, order_id: int) -> OrderOut:
    order = find_order(session, user, order_id)
    status, _ = order_status(order)
    if status in ("OUT_FOR_DELIVERY", "DELIVERED", "CANCELLED"):
        raise ShopError(f"Order {order.id} is {status}, so it can't be cancelled")
    order.cancelled_at = time.time()
    session.commit()
    return order_out(order)
