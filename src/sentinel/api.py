"""HTTP API (v1)."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import asynccontextmanager
from typing import Annotated, Literal

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request, Response, status
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from sentinel import __version__, services
from sentinel.config import get_settings
from sentinel.db import Base, make_engine, make_session_factory
from sentinel.ml import load_bundle
from sentinel.models import Tenant
from sentinel.schemas import (
    AlertDetailOut,
    AlertOut,
    AlertPage,
    BulkIn,
    BulkOut,
    DecisionIn,
    ScoreOut,
    TenantSettings,
    TransactionIn,
    TransactionOut,
)

DESCRIPTION = """
Sentinel scores card transactions for fraud risk, explains every score in plain
language and opens alerts for analysts to review. All endpoints under `/v1` are
scoped to the tenant that owns the `X-API-Key`.
"""


def create_app(database_url: str | None = None, bundle=None) -> FastAPI:
    """Build the API. ``bundle`` overrides the model loaded from disk (used in tests)."""
    settings = get_settings()
    engine = make_engine(database_url or settings.database_url)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        Base.metadata.create_all(engine)
        app.state.scorer = bundle or load_bundle(settings.model_path)
        if settings.demo_api_key:
            with app.state.session_factory() as session:
                services.ensure_tenant(session, "Demo", settings.demo_api_key)
        yield
        engine.dispose()

    app = FastAPI(title="Sentinel API", version=__version__, description=DESCRIPTION,
                  lifespan=lifespan)
    app.state.session_factory = make_session_factory(engine)
    _register_routes(app)
    return app


def get_session(request: Request) -> Iterator[Session]:
    session = request.app.state.session_factory()
    try:
        yield session
    finally:
        session.close()


SessionDep = Annotated[Session, Depends(get_session)]


def get_tenant(session: SessionDep,
               x_api_key: Annotated[str | None, Header(alias="X-API-Key")] = None) -> Tenant:
    tenant = services.tenant_by_key(session, x_api_key) if x_api_key else None
    if tenant is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid or missing API key",
                            headers={"WWW-Authenticate": "ApiKey"})
    return tenant


TenantDep = Annotated[Tenant, Depends(get_tenant)]
NOT_FOUND = HTTPException(status.HTTP_404_NOT_FOUND, "Not found")


def _register_routes(app: FastAPI) -> None:
    @app.get("/", include_in_schema=False)
    def root() -> RedirectResponse:
        return RedirectResponse("/docs")

    @app.get("/health", tags=["ops"])
    def health(request: Request) -> dict:
        return {"status": "ok", "model_version": request.app.state.scorer.version}

    @app.post("/v1/transactions/score", response_model=ScoreOut, status_code=201,
              tags=["scoring"], responses={200: {"description": "Duplicate: original result"}})
    def score(body: TransactionIn, request: Request, response: Response, session: SessionDep,
              tenant: TenantDep) -> ScoreOut:
        result, created = services.score_transaction(session, tenant, body,
                                                     request.app.state.scorer)
        if not created:
            response.status_code = status.HTTP_200_OK
        return result

    @app.post("/v1/transactions/score/bulk", response_model=BulkOut, tags=["scoring"])
    def score_bulk(body: BulkIn, request: Request, session: SessionDep,
                   tenant: TenantDep) -> BulkOut:
        scorer = request.app.state.scorer
        return BulkOut(results=[services.score_transaction(session, tenant, tx, scorer)[0]
                                for tx in body.transactions])

    @app.get("/v1/transactions/{tx_id}", response_model=TransactionOut, tags=["scoring"])
    def get_transaction(tx_id: int, session: SessionDep, tenant: TenantDep):
        tx = services.get_transaction(session, tenant, tx_id)
        if tx is None:
            raise NOT_FOUND
        return tx

    @app.get("/v1/alerts", response_model=AlertPage, tags=["alerts"])
    def list_alerts(session: SessionDep, tenant: TenantDep,
                    status_: Annotated[Literal["open", "decided"] | None,
                                       Query(alias="status")] = None,
                    limit: Annotated[int, Query(ge=1, le=100)] = 20,
                    offset: Annotated[int, Query(ge=0)] = 0) -> AlertPage:
        items, total = services.list_alerts(session, tenant, status_, limit, offset)
        return AlertPage(items=[AlertOut.model_validate(a) for a in items], total=total,
                         limit=limit, offset=offset)

    @app.get("/v1/alerts/{alert_id}", response_model=AlertDetailOut, tags=["alerts"])
    def get_alert(alert_id: int, session: SessionDep, tenant: TenantDep):
        alert = services.get_alert(session, tenant, alert_id)
        if alert is None:
            raise NOT_FOUND
        return alert

    @app.post("/v1/alerts/{alert_id}/decision", response_model=AlertOut, tags=["alerts"])
    def decide(alert_id: int, body: DecisionIn, session: SessionDep, tenant: TenantDep):
        alert = services.get_alert(session, tenant, alert_id)
        if alert is None:
            raise NOT_FOUND
        try:
            return services.decide_alert(session, alert, body.decision, body.note)
        except services.AlreadyDecided:
            raise HTTPException(status.HTTP_409_CONFLICT, "Alert already decided") from None

    @app.get("/v1/tenant/settings", response_model=TenantSettings, tags=["tenant"])
    def read_settings(tenant: TenantDep) -> TenantSettings:
        return TenantSettings(alert_threshold=tenant.alert_threshold)

    @app.patch("/v1/tenant/settings", response_model=TenantSettings, tags=["tenant"])
    def update_settings(body: TenantSettings, session: SessionDep,
                        tenant: TenantDep) -> TenantSettings:
        services.update_threshold(session, tenant, body.alert_threshold)
        return TenantSettings(alert_threshold=tenant.alert_threshold)


def get_app() -> FastAPI:
    """Entry point for ``uvicorn sentinel.api:get_app --factory``."""
    return create_app()
