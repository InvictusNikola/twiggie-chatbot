import json

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import create_user
from app.config import DATA_DIR
from app.models import Dish, Restaurant, User
from app.schemas import Profile


def load_json(filename):
    return json.loads((DATA_DIR / filename).read_text(encoding="utf-8"))


def seed(session: Session) -> bool:
    """Fill an empty database from the dataset. Returns False if it was already filled."""
    if session.scalar(select(Restaurant.id).limit(1)):
        return False

    session.add_all(Restaurant(**row) for row in load_json("restaurants.json"))
    session.flush()  # restaurants must exist before dishes can point to them
    session.add_all(Dish(**row) for row in load_json("dishes.json"))
    session.commit()
    return True


DEMO_USERS = [
    ("veg@twiggy.test", {"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru", "budget": 500}),
    ("jain@twiggy.test", {"diet": "jain", "allergens": [], "city": "Mumbai", "budget": 500}),
    ("nonveg@twiggy.test", {"diet": "nonveg", "allergens": ["shellfish"], "city": "Chennai", "budget": 700}),
]
DEMO_PASSWORD = "twiggy-demo"  # public on purpose, these accounts are listed in the README


def seed_demo_users(session: Session):
    for email, profile in DEMO_USERS:
        if not session.scalar(select(User).where(User.email == email)):
            create_user(session, email, DEMO_PASSWORD, Profile(**profile))
