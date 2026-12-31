import os, logging, uuid, time, json
from contextlib import asynccontextmanager
from ipaddress import ip_address
from uuid import UUID
from collections import OrderedDict, deque
from datetime import datetime, timezone, timedelta
from fastapi import BackgroundTasks, FastAPI, Depends, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response
from starlette.exceptions import HTTPException as StarletteHTTPException
from pydantic import BaseModel, EmailStr, Field, ConfigDict, field_validator
from sqlalchemy.orm import Session
from sqlalchemy import select, func
from .database import get_db
from .models import (
    AuditLog,
    Deployment,
    Incident,
    IncidentEvent,
    RefreshToken,
    Service,
    User,
)
from .security import (
    REFRESH_TOKEN_EXPIRE_DAYS,
    create_token,
    current_user,
    generate_refresh_token,
    hash_password,
    hash_refresh_token,
    require_roles,
    verify_password,
)
from .ai.service import AIProviderError, AIRequest, generate_incident_draft

from prometheus_client import Counter, Histogram, CONTENT_TYPE_LATEST, generate_latest

REQUESTS = Counter(
    "opspilot_http_requests_total", "HTTP requests", ["method", "path", "status"]
)
LATENCY = Histogram(
    "opspilot_http_request_duration_seconds",
    "HTTP request duration",
    ["method", "path"],
)
logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"), format="%(message)s")
logger = logging.getLogger("opspilot")
RATE_BUCKETS = OrderedDict()
MAX_RATE_BUCKETS = 10_000
RATE_LIMITS = {
    "/api/auth/login": (10, 60),
    "/api/auth/refresh": (30, 60),
    "/ai-summary": (20, 60),
    "/ai-summary/jobs": (20, 60),
}
DASHBOARD_CACHE: dict[str, tuple[float, dict]] = {}
DASHBOARD_CACHE_TTL_SECONDS = float(os.getenv("DASHBOARD_CACHE_TTL_SECONDS", "10"))
AI_JOBS: OrderedDict[str, dict] = OrderedDict()
MAX_AI_JOBS = 200


def invalidate_dashboard_cache() -> None:
    DASHBOARD_CACHE.clear()


def record_audit(
    db: Session,
    request: Request | None,
    actor: User | None,
    action: str,
    resource_type: str,
    resource_id: str | UUID | None = None,
    details: dict | None = None,
) -> None:
    db.add(
        AuditLog(
            actor_id=actor.id if actor else None,
            actor_email=actor.email if actor else None,
            action=action,
            resource_type=resource_type,
            resource_id=str(resource_id) if resource_id is not None else None,
            details_json=json.dumps(details or {}, separators=(",", ":")),
            request_id=getattr(request.state, "request_id", None) if request else None,
        )
    )


def _issue_refresh_token(
    db: Session, user: User, family_id: UUID | None = None
) -> tuple[str, RefreshToken]:
    raw_token, token_hash = generate_refresh_token()
    row = RefreshToken(
        user_id=user.id,
        family_id=family_id or uuid.uuid4(),
        token_hash=token_hash,
        expires_at=datetime.now(timezone.utc)
        + timedelta(days=REFRESH_TOKEN_EXPIRE_DAYS),
    )
    db.add(row)
    db.flush()
    return raw_token, row


def _revoke_token_family(db: Session, family_id: UUID) -> None:
    now = datetime.now(timezone.utc)
    tokens = db.scalars(
        select(RefreshToken).where(
            RefreshToken.family_id == family_id, RefreshToken.revoked_at.is_(None)
        )
    ).all()
    for item in tokens:
        item.revoked_at = now


def _as_utc(value: datetime) -> datetime:
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value


def request_client_key(request: Request) -> str:
    remote = request.client.host if request.client else "unknown"
    if os.getenv("TRUST_PROXY_HEADERS", "false").lower() not in {"1", "true", "yes"}:
        return remote
    candidate = request.headers.get("x-real-ip", "").strip()
    if not candidate:
        forwarded = request.headers.get("x-forwarded-for", "")
        candidate = forwarded.rsplit(",", 1)[-1].strip()
    try:
        return str(ip_address(candidate))
    except ValueError:
        return remote


@asynccontextmanager
async def lifespan(application: FastAPI):
    del application
    startup()
    yield


app = FastAPI(
    title="OpsPilot API",
    version="1.0.0",
    description="AI-assisted incident and deployment operations portal",
    lifespan=lifespan,
)
origins = [
    origin.strip()
    for origin in os.getenv(
        "CORS_ORIGINS", "http://localhost:5173,http://localhost:8080"
    ).split(",")
    if origin.strip()
]
app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=False,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
    allow_headers=["Authorization", "Content-Type", "X-Request-ID"],
)


@app.middleware("http")
async def request_context(request: Request, call_next):
    supplied_request_id = request.headers.get("X-Request-ID", "")
    if (
        supplied_request_id
        and len(supplied_request_id) <= 100
        and all(
            character.isascii() and (character.isalnum() or character in "-_.:")
            for character in supplied_request_id
        )
    ):
        request_id = supplied_request_id
    else:
        request_id = str(uuid.uuid4())
    request.state.request_id = request_id
    started = time.perf_counter()
    limit_rule = next(
        (
            rule
            for suffix, rule in RATE_LIMITS.items()
            if request.url.path.endswith(suffix)
        ),
        None,
    )
    if limit_rule:
        limit, window = limit_rule
        bucket_name = next(
            suffix
            for suffix, rule in RATE_LIMITS.items()
            if rule == limit_rule and request.url.path.endswith(suffix)
        )
        bucket_key = (request_client_key(request), bucket_name)
        bucket = RATE_BUCKETS.pop(bucket_key, deque())
        RATE_BUCKETS[bucket_key] = bucket
        if len(RATE_BUCKETS) > MAX_RATE_BUCKETS:
            RATE_BUCKETS.popitem(last=False)
        now = time.monotonic()
        while bucket and now - bucket[0] > window:
            bucket.popleft()
        if len(bucket) >= limit:
            if bucket_name == "/api/auth/login":
                route_path = "/api/auth/login"
            elif bucket_name == "/api/auth/refresh":
                route_path = "/api/auth/refresh"
            elif bucket_name == "/ai-summary/jobs":
                route_path = "/api/incidents/{incident_id}/ai-summary/jobs"
            else:
                route_path = "/api/incidents/{incident_id}/ai-summary"
            REQUESTS.labels(request.method, route_path, "429").inc()
            LATENCY.labels(request.method, route_path).observe(
                time.perf_counter() - started
            )
            logger.info(
                json.dumps(
                    {
                        "event": "http_request",
                        "request_id": request_id,
                        "user_id": None,
                        "incident_id": None,
                        "method": request.method,
                        "route": route_path,
                        "status": 429,
                    },
                    separators=(",", ":"),
                )
            )
            return JSONResponse(
                status_code=429,
                content={
                    "error": {
                        "code": "rate_limited",
                        "message": "Too many requests; retry later",
                        "request_id": request_id,
                    }
                },
                headers={"X-Request-ID": request_id},
            )
        bucket.append(now)
    response = await call_next(request)
    route = request.scope.get("route")
    route_path = getattr(route, "path", "/unmatched")
    if request.url.path != "/metrics":
        REQUESTS.labels(request.method, route_path, str(response.status_code)).inc()
        LATENCY.labels(request.method, route_path).observe(
            time.perf_counter() - started
        )
    response.headers["X-Request-ID"] = request_id
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    path_params = request.scope.get("path_params", {})
    logger.info(
        json.dumps(
            {
                "event": "http_request",
                "request_id": request_id,
                "user_id": getattr(request.state, "user_id", None),
                "incident_id": path_params.get("incident_id"),
                "method": request.method,
                "route": route_path,
                "status": response.status_code,
            },
            separators=(",", ":"),
        )
    )
    return response


@app.exception_handler(StarletteHTTPException)
async def http_error(request: Request, exc: StarletteHTTPException):
    code = {
        401: "unauthorized",
        403: "forbidden",
        404: "not_found",
        409: "conflict",
        422: "validation_error",
        429: "rate_limited",
    }.get(exc.status_code, "request_error")
    return JSONResponse(
        status_code=exc.status_code,
        content={
            "error": {
                "code": code,
                "message": str(exc.detail),
                "request_id": getattr(request.state, "request_id", None),
            }
        },
        headers={
            **(exc.headers or {}),
            "X-Request-ID": getattr(request.state, "request_id", ""),
        },
    )


@app.exception_handler(RequestValidationError)
async def validation_error(request: Request, exc: RequestValidationError):
    details = [
        {"field": ".".join(str(part) for part in item["loc"]), "message": item["msg"]}
        for item in exc.errors()
    ]
    return JSONResponse(
        status_code=422,
        content={
            "error": {
                "code": "validation_error",
                "message": "Request validation failed",
                "request_id": getattr(request.state, "request_id", None),
                "details": details,
            }
        },
        headers={"X-Request-ID": getattr(request.state, "request_id", "")},
    )


@app.exception_handler(Exception)
async def unhandled_error(request: Request, exc: Exception):
    logger.error(
        json.dumps(
            {
                "event": "http_request_failed",
                "request_id": getattr(request.state, "request_id", None),
                "exception_type": type(exc).__name__,
            },
            separators=(",", ":"),
        )
    )
    return JSONResponse(
        status_code=500,
        content={
            "error": {
                "code": "internal_error",
                "message": "An unexpected error occurred",
                "request_id": getattr(request.state, "request_id", None),
            }
        },
        headers={"X-Request-ID": getattr(request.state, "request_id", "")},
    )


def startup():
    if os.getenv("SEED_DEMO_DATA", "false").lower() not in {"1", "true", "yes"}:
        return
    db = next(get_db())
    try:

        demo_users = [
            User(
                email="admin@opspilot.dev",
                full_name="Demo Admin",
                password_hash=hash_password("AdminDemo!2026"),
                role="admin",
            ),
            User(
                email="engineer@opspilot.dev",
                full_name="Demo Engineer",
                password_hash=hash_password("EngineerDemo!2026"),
                role="engineer",
            ),
            User(
                email="viewer@opspilot.dev",
                full_name="Demo Viewer",
                password_hash=hash_password("ViewerDemo!2026"),
                role="viewer",
            ),
        ]

        for user in demo_users:
            existing_user = db.scalar(select(User).where(User.email == user.email))
            if existing_user is None:
                db.add(user)

        db.commit()

        if not db.scalar(select(Service)):
            db.add_all(
                [
                    Service(
                        name="Payments API",
                        owner="Platform",
                        environment="prod",
                        repo_url="https://github.com/example/payments",
                        health_status="healthy",
                    ),
                    Service(
                        name="Customer Portal",
                        owner="Web",
                        environment="prod",
                        repo_url="https://github.com/example/portal",
                        health_status="degraded",
                    ),
                    Service(
                        name="Identity Service",
                        owner="Security",
                        environment="staging",
                        health_status="healthy",
                    ),
                ]
            )
            db.commit()
    finally:
        db.close()


class LoginIn(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=72)

    @field_validator("password")
    @classmethod
    def password_must_fit_bcrypt(cls, value: str) -> str:
        if len(value.encode("utf-8")) > 72:
            raise ValueError("Password must be at most 72 UTF-8 bytes")
        return value


class RefreshTokenIn(BaseModel):
    refresh_token: str = Field(min_length=20, max_length=256)


class ServiceIn(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    owner: str = Field(min_length=2, max_length=120)
    environment: str = Field(default="dev", max_length=40)
    repo_url: str | None = Field(default=None, max_length=500)
    health_status: str | None = None
    health: str | None = None


class ServicePatchIn(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=120)
    owner: str | None = Field(default=None, min_length=2, max_length=120)
    environment: str | None = Field(default=None, max_length=40)
    repo_url: str | None = Field(default=None, max_length=500)
    health_status: str | None = None
    health: str | None = None


class IncidentIn(BaseModel):
    title: str = Field(min_length=4, max_length=200)
    description: str = Field(min_length=5, max_length=10000)
    severity: str = "SEV3"
    service_id: UUID
    assignee_id: UUID | None = None
    assignee: str | None = Field(default=None, max_length=120)


class StatusIn(BaseModel):
    status: str
    message: str = Field(default="Status updated", min_length=1, max_length=2000)


class DeploymentIn(BaseModel):
    service_id: UUID
    version: str = Field(min_length=1, max_length=120)
    environment: str = Field(max_length=40)
    status: str = "pending"


class UserOut(BaseModel):
    id: UUID
    email: str
    name: str = Field(validation_alias="full_name")
    role: str
    is_active: bool = True
    model_config = ConfigDict(from_attributes=True)


def page_params(page: int, page_size: int):
    if page < 1 or not 1 <= page_size <= 100:
        raise HTTPException(422, "page must be >=1 and page_size between 1 and 100")


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/ready")
def ready(db: Session = Depends(get_db)):
    try:
        db.execute(select(1))
    except Exception as exc:
        logger.warning(
            json.dumps(
                {
                    "event": "readiness_check_failed",
                    "exception_type": type(exc).__name__,
                },
                separators=(",", ":"),
            )
        )
        raise HTTPException(503, "Database unavailable") from exc
    return {"status": "ready", "database": "connected"}


@app.get("/metrics")
def metrics():
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)


@app.post("/api/auth/login")
def login(data: LoginIn, request: Request, db: Session = Depends(get_db)):
    user = db.scalar(select(User).where(User.email == data.email))
    if (
        not user
        or not user.is_active
        or not verify_password(data.password, user.password_hash)
    ):
        raise HTTPException(401, "Invalid email or password")
    refresh_raw, _ = _issue_refresh_token(db, user)
    record_audit(
        db,
        request,
        user,
        "auth.login",
        "user",
        user.id,
        {"role": user.role},
    )
    db.commit()
    return {
        "access_token": create_token(user),
        "refresh_token": refresh_raw,
        "token_type": "bearer",
        "user": UserOut.model_validate(user).model_dump(),
    }


@app.post("/api/auth/refresh")
def refresh_session(
    data: RefreshTokenIn, request: Request, db: Session = Depends(get_db)
):
    token_hash = hash_refresh_token(data.refresh_token)
    stored = db.scalar(
        select(RefreshToken).where(RefreshToken.token_hash == token_hash)
    )
    if not stored:
        raise HTTPException(401, "Invalid or expired refresh token")
    now = datetime.now(timezone.utc)
    if stored.revoked_at is not None:
        # Refresh-token reuse detected: revoke the entire session family.
        _revoke_token_family(db, stored.family_id)
        user = db.get(User, stored.user_id)
        record_audit(
            db,
            request,
            user,
            "auth.refresh_reuse_detected",
            "refresh_token",
            stored.family_id,
        )
        db.commit()
        raise HTTPException(401, "Refresh token revoked; please sign in again")
    if _as_utc(stored.expires_at) <= now:
        stored.revoked_at = now
        db.commit()
        raise HTTPException(401, "Invalid or expired refresh token")
    user = db.get(User, stored.user_id)
    if not user or not user.is_active:
        _revoke_token_family(db, stored.family_id)
        db.commit()
        raise HTTPException(401, "Invalid or expired refresh token")
    new_raw, new_row = _issue_refresh_token(db, user, family_id=stored.family_id)
    stored.revoked_at = now
    stored.replaced_by_id = new_row.id
    db.commit()
    return {
        "access_token": create_token(user),
        "refresh_token": new_raw,
        "token_type": "bearer",
        "user": UserOut.model_validate(user).model_dump(),
    }


@app.post("/api/auth/logout")
def logout(data: RefreshTokenIn, request: Request, db: Session = Depends(get_db)):
    token_hash = hash_refresh_token(data.refresh_token)
    stored = db.scalar(
        select(RefreshToken).where(RefreshToken.token_hash == token_hash)
    )
    if stored:
        _revoke_token_family(db, stored.family_id)
        user = db.get(User, stored.user_id)
        record_audit(db, request, user, "auth.logout", "user", stored.user_id)
        db.commit()
    return {"logged_out": True}


@app.get("/api/auth/me", response_model=UserOut)
def me(user: User = Depends(current_user)):
    return user


@app.get("/api/services")
def list_services(
    page: int = 1,
    size: int = 20,
    page_size: int | None = None,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
):
    size = page_size if page_size is not None else size
    page_params(page, size)
    query = select(Service).order_by(Service.name)
    total = db.scalar(select(func.count()).select_from(Service)) or 0
    items = db.scalars(query.offset((page - 1) * size).limit(size)).all()
    return {
        "items": [service_dict(item) for item in items],
        "total": total,
        "page": page,
        "size": size,
    }


def service_dict(item: Service):
    return {
        "id": item.id,
        "name": item.name,
        "owner": item.owner,
        "environment": item.environment,
        "repo_url": item.repo_url,
        "health": item.health_status,
        "health_status": item.health_status,
        "created_at": item.created_at,
        "updated_at": item.updated_at,
    }


@app.get("/api/services/{service_id}")
def get_service(
    service_id: UUID, db: Session = Depends(get_db), user: User = Depends(current_user)
):
    item = db.get(Service, service_id)
    if not item:
        raise HTTPException(404, "Service not found")
    return service_dict(item)


@app.post("/api/services")
def create_service(
    data: ServiceIn,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles("admin")),
):
    environment = "prod" if data.environment == "production" else data.environment
    health = data.health or data.health_status or "healthy"
    if environment not in {"dev", "staging", "prod"}:
        raise HTTPException(422, "Invalid environment")
    if health not in {"healthy", "degraded", "down"}:
        raise HTTPException(422, "Invalid health")
    if db.scalar(
        select(Service).where(
            Service.name == data.name, Service.environment == environment
        )
    ):
        raise HTTPException(
            409, "A service with this name already exists in this environment"
        )
    obj = Service(
        name=data.name,
        owner=data.owner,
        environment=environment,
        repo_url=data.repo_url,
        health_status=health,
    )
    db.add(obj)
    db.flush()
    record_audit(
        db,
        request,
        user,
        "service.create",
        "service",
        obj.id,
        {"name": obj.name, "environment": obj.environment},
    )
    db.commit()
    db.refresh(obj)
    invalidate_dashboard_cache()
    return service_dict(obj)


@app.put("/api/services/{service_id}")
def update_service(
    service_id: UUID,
    data: ServiceIn,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles("admin")),
):
    obj = db.get(Service, service_id)
    if not obj:
        raise HTTPException(404, "Service not found")
    environment = "prod" if data.environment == "production" else data.environment
    health = data.health or data.health_status or obj.health_status
    if environment not in {"dev", "staging", "prod"}:
        raise HTTPException(422, "Invalid environment")
    if health not in {"healthy", "degraded", "down"}:
        raise HTTPException(422, "Invalid health")
    if db.scalar(
        select(Service).where(
            Service.name == data.name,
            Service.environment == environment,
            Service.id != service_id,
        )
    ):
        raise HTTPException(
            409, "A service with this name already exists in this environment"
        )
    obj.name = data.name
    obj.owner = data.owner
    obj.environment = environment
    obj.repo_url = data.repo_url
    obj.health_status = health
    record_audit(
        db,
        request,
        user,
        "service.update",
        "service",
        obj.id,
        {"health": obj.health_status, "environment": obj.environment},
    )
    db.commit()
    db.refresh(obj)
    invalidate_dashboard_cache()
    return service_dict(obj)


@app.patch("/api/services/{service_id}")
def patch_service(
    service_id: UUID,
    data: ServicePatchIn,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles("admin")),
):
    obj = db.get(Service, service_id)
    if not obj:
        raise HTTPException(404, "Service not found")
    changes = data.model_dump(exclude_unset=True)
    if not changes:
        raise HTTPException(422, "At least one service field is required")
    for field in ("name", "owner", "environment", "health", "health_status"):
        if field in changes and changes[field] is None:
            raise HTTPException(422, f"{field} cannot be null")
    environment = changes.get("environment", obj.environment)
    if environment == "production":
        environment = "prod"
    health = changes.get("health", changes.get("health_status", obj.health_status))
    if environment not in {"dev", "staging", "prod"}:
        raise HTTPException(422, "Invalid environment")
    if health not in {"healthy", "degraded", "down"}:
        raise HTTPException(422, "Invalid health")
    name = changes.get("name", obj.name)
    if db.scalar(
        select(Service).where(
            Service.name == name,
            Service.environment == environment,
            Service.id != service_id,
        )
    ):
        raise HTTPException(
            409, "A service with this name already exists in this environment"
        )
    obj.name = name
    obj.owner = changes.get("owner", obj.owner)
    obj.environment = environment
    if "repo_url" in changes:
        obj.repo_url = changes["repo_url"]
    obj.health_status = health
    record_audit(
        db,
        request,
        user,
        "service.update",
        "service",
        obj.id,
        {"fields": sorted(changes.keys())},
    )
    db.commit()
    db.refresh(obj)
    invalidate_dashboard_cache()
    return service_dict(obj)


@app.delete("/api/services/{service_id}")
def delete_service(
    service_id: UUID,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles("admin")),
):
    obj = db.get(Service, service_id)
    if not obj:
        raise HTTPException(404, "Service not found")
    if db.scalar(
        select(Incident).where(Incident.service_id == service_id)
    ) or db.scalar(select(Deployment).where(Deployment.service_id == service_id)):
        raise HTTPException(
            409, "Service has incident or deployment history and cannot be deleted"
        )
    record_audit(
        db, request, user, "service.delete", "service", obj.id, {"name": obj.name}
    )
    db.delete(obj)
    db.commit()
    invalidate_dashboard_cache()
    return {"deleted": True}


@app.get("/api/incidents")
def list_incidents(
    q: str | None = None,
    search: str | None = None,
    status: str | None = None,
    severity: str | None = None,
    service_id: UUID | None = None,
    page: int = 1,
    size: int = 20,
    page_size: int | None = None,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
):
    size = page_size if page_size is not None else size
    page_params(page, size)
    query = select(Incident)
    if status is not None and status not in {
        "open",
        "investigating",
        "resolved",
        "closed",
    }:
        raise HTTPException(422, "Invalid status")
    if severity is not None and severity not in {"SEV1", "SEV2", "SEV3", "SEV4"}:
        raise HTTPException(422, "Invalid severity")
    search_text = q or search
    if search_text:
        pattern = f"%{search_text[:100]}%"
        query = query.where(
            Incident.title.ilike(pattern) | Incident.description.ilike(pattern)
        )
    if status:
        query = query.where(Incident.status == status)
    if severity:
        query = query.where(Incident.severity == severity)
    if service_id is not None:
        query = query.where(Incident.service_id == service_id)
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    items = db.scalars(
        query.order_by(Incident.created_at.desc()).offset((page - 1) * size).limit(size)
    ).all()
    return {
        "items": [incident_dict(x) for x in items],
        "total": total,
        "page": page,
        "size": size,
    }


def incident_dict(x):
    created = x.created_at
    resolved = x.resolved_at
    if created and created.tzinfo is None:
        created = created.replace(tzinfo=timezone.utc)
    if resolved and resolved.tzinfo is None:
        resolved = resolved.replace(tzinfo=timezone.utc)
    timeline = [
        {
            "id": e.id,
            "kind": e.kind,
            "body": e.body,
            "message": e.body,
            "old_status": e.old_status,
            "new_status": e.new_status,
            "author_id": e.author_id,
            "created_at": e.created_at,
        }
        for e in x.events
    ]
    assignee_name = x.assignee_user.full_name if x.assignee_user else x.assignee_label
    return {
        "id": x.id,
        "title": x.title,
        "description": x.description,
        "severity": x.severity,
        "status": x.status,
        "service_id": x.service_id,
        "service": x.service.name if x.service else "Unknown",
        "assignee_id": x.assignee_id,
        "assignee": assignee_name,
        "created_by": x.created_by,
        "created_at": x.created_at,
        "resolved_at": x.resolved_at,
        "closed_at": x.closed_at,
        "mttr_minutes": (
            round((resolved - created).total_seconds() / 60, 2) if resolved else None
        ),
        "timeline": timeline,
        "updates": timeline,
    }


@app.post("/api/incidents")
def create_incident(
    data: IncidentIn,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles("admin", "engineer")),
):
    if data.severity not in {"SEV1", "SEV2", "SEV3", "SEV4"}:
        raise HTTPException(422, "Invalid severity")
    if not db.get(Service, data.service_id):
        raise HTTPException(404, "Service not found")
    if data.assignee_id and not db.get(User, data.assignee_id):
        raise HTTPException(404, "Assignee not found")
    incident_values = data.model_dump(exclude={"assignee"})
    incident_values["assignee_label"] = data.assignee
    x = Incident(**incident_values, created_by=user.id)
    db.add(x)
    db.flush()
    record_audit(
        db,
        request,
        user,
        "incident.create",
        "incident",
        x.id,
        {"severity": x.severity, "service_id": str(x.service_id)},
    )
    db.commit()
    db.refresh(x)
    invalidate_dashboard_cache()
    return incident_dict(x)


@app.get("/api/incidents/{incident_id}")
def get_incident(
    incident_id: UUID, db: Session = Depends(get_db), user: User = Depends(current_user)
):
    x = db.get(Incident, incident_id)
    if not x:
        raise HTTPException(404, "Incident not found")
    return incident_dict(x)


def transition_incident(
    x: Incident, next_status: str, message: str, db: Session, user: User
):
    allowed = {
        "open": "investigating",
        "investigating": "resolved",
        "resolved": "closed",
        "closed": None,
    }
    if next_status not in allowed or next_status != allowed.get(x.status):
        raise HTTPException(422, "Invalid incident status transition")
    old_status = x.status
    x.status = next_status
    if next_status == "resolved":
        x.resolved_at = datetime.now(timezone.utc)
    if next_status == "closed":
        x.closed_at = datetime.now(timezone.utc)
    db.add(
        IncidentEvent(
            incident_id=x.id,
            author_id=user.id,
            kind="status_change",
            body=message,
            old_status=old_status,
            new_status=next_status,
        )
    )


@app.patch("/api/incidents/{incident_id}/status")
def update_incident(
    incident_id: UUID,
    data: StatusIn,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles("admin", "engineer")),
):
    x = db.get(Incident, incident_id)
    if not x:
        raise HTTPException(404, "Incident not found")
    old_status = x.status
    transition_incident(x, data.status, data.message, db, user)
    record_audit(
        db,
        request,
        user,
        "incident.status_change",
        "incident",
        x.id,
        {"from": old_status, "to": data.status},
    )
    db.commit()
    db.refresh(x)
    invalidate_dashboard_cache()
    return incident_dict(x)


def _incident_ai_payload(incident: Incident) -> dict:
    return {
        "title": incident.title,
        "description": incident.description,
        "severity": incident.severity,
        "status": incident.status,
        "service": incident.service.name,
        "timeline": [
            {
                "kind": event.kind,
                "body": event.body,
                "created_at": event.created_at.isoformat(),
            }
            for event in incident.events
        ],
    }


async def _run_ai_job(job_id: str, payload: dict, draft_type: str) -> None:
    try:
        result = await generate_incident_draft(payload, draft_type)
        if job_id in AI_JOBS:
            AI_JOBS[job_id].update(
                {
                    "status": "completed",
                    "result": result,
                    "completed_at": datetime.now(timezone.utc).isoformat(),
                }
            )
    except AIProviderError as exc:
        logger.warning("Async AI draft failed job_id=%s reason=%s", job_id, str(exc))
        if job_id in AI_JOBS:
            AI_JOBS[job_id].update(
                {
                    "status": "failed",
                    "error": str(exc),
                    "completed_at": datetime.now(timezone.utc).isoformat(),
                }
            )


@app.post("/api/incidents/{incident_id}/ai-summary")
async def ai_summary(
    incident_id: UUID,
    data: AIRequest,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles("admin", "engineer")),
):
    x = db.get(Incident, incident_id)
    if not x:
        raise HTTPException(404, "Incident not found")
    try:
        result = await generate_incident_draft(_incident_ai_payload(x), data.type)
    except AIProviderError as exc:
        logger.warning("AI draft failed reason=%s", str(exc))
        raise HTTPException(502, str(exc)) from exc
    record_audit(
        db,
        request,
        user,
        "incident.ai_summary",
        "incident",
        x.id,
        {
            "type": data.type,
            "mode": result.get("mode"),
            "model": result.get("model"),
        },
    )
    db.commit()
    return result


@app.post("/api/incidents/{incident_id}/ai-summary/jobs", status_code=202)
def enqueue_ai_summary_job(
    incident_id: UUID,
    data: AIRequest,
    background_tasks: BackgroundTasks,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles("admin", "engineer")),
):
    x = db.get(Incident, incident_id)
    if not x:
        raise HTTPException(404, "Incident not found")
    job_id = str(uuid.uuid4())
    AI_JOBS[job_id] = {
        "job_id": job_id,
        "incident_id": str(incident_id),
        "type": data.type,
        "status": "pending",
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    if len(AI_JOBS) > MAX_AI_JOBS:
        AI_JOBS.popitem(last=False)
    payload = _incident_ai_payload(x)
    background_tasks.add_task(_run_ai_job, job_id, payload, data.type)
    record_audit(
        db,
        request,
        user,
        "incident.ai_job",
        "incident",
        x.id,
        {"job_id": job_id, "type": data.type},
    )
    db.commit()
    return AI_JOBS[job_id]


@app.get("/api/ai-jobs/{job_id}")
def get_ai_job(
    job_id: str,
    user: User = Depends(require_roles("admin", "engineer")),
):
    job = AI_JOBS.get(job_id)
    if not job:
        raise HTTPException(404, "AI job not found")
    return job


@app.get("/api/deployments")
def deployments(
    page: int = 1,
    size: int = 20,
    page_size: int | None = None,
    service_id: UUID | None = None,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
):
    size = page_size if page_size is not None else size
    page_params(page, size)
    q = select(Deployment)
    if service_id is not None:
        q = q.where(Deployment.service_id == service_id)
    total = db.scalar(select(func.count()).select_from(q.subquery())) or 0
    rows = db.scalars(
        q.order_by(Deployment.deployed_at.desc()).offset((page - 1) * size).limit(size)
    ).all()
    items = [
        {
            "id": d.id,
            "service_id": d.service_id,
            "service": d.service.name,
            "version": d.version,
            "environment": d.environment,
            "status": d.status,
            "deployed_by": d.deployed_by_label,
            "deployed_at": d.deployed_at,
        }
        for d in rows
    ]
    return {"items": items, "total": total, "page": page, "size": size}


@app.post("/api/deployments")
def create_deployment(
    data: DeploymentIn,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles("admin", "engineer")),
):
    status_aliases = {"success": "succeeded", "in_progress": "pending"}
    deployment_status = status_aliases.get(data.status, data.status)
    if deployment_status not in {"pending", "succeeded", "failed", "rolled_back"}:
        raise HTTPException(422, "Invalid deployment status")
    if not db.get(Service, data.service_id):
        raise HTTPException(404, "Service not found")
    environment = "prod" if data.environment == "production" else data.environment
    if environment not in {"dev", "staging", "prod"}:
        raise HTTPException(422, "Invalid environment")
    d = Deployment(
        service_id=data.service_id,
        version=data.version,
        environment=environment,
        status=deployment_status,
        deployed_by_id=user.id,
        deployed_by_label=user.full_name,
    )
    db.add(d)
    db.flush()
    record_audit(
        db,
        request,
        user,
        "deployment.create",
        "deployment",
        d.id,
        {
            "service_id": str(d.service_id),
            "version": d.version,
            "environment": d.environment,
            "status": d.status,
        },
    )
    db.commit()
    db.refresh(d)
    invalidate_dashboard_cache()
    return {
        "id": d.id,
        "service_id": d.service_id,
        "service": d.service.name,
        "version": d.version,
        "environment": d.environment,
        "status": d.status,
        "deployed_by_id": d.deployed_by_id,
        "deployed_by": d.deployed_by_label,
        "deployed_at": d.deployed_at,
    }


@app.get("/api/dashboard")
def dashboard(
    response: Response,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
):
    now = time.monotonic()
    cached = DASHBOARD_CACHE.get("global")
    if cached and now - cached[0] < DASHBOARD_CACHE_TTL_SECONDS:
        response.headers["X-Cache"] = "hit"
        return cached[1]
    open_counts = {
        s: db.scalar(
            select(func.count())
            .select_from(Incident)
            .where(
                Incident.status.in_(["open", "investigating"]), Incident.severity == s
            )
        )
        or 0
        for s in ["SEV1", "SEV2", "SEV3", "SEV4"]
    }
    health = {
        s: db.scalar(
            select(func.count()).select_from(Service).where(Service.health_status == s)
        )
        or 0
        for s in ["healthy", "degraded", "down"]
    }
    since = datetime.now(timezone.utc) - timedelta(days=7)
    deployments_7d = (
        db.scalar(
            select(func.count())
            .select_from(Deployment)
            .where(Deployment.deployed_at >= since)
        )
        or 0
    )
    mttrs = db.scalars(select(Incident).where(Incident.resolved_at.is_not(None))).all()
    values = [
        (_as_utc(x.resolved_at) - _as_utc(x.created_at)).total_seconds() / 60
        for x in mttrs
    ]
    payload = {
        "open_incidents_by_severity": open_counts,
        "services_by_health": health,
        "deployments_last_7_days": deployments_7d,
        "average_mttr_minutes": round(sum(values) / len(values), 2) if values else None,
        "recent_incidents": [
            incident_dict(x)
            for x in db.scalars(
                select(Incident).order_by(Incident.created_at.desc()).limit(5)
            ).all()
        ],
    }
    DASHBOARD_CACHE["global"] = (now, payload)
    response.headers["X-Cache"] = "miss"
    return payload


# Additional management and incident collaboration endpoints.
class IncidentEditIn(BaseModel):
    title: str | None = Field(default=None, min_length=4, max_length=200)
    description: str | None = Field(default=None, min_length=5, max_length=10000)
    severity: str | None = None
    assignee: str | None = Field(default=None, max_length=120)
    assignee_id: UUID | None = None
    status: str | None = None


class CommentIn(BaseModel):
    message: str | None = Field(default=None, min_length=1, max_length=2000)
    body: str | None = Field(default=None, min_length=1, max_length=2000)


class UserCreateIn(BaseModel):
    email: EmailStr
    name: str = Field(min_length=2, max_length=120)
    password: str = Field(min_length=12, max_length=72)
    role: str = "engineer"

    @field_validator("password")
    @classmethod
    def password_must_fit_bcrypt(cls, value: str) -> str:
        if len(value.encode("utf-8")) > 72:
            raise ValueError("Password must be at most 72 UTF-8 bytes")
        return value


class UserPatchIn(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=120)
    role: str | None = None
    is_active: bool | None = None


@app.patch("/api/incidents/{incident_id}")
def edit_incident(
    incident_id: UUID,
    data: IncidentEditIn,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles("admin", "engineer")),
):
    incident = db.get(Incident, incident_id)
    if not incident:
        raise HTTPException(404, "Incident not found")
    changes = data.model_dump(exclude_unset=True)
    if "severity" in changes and changes["severity"] not in {
        "SEV1",
        "SEV2",
        "SEV3",
        "SEV4",
    }:
        raise HTTPException(422, "Invalid severity")
    next_status = changes.pop("status", None)
    assignee_id = changes.get("assignee_id")
    if assignee_id is not None and not db.get(User, assignee_id):
        raise HTTPException(404, "Assignee not found")
    if "assignee_id" in changes:
        changes["assignee_label"] = (
            db.get(User, assignee_id).full_name if assignee_id is not None else None
        )
    elif "assignee" in changes:
        changes["assignee_label"] = changes.pop("assignee")
    if next_status is not None:
        old_status = incident.status
        transition_incident(
            incident, next_status, f"Status changed to {next_status}", db, user
        )
        record_audit(
            db,
            request,
            user,
            "incident.status_change",
            "incident",
            incident.id,
            {"from": old_status, "to": next_status},
        )
    for field, value in changes.items():
        setattr(incident, field, value)
    if changes:
        db.add(
            IncidentEvent(
                incident_id=incident.id,
                author_id=user.id,
                kind="edit",
                body="Incident details updated: " + ", ".join(sorted(changes)),
            )
        )
        record_audit(
            db,
            request,
            user,
            "incident.edit",
            "incident",
            incident.id,
            {"fields": sorted(changes.keys())},
        )
    db.commit()
    db.refresh(incident)
    invalidate_dashboard_cache()
    return incident_dict(incident)


@app.post("/api/incidents/{incident_id}/comments")
def comment_incident(
    incident_id: UUID,
    data: CommentIn,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles("admin", "engineer")),
):
    incident = db.get(Incident, incident_id)
    if not incident:
        raise HTTPException(404, "Incident not found")
    body = data.body or data.message
    if not body:
        raise HTTPException(422, "Event body is required")
    update = IncidentEvent(
        incident_id=incident.id, author_id=user.id, kind="comment", body=body
    )
    db.add(update)
    db.flush()
    record_audit(
        db,
        request,
        user,
        "incident.comment",
        "incident",
        incident.id,
        {"event_id": str(update.id)},
    )
    db.commit()
    db.refresh(update)
    return {
        "id": update.id,
        "kind": update.kind,
        "body": update.body,
        "message": update.body,
        "created_at": update.created_at,
    }


@app.post("/api/incidents/{incident_id}/events")
def create_incident_event(
    incident_id: UUID,
    data: CommentIn,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles("admin", "engineer")),
):
    return comment_incident(incident_id, data, request, db, user)


@app.get("/api/users")
def list_users(
    page: int = 1,
    size: int = 20,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles("admin")),
):
    page_params(page, size)
    total = db.scalar(select(func.count()).select_from(User)) or 0
    items = [
        UserOut.model_validate(item).model_dump()
        for item in db.scalars(
            select(User).order_by(User.full_name).offset((page - 1) * size).limit(size)
        ).all()
    ]
    return {"items": items, "total": total, "page": page, "size": size}


@app.get("/api/users/assignees")
def list_assignees(
    db: Session = Depends(get_db),
    user: User = Depends(require_roles("admin", "engineer")),
):
    return [
        {"id": item.id, "name": item.full_name}
        for item in db.scalars(
            select(User).where(User.is_active.is_(True)).order_by(User.full_name)
        ).all()
    ]


@app.post("/api/users", response_model=UserOut, status_code=201)
def create_user(
    data: UserCreateIn,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles("admin")),
):
    if data.role not in {"admin", "engineer", "viewer"}:
        raise HTTPException(422, "Invalid role")
    if db.scalar(select(User).where(User.email == data.email)):
        raise HTTPException(409, "Email already registered")
    created = User(
        email=data.email,
        full_name=data.name,
        password_hash=hash_password(data.password),
        role=data.role,
    )
    db.add(created)
    db.flush()
    record_audit(
        db,
        request,
        user,
        "user.create",
        "user",
        created.id,
        {"email": created.email, "role": created.role},
    )
    db.commit()
    db.refresh(created)
    return created


@app.patch("/api/users/{user_id}", response_model=UserOut)
def update_user(
    user_id: UUID,
    data: UserPatchIn,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles("admin")),
):
    target = db.get(User, user_id)
    if not target:
        raise HTTPException(404, "User not found")
    changes = data.model_dump(exclude_unset=True)
    if not changes:
        raise HTTPException(422, "At least one user field is required")
    role = changes.get("role", target.role)
    is_active = changes.get("is_active", target.is_active)
    if "name" in changes and changes["name"] is None:
        raise HTTPException(422, "name cannot be null")
    if not isinstance(is_active, bool):
        raise HTTPException(422, "is_active must be a boolean")
    if role not in {"admin", "engineer", "viewer"}:
        raise HTTPException(422, "Invalid role")
    if target.id == user.id and (role != "admin" or not is_active):
        raise HTTPException(
            409, "You cannot remove or deactivate your own admin account"
        )
    if (
        target.role == "admin"
        and target.is_active
        and (role != "admin" or not is_active)
    ):
        other_admin = db.scalar(
            select(User.id).where(
                User.id != target.id,
                User.role == "admin",
                User.is_active.is_(True),
            )
        )
        if not other_admin:
            raise HTTPException(409, "At least one active administrator must remain")
    if "name" in changes:
        target.full_name = changes["name"]
    target.role = role
    target.is_active = is_active
    record_audit(
        db,
        request,
        user,
        "user.update",
        "user",
        target.id,
        {"role": target.role, "is_active": target.is_active},
    )
    db.commit()
    db.refresh(target)
    return target


@app.patch("/api/users/{user_id}/role", response_model=UserOut)
def change_user_role(
    user_id: UUID,
    role: str,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles("admin")),
):
    return update_user(user_id, UserPatchIn(role=role), request, db, user)


@app.get("/api/audit-logs")
def list_audit_logs(
    action: str | None = None,
    resource_type: str | None = None,
    page: int = 1,
    size: int = 20,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles("admin")),
):
    page_params(page, size)
    query = select(AuditLog)
    if action:
        query = query.where(AuditLog.action == action)
    if resource_type:
        query = query.where(AuditLog.resource_type == resource_type)
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = db.scalars(
        query.order_by(AuditLog.created_at.desc()).offset((page - 1) * size).limit(size)
    ).all()
    items = [
        {
            "id": row.id,
            "actor_id": row.actor_id,
            "actor_email": row.actor_email,
            "action": row.action,
            "resource_type": row.resource_type,
            "resource_id": row.resource_id,
            "details": json.loads(row.details_json or "{}"),
            "request_id": row.request_id,
            "created_at": row.created_at,
        }
        for row in rows
    ]
    return {"items": items, "total": total, "page": page, "size": size}
