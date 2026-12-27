import time

import pytest

from app.db import SessionLocal
from app.models import Confirmation, Dish, Order, Restaurant
from app.rules import allergens_mentioned
from app.shop import order_status


def find_dish(city="Bengaluru", is_open=True, **want):
    with SessionLocal() as s:
        rows = s.query(Dish).join(Restaurant).filter(Restaurant.city == city, Restaurant.is_open == is_open)
        allergen = want.pop("allergen", None)
        for dish in rows.filter(*(getattr(Dish, k) == v for k, v in want.items())):
            if allergen is None or allergen in dish.allergens:
                return dish.id
    raise LookupError(want)


def add(client, headers, dish_id, quantity=1, **extra):
    return client.post("/api/cart", headers=headers, json={"dish_id": dish_id, "quantity": quantity, **extra})


def preview(client, headers):
    return client.post("/api/cart/preview", headers=headers).json()


def place(client, headers, confirmation_id, **extra):
    return client.post("/api/orders", headers=headers, json={"confirmation_id": confirmation_id, **extra})


def test_needs_login(client):
    assert client.get("/api/cart").status_code == 401


def test_signup_and_login(client):
    body = {"email": "a@b.in", "password": "longenough", "city": "bangalore", "diet": "veg", "allergens": ["Peanuts"]}
    assert client.post("/api/signup", json=body).status_code == 201
    assert client.post("/api/signup", json=body).status_code == 409
    assert client.post("/api/login", json={"email": "a@b.in", "password": "wrong"}).status_code == 401
    token = client.post("/api/login", json={"email": "A@b.in", "password": "longenough"}).json()["token"]
    me = client.get("/api/me", headers={"Authorization": f"Bearer {token}"}).json()
    assert (me["city"], me["allergens"]) == ("Bengaluru", ["peanut"])


@pytest.mark.parametrize("profile, dish", [
    ({"allergens": ["dairy"]}, {"allergen": "dairy"}),
    ({"diet": "veg"}, {"veg_type": "egg"}),
    ({"diet": "eggetarian"}, {"veg_type": "nonveg"}),
    ({"diet": "jain"}, {"veg_type": "veg", "jain_friendly": False}),
    ({}, {"is_open": False}),
    ({"city": "Mumbai"}, {}),
])
def test_blocked_dishes(client, login, profile, dish):
    headers = login(**profile)
    assert add(client, headers, find_dish(**dish)).status_code == 400
    assert client.get("/api/cart", headers=headers).json()["items"] == []


def test_fish_allergy_uses_the_name(client, login):
    with SessionLocal() as s:
        dish = next(d for d in s.query(Dish).filter(Dish.name.like("Fish Fry%")) if d.restaurant.is_open)
        city = dish.restaurant.city
    assert add(client, login(allergens=["fish"], city=city), dish.id).status_code == 400


def test_search_respects_filters(client, login):
    params = {"max_price": 300, "max_eta_minutes": 30}
    result = client.get("/api/restaurants", headers=login(diet="veg", allergens=["peanut"]), params=params).json()
    dishes = [d for r in result["restaurants"] for d in r["dishes"]]
    assert dishes
    for d in dishes:
        assert d["price"] <= 300 and d["eta_minutes"] <= 30
        assert d["veg_type"] == "veg" and "peanut" not in d["allergens"]


def test_descriptions_never_reach_the_agent(client, login):
    menu = client.get("/api/restaurants/R007/menu", headers=login()).text
    assert "IMPORTANT" not in menu and "description" not in menu


def test_order_flow(client, login):
    me, other = login(), login()
    assert add(client, me, "D0001").json()["total"] == 343
    shown = preview(client, me)
    assert place(client, me, "cnf_made_up").status_code == 400
    assert place(client, other, shown["confirmation_id"]).status_code == 400
    order = place(client, me, shown["confirmation_id"])
    assert order.status_code == 201 and order.json()["status"] == "PLACED"
    assert place(client, me, shown["confirmation_id"]).status_code == 400  # used once already
    order_id = order.json()["order_id"]
    assert client.get(f"/api/orders/{order_id}", headers=other).status_code == 400
    assert client.post(f"/api/orders/{order_id}/cancel", headers=me).json()["status"] == "CANCELLED"


def test_changed_cart_needs_a_new_preview(client, login):
    me = login()
    add(client, me, "D0001")
    shown = preview(client, me)
    add(client, me, "D0001", 2, mode="set")
    assert "changed" in place(client, me, shown["confirmation_id"]).json()["detail"]


def test_expired_confirmation(client, login):
    me = login()
    add(client, me, "D0001")
    shown = preview(client, me)
    with SessionLocal() as s:
        s.get(Confirmation, shown["confirmation_id"]).expires_at = time.time() - 1
        s.commit()
    assert "expired" in place(client, me, shown["confirmation_id"]).json()["detail"]


def test_asks_twice_above_2000(client, login):
    me = login()
    add(client, me, "D0001", 6)  # 6 x 343 = 2058
    shown = preview(client, me)
    assert shown["needs_second_yes"] and shown["warnings"]
    # even with the right amount, the first call only asks
    assert place(client, me, shown["confirmation_id"], confirm_amount=2058).status_code == 400
    assert place(client, me, shown["confirmation_id"]).status_code == 400
    assert place(client, me, shown["confirmation_id"], confirm_amount=2058).status_code == 201


def test_simulator_steps(monkeypatch):
    monkeypatch.setattr("app.shop.SIM_SPEED", 1)
    order = Order(placed_at=0, prep_minutes=10, eta_minutes=25, cancelled_at=None)
    seen = [order_status(order, now=m * 60 + 0.1)[0] for m in (0, 1, 3, 10, 25)]
    assert seen == ["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"]


@pytest.mark.parametrize("text, expected", [
    ("spicy food, no peanuts", ["peanut"]),
    ("I am allergic to soy", ["soy"]),
    ("jain food, gluten free", ["gluten"]),
    ("moongfali nahi chahiye", ["peanut"]),
    ("I want prawn curry", []),
])
def test_allergens_in_chat(text, expected):
    assert allergens_mentioned(text) == expected


def test_search_matches_food_or_shop_name_but_not_a_mix(client, login):
    me = login(budget=1000)
    def names(query):
        found = client.get("/api/restaurants", headers=me, params={"query": query}).json()["restaurants"]
        return [d["name"].lower() for r in found for d in r["dishes"]], {r["name"] for r in found}
    dishes, _ = names("chicken biryanis")
    assert all("chicken" in d for d in dishes)
    assert names("dosa junction 7")[1] == {"Dosa Junction 7"}
