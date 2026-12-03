"""HTTP API (v1)."""

from __future__ import annotations

import hashlib
import math
import mimetypes
import os
import random
import time
from collections.abc import Iterator
from contextlib import asynccontextmanager
from importlib import resources
from typing import Annotated, Literal

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request, Response, status
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text
from sqlalchemy.orm import Session

from sentinel import __version__, auth, services
from sentinel.config import get_settings
from sentinel.db import make_engine, make_session_factory
from sentinel.llm import build_narrator
from sentinel.migrate import run_migrations
from sentinel.ml import load_bundle
from sentinel.models import Tenant
from sentinel.schemas import (
    AlertDetailOut,
    AlertOut,
    AlertPage,
    AnalystCreated,
    AnalystIn,
    AnalystOut,
    AuditPage,
    BulkIn,
    BulkOut,
    DecisionIn,
    InvestigationOut,
    LoginIn,
    MeOut,
    PolicyDocumentOut,
    PolicyIn,
    PolicySearchHit,
    PolicySearchOut,
    ScoreOut,
    SeedIn,
    SeedOut,
    SessionOut,
    SetupPasswordIn,
    SetupTokenOut,
    StatsOut,
    TenantSettings,
    TransactionIn,
    TransactionOut,
)
from sentinel.security import PasswordRejected, hash_api_key

DESCRIPTION = """
Sentinel scores card transactions for fraud risk, explains every score in plain
language and opens alerts for analysts to review. All endpoints under `/v1` are
scoped to the caller's tenant. Integrations send `X-API-Key`; people sign in with
email and password at `/v1/auth/login` and send `Authorization: Bearer <session>`.
"""


def create_app(database_url: str | None = None, bundle=None, narrator=None) -> FastAPI:
    """Build the API. ``bundle`` and ``narrator`` override the defaults (used in tests)."""
    settings = get_settings()
    engine = make_engine(database_url or settings.database_url)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        run_migrations(engine)
        app.state.scorer = bundle or load_bundle(settings.model_path)
        if settings.demo_api_key:
            with app.state.session_factory() as session:
                services.ensure_tenant(session, "Demo", settings.demo_api_key)
        yield
        engine.dispose()

    app = FastAPI(title="Sentinel API", version=__version__, description=DESCRIPTION,
                  lifespan=lifespan)
    app.state.session_factory = make_session_factory(engine)
    app.state.narrator = narrator or build_narrator(settings)
    app.state.demo_api_key = settings.demo_api_key
    app.state.demo_key_hash = hash_api_key(settings.demo_api_key) if settings.demo_api_key else None
    app.state.last_seed = {}  # tenant id -> monotonic time of the last seed (per process)

    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        if request.url.path.startswith("/app"):
            response.headers["Content-Security-Policy"] = CSP
            response.headers["Referrer-Policy"] = "no-referrer"
        return response

    _register_routes(app)
    _register_app_routes(app, settings)
    web_dir = resources.files("sentinel").joinpath("web")
    app.mount("/app", StaticFiles(directory=str(web_dir), html=True), name="app")
    return app


mimetypes.add_type("font/woff2", ".woff2")
mimetypes.add_type("application/manifest+json", ".webmanifest")

CSP = ("default-src 'self'; script-src 'self'; style-src 'self'; font-src 'self'; "
       "img-src 'self' data:; connect-src 'self'; worker-src 'self'; manifest-src 'self'; "
       "frame-ancestors 'none'; base-uri 'none'; form-action 'self'")


def _web_file(name: str) -> bytes:
    return resources.files("sentinel").joinpath("web", name).read_bytes()


def shell_version() -> str:
    """Changes whenever the app shell changes, so installed apps drop stale caches."""
    return "-".join(hashlib.sha256(_web_file(n)).hexdigest()[:8]
                    for n in ("app.js", "app.css", "index.html"))


def _register_app_routes(app: FastAPI, settings) -> None:
    """Installable app: manifest, service worker and Android asset links (feature 006)."""
    sw_source = _web_file("sw.js").decode("utf-8").replace("__VERSION__", shell_version())

    @app.get("/app/sw.js", include_in_schema=False)
    def service_worker() -> Response:
        return Response(sw_source, media_type="text/javascript",
                        headers={"Cache-Control": "no-cache"})

    @app.get("/app/manifest.webmanifest", include_in_schema=False)
    def manifest() -> Response:
        return Response(_web_file("manifest.webmanifest"), media_type="application/manifest+json")

    @app.get("/.well-known/assetlinks.json", include_in_schema=False)
    def assetlinks() -> JSONResponse:
        if not (settings.android_package and settings.android_sha256):
            raise NOT_FOUND
        return JSONResponse([{
            "relation": ["delegate_permission/common.handle_all_urls"],
            "target": {"namespace": "android_app", "package_name": settings.android_package,
                       "sha256_cert_fingerprints": [
                           fp.strip() for fp in settings.android_sha256.split(",") if fp.strip()]},
        }])


def get_session(request: Request) -> Iterator[Session]:
    session = request.app.state.session_factory()
    try:
        yield session
    finally:
        session.close()


SessionDep = Annotated[Session, Depends(get_session)]


def bearer_token(authorization: str | None) -> str | None:
    if not authorization:
        return None
    scheme, _, token = authorization.partition(" ")
    return token.strip() or None if scheme.lower() == "bearer" else None


def get_principal(session: SessionDep,
                  x_api_key: Annotated[str | None, Header(alias="X-API-Key")] = None,
                  authorization: Annotated[str | None, Header()] = None
                  ) -> services.Principal:
    """Machines send ``X-API-Key``; people send ``Authorization: Bearer <session>``."""
    token = bearer_token(authorization)
    if x_api_key and token:
        raise HTTPException(status.HTTP_400_BAD_REQUEST,
                            "Send either an API key or a session, not both.")
    principal = None
    if x_api_key:
        principal = services.principal_by_key(session, x_api_key)
    elif token:
        found = auth.analyst_by_session(session, token)
        principal = services.principal_for(*found) if found else None
    if principal is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED,
                            "Sign in again: the API key or session is missing, invalid or "
                            "expired.", headers={"WWW-Authenticate": "Bearer"})
    return principal


PrincipalDep = Annotated[services.Principal, Depends(get_principal)]


def get_tenant(principal: PrincipalDep) -> Tenant:
    return principal.tenant


def require_admin(principal: PrincipalDep) -> services.Principal:
    if principal.role != "admin":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "This action needs the admin role.")
    return principal


TenantDep = Annotated[Tenant, Depends(get_tenant)]
AdminDep = Annotated[services.Principal, Depends(require_admin)]
NOT_FOUND = HTTPException(status.HTTP_404_NOT_FOUND, "Not found")
SEED_INTERVAL_SECONDS = 60


def is_demo(request: Request, tenant: Tenant) -> bool:
    return request.app.state.demo_key_hash == tenant.api_key_hash


def forbid_on_demo(request: Request, tenant: Tenant) -> None:
    """The demo tenant is shared by every visitor: its configuration is read-only."""
    if is_demo(request, tenant):
        raise HTTPException(status.HTTP_403_FORBIDDEN,
                            "Not available on the shared demo tenant: settings and policies "
                            "are read-only so the demo works for every visitor.")


def sample_data_allowed(request: Request, tenant: Tenant) -> bool:
    return is_demo(request, tenant) or os.getenv("SENTINEL_ALLOW_SAMPLE_DATA", "").lower() in {
        "1", "true", "yes"}


def _register_routes(app: FastAPI) -> None:
    @app.get("/", include_in_schema=False)
    def root() -> RedirectResponse:
        return RedirectResponse("/app/")

    @app.get("/demo-info", include_in_schema=False)
    def demo_info(request: Request) -> dict:
        if not request.app.state.demo_api_key:
            raise NOT_FOUND
        return {"api_key": request.app.state.demo_api_key}

    @app.get("/health", tags=["ops"])
    def health(request: Request):
        version = request.app.state.scorer.version
        try:
            with request.app.state.session_factory() as session:
                session.execute(text("SELECT 1"))
        except Exception:
            return JSONResponse({"status": "degraded", "model_version": version,
                                 "database": "unreachable"}, status_code=503)
        return {"status": "ok", "model_version": version}

    @app.post("/v1/transactions/score", response_model=ScoreOut, status_code=201,
              tags=["scoring"], responses={200: {"description": "Duplicate: original result"}})
    def score(body: TransactionIn, request: Request, response: Response, session: SessionDep,
              tenant: TenantDep, admin: AdminDep) -> ScoreOut:
        result, created = services.score_transaction(session, tenant, body,
                                                     request.app.state.scorer)
        if not created:
            response.status_code = status.HTTP_200_OK
        return result

    @app.post("/v1/transactions/score/bulk", response_model=BulkOut, tags=["scoring"])
    def score_bulk(body: BulkIn, request: Request, session: SessionDep,
                   tenant: TenantDep, admin: AdminDep) -> BulkOut:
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
        return AlertPage(items=[AlertDetailOut.model_validate(a) for a in items], total=total,
                         limit=limit, offset=offset)

    @app.get("/v1/alerts/{alert_id}", response_model=AlertDetailOut, tags=["alerts"])
    def get_alert(alert_id: int, session: SessionDep, tenant: TenantDep):
        alert = services.get_alert(session, tenant, alert_id)
        if alert is None:
            raise NOT_FOUND
        return alert

    @app.post("/v1/alerts/{alert_id}/decision", response_model=AlertOut, tags=["alerts"])
    def decide(alert_id: int, body: DecisionIn, session: SessionDep, tenant: TenantDep,
               principal: PrincipalDep):
        alert = services.get_alert(session, tenant, alert_id)
        if alert is None:
            raise NOT_FOUND
        try:
            return services.decide_alert(session, alert, body.decision, body.note, by=principal)
        except services.AlreadyDecided:
            raise HTTPException(status.HTTP_409_CONFLICT, "Alert already decided") from None

    @app.post("/v1/alerts/{alert_id}/investigate", response_model=InvestigationOut,
              tags=["investigations"])
    def investigate(alert_id: int, request: Request, session: SessionDep, tenant: TenantDep,
                    principal: PrincipalDep):
        alert = services.get_alert(session, tenant, alert_id)
        if alert is None:
            raise NOT_FOUND
        return services.investigate_alert(session, tenant, alert, request.app.state.narrator,
                                          by=principal)

    @app.get("/v1/alerts/{alert_id}/investigation", response_model=InvestigationOut,
             tags=["investigations"])
    def get_investigation(alert_id: int, session: SessionDep, tenant: TenantDep):
        record = services.get_investigation(session, tenant, alert_id)
        if record is None:
            raise NOT_FOUND
        return record

    @app.get("/v1/policies", response_model=list[PolicyDocumentOut], tags=["policies"])
    def list_policies(session: SessionDep, tenant: TenantDep) -> list[PolicyDocumentOut]:
        default = PolicyDocumentOut(id=None, title="Sentinel default card fraud policy pack",
                                    source="default", sections=len(services.DEFAULT_PACK),
                                    created_at=None)
        own = [PolicyDocumentOut(id=d.id, title=d.title, source="tenant",
                                 sections=len(d.sections), created_at=d.created_at)
               for d in services.list_policies(session, tenant)]
        return [default, *own]

    @app.post("/v1/policies", response_model=PolicyDocumentOut, status_code=201,
              tags=["policies"])
    def add_policy(body: PolicyIn, request: Request, session: SessionDep,
                   tenant: TenantDep, admin: AdminDep) -> PolicyDocumentOut:
        forbid_on_demo(request, tenant)
        try:
            doc = services.add_policy(session, tenant, body.title, body.content, by=admin)
        except services.NoSections as exc:
            raise HTTPException(422, str(exc)) from None
        return PolicyDocumentOut(id=doc.id, title=doc.title, source="tenant",
                                 sections=len(doc.sections), created_at=doc.created_at)

    @app.delete("/v1/policies/{doc_id}", status_code=204, tags=["policies"])
    def delete_policy(doc_id: int, request: Request, session: SessionDep,
                      tenant: TenantDep, admin: AdminDep) -> Response:
        forbid_on_demo(request, tenant)
        if not services.delete_policy(session, tenant, doc_id, by=admin):
            raise NOT_FOUND
        return Response(status_code=204)

    @app.get("/v1/policies/search", response_model=PolicySearchOut, tags=["policies"])
    def search_policies(session: SessionDep, tenant: TenantDep,
                        q: Annotated[str, Query(min_length=1, max_length=500)],
                        limit: Annotated[int, Query(ge=1, le=20)] = 5) -> PolicySearchOut:
        hits = services.search_policies(session, tenant, q, limit)
        return PolicySearchOut(query=q, results=[
            PolicySearchHit(section_id=s.section_id, title=s.title,
                            excerpt=s.text[:280], score=score,
                            source="default" if s.document_id is None else "tenant",
                            document_id=s.document_id) for s, score in hits])

    @app.get("/v1/stats", response_model=StatsOut, tags=["tenant"])
    def get_stats(session: SessionDep, tenant: TenantDep) -> dict:
        return services.stats(session, tenant)

    @app.post("/v1/demo/seed", response_model=SeedOut, status_code=201, tags=["demo"])
    def seed(request: Request, session: SessionDep, tenant: TenantDep, admin: AdminDep,
             body: SeedIn | None = None) -> dict:
        body = body or SeedIn()
        if not sample_data_allowed(request, tenant):
            raise HTTPException(status.HTTP_403_FORBIDDEN,
                                "Sample data is only available on the demo tenant, or when "
                                "SENTINEL_ALLOW_SAMPLE_DATA=true for local development.")
        last = request.app.state.last_seed.get(tenant.id)
        now = time.monotonic()
        if last is not None and now - last < SEED_INTERVAL_SECONDS:
            wait = math.ceil(SEED_INTERVAL_SECONDS - (now - last))
            raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS,
                                f"Sample data was just loaded. Try again in {wait} seconds.",
                                headers={"Retry-After": str(wait)})
        request.app.state.last_seed[tenant.id] = now
        try:
            return services.seed_demo(session, tenant, request.app.state.scorer,
                                      body.customers, body.days, random.randint(1, 10**6),
                                      by=admin)
        except services.SeedLimitReached:
            raise HTTPException(status.HTTP_409_CONFLICT,
                                f"Sample activity is limited to tenants with fewer than "
                                f"{services.SEED_TX_LIMIT:,} transactions") from None

    @app.get("/v1/me", response_model=MeOut, tags=["accounts"])
    def me(request: Request, principal: PrincipalDep) -> MeOut:
        return MeOut(actor=principal.actor, role=principal.role, tenant=principal.tenant.name,
                     demo=is_demo(request, principal.tenant))

    @app.post("/v1/analysts", response_model=AnalystCreated, status_code=201, tags=["accounts"])
    def create_analyst(body: AnalystIn, request: Request, session: SessionDep,
                       tenant: TenantDep, admin: AdminDep) -> AnalystCreated:
        forbid_on_demo(request, tenant)
        try:
            analyst, key, setup_token = services.create_analyst(
                session, tenant, body.name, body.role, by=admin, email=body.email)
        except services.EmailTaken:
            raise HTTPException(status.HTTP_409_CONFLICT,
                                "That email already has an account.") from None
        return AnalystCreated(**AnalystOut.model_validate(analyst).model_dump(), api_key=key,
                              setup_token=setup_token)

    @app.post("/v1/analysts/{analyst_id}/reset-password", response_model=SetupTokenOut,
              tags=["accounts"])
    def reset_password(analyst_id: int, request: Request, session: SessionDep,
                       tenant: TenantDep, admin: AdminDep) -> SetupTokenOut:
        forbid_on_demo(request, tenant)
        try:
            token = services.reset_password(session, tenant, analyst_id, by=admin)
        except ValueError as e:
            raise HTTPException(status.HTTP_409_CONFLICT, str(e)) from None
        if token is None:
            raise NOT_FOUND
        return SetupTokenOut(setup_token=token)

    def who(session: Session, analyst) -> services.Principal:
        return services.principal_for(analyst, session.get(Tenant, analyst.tenant_id))

    def session_out(session: Session, analyst, token: str) -> SessionOut:
        tenant = session.get(Tenant, analyst.tenant_id)
        return SessionOut(session_token=token, actor=analyst.name, role=analyst.role,
                          tenant=tenant.name,
                          idle_minutes=int(auth.SESSION_IDLE.total_seconds() // 60),
                          max_hours=int(auth.SESSION_MAX.total_seconds() // 3600))

    @app.post("/v1/auth/login", response_model=SessionOut, tags=["sign-in"])
    def login(body: LoginIn, session: SessionDep):
        try:
            analyst, token = auth.login(session, body.email, body.password)
        except auth.AuthError as e:
            return JSONResponse({"detail": e.message}, status_code=e.status,
                                headers={"Retry-After": str(e.retry_after)})
        if token is None:
            if analyst is not None:
                services.audit(session, who(session, analyst),
                               "auth.login_failed", "analyst", analyst.id)
            session.commit()
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, auth.BAD_LOGIN)
        auth.prune_failures(session)
        services.audit(session, who(session, analyst),
                       "auth.login", "analyst", analyst.id)
        session.commit()
        return session_out(session, analyst, token)

    @app.post("/v1/auth/setup-password", response_model=SessionOut, tags=["sign-in"])
    def setup_password(body: SetupPasswordIn, session: SessionDep):
        try:
            analyst, token = auth.set_password_with_token(session, body.token, body.password)
        except auth.AuthError as e:
            session.rollback()
            raise HTTPException(e.status, e.message) from None
        except PasswordRejected as e:
            session.rollback()
            raise HTTPException(422, str(e)) from None
        services.audit(session, who(session, analyst),
                       "auth.password_set", "analyst", analyst.id)
        session.commit()
        return session_out(session, analyst, token)

    @app.post("/v1/auth/logout", status_code=204, tags=["sign-in"])
    def logout(session: SessionDep, principal: PrincipalDep,
               authorization: Annotated[str | None, Header()] = None) -> Response:
        token = bearer_token(authorization)
        if token:
            auth.logout(session, token)
            services.audit(session, principal, "auth.logout", "analyst", principal.analyst_id)
            session.commit()
        return Response(status_code=204)

    @app.get("/v1/analysts", response_model=list[AnalystOut], tags=["accounts"])
    def list_analysts(session: SessionDep, tenant: TenantDep, admin: AdminDep):
        return services.list_analysts(session, tenant)

    @app.delete("/v1/analysts/{analyst_id}", status_code=204, tags=["accounts"])
    def deactivate_analyst(analyst_id: int, session: SessionDep, tenant: TenantDep,
                           admin: AdminDep) -> Response:
        if not services.deactivate_analyst(session, tenant, analyst_id, by=admin):
            raise NOT_FOUND
        return Response(status_code=204)

    @app.get("/v1/audit", response_model=AuditPage, tags=["accounts"])
    def list_audit(session: SessionDep, tenant: TenantDep, admin: AdminDep,
                   limit: Annotated[int, Query(ge=1, le=200)] = 50,
                   offset: Annotated[int, Query(ge=0)] = 0) -> AuditPage:
        items, total = services.list_audit(session, tenant, limit, offset)
        return AuditPage(items=items, total=total, limit=limit, offset=offset)

    @app.get("/v1/tenant/settings", response_model=TenantSettings, tags=["tenant"])
    def read_settings(tenant: TenantDep) -> TenantSettings:
        return TenantSettings(alert_threshold=tenant.alert_threshold)

    @app.patch("/v1/tenant/settings", response_model=TenantSettings, tags=["tenant"])
    def update_settings(body: TenantSettings, request: Request, session: SessionDep,
                        tenant: TenantDep, admin: AdminDep) -> TenantSettings:
        forbid_on_demo(request, tenant)
        services.update_threshold(session, tenant, body.alert_threshold, by=admin)
        return TenantSettings(alert_threshold=tenant.alert_threshold)


def get_app() -> FastAPI:
    """Entry point for ``uvicorn sentinel.api:get_app --factory``."""
    return create_app()
