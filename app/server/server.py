import structlog
from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sns_message_validator import SNSMessageValidator  # type: ignore
from starlette.middleware.body_limit import RequestBodyLimitMiddleware

from api.router import api_router
from contracts.http import problem_responses
from infrastructure.logging.settings import get_logging_settings
from server.access_log import AccessLogMiddleware
from server.configuration import load_host_configuration
from server.lifespan import build_lifespan
from server.problems import install_problem_handler
from server.request_id import RequestIdMiddleware
from server.security.rate_limit import RequestRateLimit
from server.security.settings import get_rate_limit_settings
from server.services import build_replica_rate_limiter

sns_message_validator = SNSMessageValidator()


class ConfigurationError(Exception):
    """Custom exception for configuration errors."""


def create_app() -> FastAPI:
    """Build the application: run the configuration phase once, then wire middleware and routes.

    A missing ENVIRONMENT, an unreadable configuration file or an invalid host slice
    raises here, before any middleware is built. Start with ``uvicorn --factory``.

    uvicorn keeps only the message of a TypeError raised by the factory, so it is logged
    with its traceback here before it propagates.
    """
    try:
        return _build_app()
    except TypeError:
        structlog.get_logger(__name__).critical("app_factory_failed", exc_info=True)
        raise


def _build_app() -> FastAPI:
    configuration = load_host_configuration()
    security_settings = configuration.security

    # Application-level, so it also covers the routes plugins mount at startup.
    rate_limit = RequestRateLimit(get_rate_limit_settings(), build_replica_rate_limiter())
    app = FastAPI(
        lifespan=build_lifespan(configuration),
        dependencies=[Depends(rate_limit)],
        responses=problem_responses(429),
    )
    install_problem_handler(app, max_validation_errors=configuration.server.max_validation_errors)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=security_settings.cors_allowed_origins,
        # Bearer tokens travel in the Authorization header; no cookie or browser credential is needed.
        allow_credentials=False,
        allow_methods=security_settings.cors_allowed_methods,
        allow_headers=security_settings.cors_allowed_headers,
    )
    app.add_middleware(
        RequestBodyLimitMiddleware,
        max_body_size=configuration.server.max_body_bytes,
    )
    logging_settings = get_logging_settings()
    # Just inside the request id: the access event carries the id and times every other layer.
    app.add_middleware(
        AccessLogMiddleware,
        redacted_route_templates=logging_settings.redacted_route_templates,
        user_agent_max_chars=logging_settings.user_agent_max_chars,
    )
    # Added last, so it is outermost: every answer, the body cap's and CORS's included, carries the id.
    app.add_middleware(RequestIdMiddleware, max_chars=configuration.server.request_id_max_chars)
    app.include_router(api_router)
    return app
