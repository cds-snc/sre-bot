"""The edge probe's authentication rule: which dependency trees count as authenticated.

Routes are declared on a bare FastAPI app and their dependants handed to the
same helper the probe subprocess uses, so the rule is tested without the plugin
inventory. A route counts when its tree holds get_current_user, or a dependency
returning ActorReference with an HTTPBearer scheme under it; a dependency that
merely returns an ActorReference without reading a bearer credential does not.
"""

from typing import Annotated

import pytest
import svcs
from fastapi import Depends, FastAPI, Security
from fastapi.routing import APIRoute
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from contracts.security import ActorKind, ActorReference, Authenticator
from infrastructure.security import get_current_user
from infrastructure.security.models import User
from tests.unit.server.edge_route_probe import dependant_authenticates

pytestmark = pytest.mark.unit

_bearer = HTTPBearer(auto_error=False)
_ANONYMOUS = ActorReference(ActorKind.USER, "urn:test", "anonymous")


async def current_actor(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
    services: svcs.fastapi.DepContainer,
) -> ActorReference:
    authenticator = await services.aget(Authenticator)
    result = await authenticator.authenticate(credentials.credentials if credentials else "")
    assert result.data is not None
    return result.data


async def made_up_actor() -> ActorReference:
    return _ANONYMOUS


async def nested_actor(actor: Annotated[ActorReference, Depends(current_actor)]) -> str:
    return actor.subject


def _routes() -> dict[str, APIRoute]:
    app = FastAPI()

    @app.get("/contract")
    async def contract(actor: Annotated[ActorReference, Depends(current_actor)]) -> str:
        return actor.subject

    @app.get("/nested")
    async def nested(subject: Annotated[str, Depends(nested_actor)]) -> str:
        return subject

    @app.get("/legacy")
    def legacy(user: Annotated[User, Security(get_current_user)]) -> str:
        return user.user_id

    @app.get("/made-up")
    async def made_up(actor: Annotated[ActorReference, Depends(made_up_actor)]) -> str:
        return actor.subject

    @app.get("/open")
    async def open_route() -> str:
        return "ok"

    return {route.path: route for route in app.routes if isinstance(route, APIRoute)}


@pytest.mark.parametrize("path", ["/contract", "/nested", "/legacy"])
def test_a_route_reading_the_caller_through_an_authenticated_dependency_counts(path: str) -> None:
    assert dependant_authenticates(_routes()[path].dependant)


@pytest.mark.parametrize("path", ["/made-up", "/open"])
def test_a_route_without_a_bearer_backed_actor_does_not_count(path: str) -> None:
    assert not dependant_authenticates(_routes()[path].dependant)
