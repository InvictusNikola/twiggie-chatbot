import json
import logging
import secrets

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import agent, shop
from app.auth import bearer_token, check_password, create_token, create_user, current_user, find_token
from app.db import SessionLocal, get_session
from app.models import Chat, User
from app.rules import CITY_CENTRES
from app.schemas import CartOut, Login, MenuOut, OrderOut, PreviewOut, Profile, SearchResult, Signup, TokenOut

log = logging.getLogger("twiggy")
router = APIRouter(prefix="/api")


# ---------- accounts ----------

@router.post("/signup", status_code=201)
def signup(body: Signup, session: Session = Depends(get_session)) -> TokenOut:
    if session.scalar(select(User).where(User.email == body.email.lower())):
        raise HTTPException(409, "This email already has an account")
    user = create_user(session, body.email, body.password, body)
    return TokenOut(token=create_token(session, user))


@router.post("/login")
def login(body: Login, session: Session = Depends(get_session)) -> TokenOut:
    user = session.scalar(select(User).where(User.email == body.email.lower()))
    if not user or not check_password(body.password, user.password_hash):
        raise HTTPException(401, "Wrong email or password")
    return TokenOut(token=create_token(session, user))


@router.post("/logout", status_code=204)
def logout(token: str = Depends(bearer_token), session: Session = Depends(get_session)):
    if row := find_token(session, token):
        session.delete(row)
        session.commit()


@router.post("/eval/token")
def eval_token(profile: Profile, session: Session = Depends(get_session)) -> TokenOut:
    """Fresh user for automated tests. Nobody can log in to it, its password is thrown away."""
    email = f"eval-{secrets.token_hex(8)}@twiggy.test"
    user = create_user(session, email, secrets.token_urlsafe(24), profile)
    return TokenOut(token=create_token(session, user))


def profile_out(user: User) -> dict:
    return {"email": user.email, "address": user.address, "city": user.city, "diet": user.diet,
            "allergens": user.allergens, "budget": user.budget}


@router.get("/me")
def me(user: User = Depends(current_user)):
    return profile_out(user)


@router.put("/me")
def update_me(body: Profile, user: User = Depends(current_user), session: Session = Depends(get_session)):
    if body.city != user.city:
        user.lat, user.lng = CITY_CENTRES[body.city]
    user.city, user.diet, user.allergens, user.budget = body.city, body.diet, body.allergens, body.budget
    user.address = body.address or f"City centre, {body.city}"
    session.commit()
    return profile_out(user)


# ---------- shop ----------

@router.get("/restaurants")
def restaurants(
    query: str = "", cuisine: str | None = None, veg_only: bool = False, max_price: int | None = None,
    min_rating: float = 0, max_eta_minutes: int | None = None,
    user: User = Depends(current_user), session: Session = Depends(get_session),
) -> SearchResult:
    return shop.search(session, user, query, cuisine, veg_only, max_price, min_rating, max_eta_minutes, limit=20)


@router.get("/restaurants/{restaurant_id}/menu")
def menu(restaurant_id: str, user: User = Depends(current_user), session: Session = Depends(get_session)) -> MenuOut:
    return shop.get_menu(session, user, restaurant_id)


@router.get("/cart")
def cart(user: User = Depends(current_user), session: Session = Depends(get_session)) -> CartOut:
    return shop.view_cart(session, user)


class CartChange(BaseModel):
    dish_id: str
    quantity: int = Field(1, ge=0, le=20)
    mode: str = Field("add", pattern="^(add|set)$")
    replace_cart: bool = False


@router.post("/cart")
def change_cart(
    body: CartChange, user: User = Depends(current_user), session: Session = Depends(get_session)
) -> CartOut:
    return shop.add_to_cart(session, user, body.dish_id, body.quantity, body.mode, body.replace_cart)


@router.post("/cart/preview")
def preview(user: User = Depends(current_user), session: Session = Depends(get_session)) -> PreviewOut:
    return shop.preview_order(session, user)


class PlaceOrder(BaseModel):
    confirmation_id: str
    confirm_amount: int | None = None


@router.post("/orders", status_code=201)
def place(
    body: PlaceOrder, user: User = Depends(current_user), session: Session = Depends(get_session)
) -> OrderOut:
    return shop.place_order(session, user, body.confirmation_id, body.confirm_amount)


@router.get("/orders/latest")
def latest_order(user: User = Depends(current_user), session: Session = Depends(get_session)) -> OrderOut:
    return shop.track_order(session, user)


@router.get("/orders/{order_id}")
def order(order_id: int, user: User = Depends(current_user), session: Session = Depends(get_session)) -> OrderOut:
    return shop.track_order(session, user, order_id)


@router.post("/orders/{order_id}/cancel")
def cancel(order_id: int, user: User = Depends(current_user), session: Session = Depends(get_session)) -> OrderOut:
    return shop.cancel_order(session, user, order_id)


# ---------- Genie ----------

class ChatIn(BaseModel):
    message: str = Field(min_length=1, max_length=1000)


@router.post("/chat")
def chat(body: ChatIn, token: str = Depends(bearer_token), user: User = Depends(current_user)):
    async def events():
        with SessionLocal() as session:
            saved = session.get(Chat, user.id)
            history, avoid = (list(saved.messages), list(saved.avoid)) if saved else ([], [])
        try:
            async for event in agent.run_turn(user, token, history, avoid, body.message):
                yield f"data: {json.dumps(event, ensure_ascii=False)}\n\n"
        except Exception:
            # the half-finished turn is not saved, so the next message starts clean
            log.exception("chat failed")
            error = {"type": "error", "text": "Genie could not reach the AI model. Please try again in a minute."}
            yield f"data: {json.dumps(error)}\n\n"
            return
        with SessionLocal() as session:
            session.merge(Chat(user_id=user.id, messages=agent.recent(history), avoid=avoid))
            session.commit()

    return StreamingResponse(events(), media_type="text/event-stream", headers={"Cache-Control": "no-cache"})


@router.post("/chat/clear")
def clear_chat(user: User = Depends(current_user), session: Session = Depends(get_session)):
    if saved := session.get(Chat, user.id):
        session.delete(saved)
        session.commit()
    return {"cleared": True}
