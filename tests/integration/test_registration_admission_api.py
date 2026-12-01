import uuid

from sqlalchemy import select

from src.app import app
from src.models.activities import Registration, RegistrationStatusHistory
from tests.activity_helpers import Bearer, published, sign_up, user
from tests.conftest import ApiContext
from tests.role_helpers import give, join, new_role, open_org


def status_of(registration_id: str) -> str:
    with app.state.engine.connect() as connection:
        status = connection.scalar(
            select(Registration.status).where(
                Registration.registration_id == uuid.UUID(registration_id)
            )
        )
    assert isinstance(status, str)
    return status


def transitions(registration_id: str) -> list[tuple[str | None, str]]:
    with app.state.engine.connect() as connection:
        rows = connection.execute(
            select(
                RegistrationStatusHistory.from_status,
                RegistrationStatusHistory.to_status,
            )
            .where(
                RegistrationStatusHistory.registration_id == uuid.UUID(registration_id)
            )
            .order_by(RegistrationStatusHistory.history_id)
        ).all()
    return [(from_status, to_status) for from_status, to_status in rows]


def test_reviewers_are_approved_but_others_stay_pending(
    api: ApiContext, bearer: Bearer
) -> None:
    owner, _ = user(api, bearer, "owner")
    manager, manager_id = user(api, bearer, "manager")
    plain, plain_id = user(api, bearer, "plain")
    outsider, _ = user(api, bearer, "outsider")
    slug = open_org(api, owner)
    join(api, slug, manager)
    join(api, slug, plain)
    reviewer = new_role(api, slug, owner, "Reviewers", "activities.registrations")
    member = new_role(api, slug, owner, "Posters", "posts.pin")
    give(api, slug, owner, manager_id, reviewer["id"])
    give(api, slug, owner, plain_id, member["id"])
    activity = published(api, owner, slug, requires_approval=True)

    results = {
        "owner": sign_up(api, owner, activity["id"]),
        "manager": sign_up(api, manager, activity["id"]),
        "plain": sign_up(api, plain, activity["id"]),
        "outsider": sign_up(api, outsider, activity["id"]),
    }

    assert results["owner"]["status"] == "approved"
    assert results["manager"]["status"] == "approved"
    assert results["plain"]["status"] == "pending"
    assert results["outsider"]["status"] == "pending"
    for name, expected in (
        ("owner", "approved"),
        ("manager", "approved"),
        ("plain", "pending"),
        ("outsider", "pending"),
    ):
        registration_id = results[name]["id"]
        assert status_of(registration_id) == expected
        assert transitions(registration_id)[0] == (None, expected)


def test_waitlist_promotion_rechecks_review_permission(
    api: ApiContext, bearer: Bearer
) -> None:
    owner, _ = user(api, bearer, "owner")
    manager, manager_id = user(api, bearer, "manager")
    occupant, _ = user(api, bearer, "occupant")
    volunteer, _ = user(api, bearer, "volunteer")
    slug = open_org(api, owner)
    join(api, slug, manager)
    reviewer = new_role(api, slug, owner, "Reviewers", "activities.registrations")
    give(api, slug, owner, manager_id, reviewer["id"])
    activity = published(api, owner, slug, max_participants=1, requires_approval=True)

    taken = sign_up(api, occupant, activity["id"])
    manager_result = sign_up(api, manager, activity["id"])
    volunteer_result = sign_up(api, volunteer, activity["id"])

    assert taken["status"] == "pending"
    assert manager_result["status"] == "waitlisted"
    assert volunteer_result["status"] == "waitlisted"

    cancelled = api.client.delete(f"/registrations/{taken['id']}", headers=occupant)
    assert cancelled.status_code == 204

    manager_mine = api.client.get("/registrations/mine", headers=manager).json()
    assert manager_mine[0]["status"] == "approved"
    assert status_of(manager_result["id"]) == "approved"
    assert ("waitlisted", "approved") in transitions(manager_result["id"])

    rejected = api.client.post(
        f"/registrations/{manager_result['id']}/reject", headers=owner, json={}
    )
    assert rejected.status_code == 204

    volunteer_mine = api.client.get("/registrations/mine", headers=volunteer).json()
    assert volunteer_mine[0]["status"] == "pending"
    assert status_of(volunteer_result["id"]) == "pending"
    assert ("waitlisted", "pending") in transitions(volunteer_result["id"])
