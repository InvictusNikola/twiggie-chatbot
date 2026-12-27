import pytest
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session

from app.db import Base
from app.models import Dish, Restaurant
from app.seed import seed


@pytest.fixture
def session():
    engine = create_engine("sqlite://")  # in memory, so tests never touch twiggy.db
    Base.metadata.create_all(engine)
    with Session(engine) as s:
        yield s


def count(session, model):
    return session.scalar(select(func.count()).select_from(model))


def test_loads_every_row(session):
    assert seed(session) is True
    assert count(session, Restaurant) == 120
    assert count(session, Dish) == 3000


def test_seeding_twice_does_not_duplicate(session):
    seed(session)
    assert seed(session) is False
    assert count(session, Dish) == 3000


def test_ids_are_kept(session):
    # the contest's own tests call get_menu on R001 and add_to_cart with D0001
    seed(session)
    assert session.get(Dish, "D0001").restaurant.id == "R001"


def test_allergens_come_back_as_a_list(session):
    seed(session)
    dishes = session.scalars(select(Dish)).all()
    peanut = [d for d in dishes if "peanut" in d.allergens]
    assert len(peanut) == 372
