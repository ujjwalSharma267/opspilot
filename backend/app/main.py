import os, logging, uuid, time
from collections import defaultdict, deque
from datetime import datetime, timezone, timedelta
from fastapi import FastAPI, Depends, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response
from starlette.exceptions import HTTPException as StarletteHTTPException
from pydantic import BaseModel, EmailStr, Field, ConfigDict
from sqlalchemy.orm import Session
from sqlalchemy import select, func
from .database import Base, engine, get_db
from .models import User, Service, Incident, IncidentUpdate, Deployment
from .security import hash_password, verify_password, create_token, current_user, require_roles
from .ai.service import generate_incident_draft

from prometheus_client import Counter, Histogram, CONTENT_TYPE_LATEST, generate_latest
REQUESTS = Counter("opspilot_http_requests_total", "HTTP requests", ["method", "path", "status"])
LATENCY = Histogram("opspilot_http_request_duration_seconds", "HTTP request duration", ["method", "path"])
logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"), format='%(message)s')
logger = logging.getLogger("opspilot")
RATE_BUCKETS = defaultdict(deque)
RATE_LIMITS = {"/api/auth/login": (10, 60), "/ai-summary": (20, 60)}
app = FastAPI(title="OpsPilot API", version="1.0.0", description="AI-assisted incident and deployment operations portal")
origins = os.getenv("CORS_ORIGINS", "http://localhost:5173,http://localhost:8080").split(",")
app.add_middleware(CORSMiddleware, allow_origins=origins, allow_credentials=True, allow_methods=["GET","POST","PUT","PATCH","DELETE"], allow_headers=["Authorization","Content-Type","X-Request-ID"])

@app.middleware("http")
async def request_context(request: Request, call_next):
    request_id = request.headers.get("X-Request-ID", str(uuid.uuid4()))[:100]
    started = time.perf_counter()
    limit_rule = next((rule for suffix, rule in RATE_LIMITS.items() if request.url.path.endswith(suffix)), None)
    if limit_rule:
        limit, window = limit_rule
        bucket = RATE_BUCKETS[(request.client.host if request.client else "unknown", request.url.path)]
        now = time.monotonic()
        while bucket and now - bucket[0] > window: bucket.popleft()
        if len(bucket) >= limit:
            return JSONResponse(status_code=429, content={"error": {"code": "rate_limited", "message": "Too many requests; retry later"}})
        bucket.append(now)
    response = await call_next(request)
    if request.url.path != "/metrics":
        route = request.scope.get("route")
        route_path = getattr(route, "path", request.url.path)
        REQUESTS.labels(request.method, route_path, str(response.status_code)).inc()
        LATENCY.labels(request.method, route_path).observe(time.perf_counter() - started)
    response.headers["X-Request-ID"] = request_id
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    logger.info('{"event":"http_request","request_id":"%s","method":"%s","path":"%s","status":%s}', request_id, request.method, request.url.path, response.status_code)
    return response

@app.exception_handler(StarletteHTTPException)
async def http_error(request: Request, exc: StarletteHTTPException):
    code = {401: "unauthorized", 403: "forbidden", 404: "not_found", 409: "conflict", 422: "validation_error", 429: "rate_limited"}.get(exc.status_code, "request_error")
    return JSONResponse(status_code=exc.status_code, content={"error": {"code": code, "message": str(exc.detail)}}, headers=exc.headers)

@app.exception_handler(RequestValidationError)
async def validation_error(request: Request, exc: RequestValidationError):
    details = [{"field": ".".join(str(part) for part in item["loc"]), "message": item["msg"]} for item in exc.errors()]
    return JSONResponse(status_code=422, content={"error": {"code": "validation_error", "message": "Request validation failed", "details": details}})

@app.exception_handler(Exception)
async def unhandled_error(request: Request, exc: Exception):
    logger.exception("Unhandled application error")
    return JSONResponse(status_code=500, content={"error": {"code": "internal_error", "message": "An unexpected error occurred"}})

@app.on_event("startup")
def startup():
    Base.metadata.create_all(bind=engine)
    db = next(get_db())
    try:
        if not db.scalar(select(User).where(User.email == "admin@opspilot.local")):
            db.add_all([
                User(email="admin@opspilot.local", name="Demo Admin", password_hash=hash_password("AdminDemo!2026"), role="admin"),
                User(email="engineer@opspilot.local", name="Demo Engineer", password_hash=hash_password("EngineerDemo!2026"), role="engineer"),
                User(email="viewer@opspilot.local", name="Demo Viewer", password_hash=hash_password("ViewerDemo!2026"), role="viewer")])
            db.commit()
        if not db.scalar(select(Service)):
            db.add_all([Service(name="Payments API", owner="Platform", environment="production", repo_url="https://github.com/example/payments", health_status="healthy"), Service(name="Customer Portal", owner="Web", environment="production", repo_url="https://github.com/example/portal", health_status="degraded"), Service(name="Identity Service", owner="Security", environment="staging", health_status="healthy")])
            db.commit()
    finally: db.close()

class LoginIn(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=72)
class ServiceIn(BaseModel):
    name: str = Field(min_length=2, max_length=120); owner: str = Field(min_length=2, max_length=120)
    environment: str = Field(default="dev", max_length=40); repo_url: str | None = Field(default=None, max_length=500)
    health_status: str = "healthy"
class IncidentIn(BaseModel):
    title: str = Field(min_length=4, max_length=200); description: str = Field(min_length=5, max_length=10000)
    severity: str = "SEV3"; service_id: int; assignee: str | None = Field(default=None, max_length=120)
class StatusIn(BaseModel):
    status: str; message: str = Field(default="Status updated", min_length=1, max_length=2000)
class DeploymentIn(BaseModel):
    service_id: int; version: str = Field(min_length=1, max_length=120); environment: str = Field(max_length=40); status: str = "success"
class UserOut(BaseModel):
    id: int; email: str; name: str; role: str
    model_config = ConfigDict(from_attributes=True)

def page_params(page: int, page_size: int):
    if page < 1 or not 1 <= page_size <= 100: raise HTTPException(422, "page must be >=1 and page_size between 1 and 100")

@app.get("/health")
def health(): return {"status":"ok"}
@app.get("/ready")
def ready(db: Session = Depends(get_db)):
    db.execute(select(1)); return {"status":"ready","database":"connected"}
@app.get("/metrics")
def metrics():
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)

@app.post("/api/auth/login")
def login(data: LoginIn, db: Session = Depends(get_db)):
    user = db.scalar(select(User).where(User.email == data.email))
    if not user or not verify_password(data.password, user.password_hash): raise HTTPException(401, "Invalid email or password")
    return {"access_token": create_token(user), "token_type":"bearer", "user":UserOut.model_validate(user).model_dump()}
@app.get("/api/auth/me", response_model=UserOut)
def me(user: User = Depends(current_user)): return user

@app.get("/api/services")
def list_services(page: int = 1, page_size: int = 100, db: Session = Depends(get_db), user: User = Depends(current_user)):
    page_params(page, page_size)
    query = select(Service).order_by(Service.name)
    total = db.scalar(select(func.count()).select_from(Service)) or 0
    items = db.scalars(query.offset((page - 1) * page_size).limit(page_size)).all()
    return {"items": items, "total": total, "page": page, "page_size": page_size}
@app.post("/api/services")
def create_service(data: ServiceIn, db: Session = Depends(get_db), user: User = Depends(require_roles("admin"))):
    if data.health_status not in {"healthy","degraded","down"}: raise HTTPException(422,"Invalid health_status")
    obj=Service(**data.model_dump()); db.add(obj); db.commit(); db.refresh(obj); return obj
@app.put("/api/services/{service_id}")
def update_service(service_id: int, data: ServiceIn, db: Session = Depends(get_db), user: User = Depends(require_roles("admin"))):
    obj=db.get(Service,service_id)
    if not obj: raise HTTPException(404,"Service not found")
    if data.health_status not in {"healthy","degraded","down"}: raise HTTPException(422,"Invalid health_status")
    for k,v in data.model_dump().items(): setattr(obj,k,v)
    db.commit(); db.refresh(obj); return obj
@app.delete("/api/services/{service_id}")
def delete_service(service_id:int, db:Session=Depends(get_db), user:User=Depends(require_roles("admin"))):
    obj=db.get(Service,service_id)
    if not obj: raise HTTPException(404,"Service not found")
    if db.scalar(select(Incident).where(Incident.service_id==service_id)) or db.scalar(select(Deployment).where(Deployment.service_id==service_id)):
        raise HTTPException(409, "Service has incident or deployment history and cannot be deleted")
    db.delete(obj); db.commit(); return {"deleted":True}

@app.get("/api/incidents")
def list_incidents(search:str|None=None,status:str|None=None,severity:str|None=None,service_id:int|None=None,page:int=1,page_size:int=20,db:Session=Depends(get_db),user:User=Depends(current_user)):
    page_params(page,page_size); q=select(Incident)
    if search: q=q.where(Incident.title.ilike(f"%{search[:100]}%"))
    if status: q=q.where(Incident.status==status)
    if severity: q=q.where(Incident.severity==severity)
    if service_id: q=q.where(Incident.service_id==service_id)
    total=db.scalar(select(func.count()).select_from(q.subquery()))
    items=db.scalars(q.order_by(Incident.created_at.desc()).offset((page-1)*page_size).limit(page_size)).all()
    return {"items":[incident_dict(x) for x in items],"total":total,"page":page,"page_size":page_size}
def incident_dict(x):
    created = x.created_at
    resolved = x.resolved_at
    if created and created.tzinfo is None: created = created.replace(tzinfo=timezone.utc)
    if resolved and resolved.tzinfo is None: resolved = resolved.replace(tzinfo=timezone.utc)
    return {"id":x.id,"title":x.title,"description":x.description,"severity":x.severity,"status":x.status,"service_id":x.service_id,"service":x.service.name if x.service else "Unknown","assignee":x.assignee,"created_at":x.created_at,"resolved_at":x.resolved_at,"mttr_minutes":round((resolved-created).total_seconds()/60,2) if resolved else None,"updates":[{"message":u.message,"created_at":u.created_at} for u in x.updates]}
@app.post("/api/incidents")
def create_incident(data:IncidentIn,db:Session=Depends(get_db),user:User=Depends(require_roles("admin","engineer"))):
    if data.severity not in {"SEV1","SEV2","SEV3","SEV4"}: raise HTTPException(422,"Invalid severity")
    if not db.get(Service,data.service_id): raise HTTPException(404,"Service not found")
    x=Incident(**data.model_dump(),created_by=user.id); db.add(x); db.commit(); db.refresh(x); return incident_dict(x)
@app.get("/api/incidents/{incident_id}")
def get_incident(incident_id:int,db:Session=Depends(get_db),user:User=Depends(current_user)):
    x=db.get(Incident,incident_id)
    if not x: raise HTTPException(404,"Incident not found")
    return incident_dict(x)
@app.patch("/api/incidents/{incident_id}/status")
def update_incident(incident_id:int,data:StatusIn,db:Session=Depends(get_db),user:User=Depends(require_roles("admin","engineer"))):
    x=db.get(Incident,incident_id)
    if not x: raise HTTPException(404,"Incident not found")
    allowed={"open":"investigating","investigating":"resolved","resolved":"closed","closed":None}
    if data.status not in allowed or (data.status!=x.status and data.status!=allowed.get(x.status)): raise HTTPException(422,"Invalid incident status transition")
    x.status=data.status
    if data.status=="resolved" and not x.resolved_at: x.resolved_at=datetime.now(timezone.utc)
    db.add(IncidentUpdate(incident_id=x.id,user_id=user.id,message=data.message)); db.commit(); db.refresh(x); return incident_dict(x)
@app.post("/api/incidents/{incident_id}/ai-summary")
async def ai_summary(incident_id:int,db:Session=Depends(get_db),user:User=Depends(require_roles("admin","engineer"))):
    x=db.get(Incident,incident_id)
    if not x: raise HTTPException(404,"Incident not found")
    try: return await generate_incident_draft({"title":x.title,"description":x.description,"severity":x.severity,"status":x.status,"service":x.service.name})
    except Exception: raise HTTPException(503,"AI provider unavailable; retry or set AI_MODE=mock")

@app.get("/api/deployments")
def deployments(page:int=1,page_size:int=20,service_id:int|None=None,db:Session=Depends(get_db),user:User=Depends(current_user)):
    page_params(page,page_size); q=select(Deployment)
    if service_id: q=q.where(Deployment.service_id==service_id)
    total=db.scalar(select(func.count()).select_from(q.subquery())) or 0
    rows=db.scalars(q.order_by(Deployment.deployed_at.desc()).offset((page-1)*page_size).limit(page_size)).all()
    items=[{"id":d.id,"service_id":d.service_id,"service":d.service.name,"version":d.version,"environment":d.environment,"status":d.status,"deployed_by":d.deployed_by,"deployed_at":d.deployed_at} for d in rows]
    return {"items":items,"total":total,"page":page,"page_size":page_size}
@app.post("/api/deployments")
def create_deployment(data:DeploymentIn,db:Session=Depends(get_db),user:User=Depends(require_roles("admin","engineer"))):
    if data.status not in {"success","failed","in_progress"}: raise HTTPException(422,"Invalid deployment status")
    if not db.get(Service,data.service_id): raise HTTPException(404,"Service not found")
    d=Deployment(**data.model_dump(),deployed_by=user.name); db.add(d); db.commit(); db.refresh(d); return {"id":d.id,"service":d.service.name,"version":d.version,"status":d.status}

@app.get("/api/dashboard")
def dashboard(db:Session=Depends(get_db),user:User=Depends(current_user)):
    open_counts={s:db.scalar(select(func.count()).select_from(Incident).where(Incident.status.in_(["open", "investigating"]),Incident.severity==s)) or 0 for s in ["SEV1","SEV2","SEV3","SEV4"]}
    health={s:db.scalar(select(func.count()).select_from(Service).where(Service.health_status==s)) or 0 for s in ["healthy","degraded","down"]}
    since=datetime.now(timezone.utc)-timedelta(days=7)
    deployments_7d=db.scalar(select(func.count()).select_from(Deployment).where(Deployment.deployed_at>=since)) or 0
    mttrs=db.scalars(select(Incident).where(Incident.resolved_at.is_not(None))).all()
    values=[((x.resolved_at.replace(tzinfo=timezone.utc) if x.resolved_at.tzinfo is None else x.resolved_at)-(x.created_at.replace(tzinfo=timezone.utc) if x.created_at.tzinfo is None else x.created_at)).total_seconds()/60 for x in mttrs]
    return {"open_incidents_by_severity":open_counts,"services_by_health":health,"deployments_last_7_days":deployments_7d,"average_mttr_minutes":round(sum(values)/len(values),2) if values else 0,"recent_incidents":[incident_dict(x) for x in db.scalars(select(Incident).order_by(Incident.created_at.desc()).limit(5)).all()]}


# Additional management and incident collaboration endpoints.
class IncidentEditIn(BaseModel):
    title: str | None = Field(default=None, min_length=4, max_length=200)
    description: str | None = Field(default=None, min_length=5, max_length=10000)
    severity: str | None = None
    assignee: str | None = Field(default=None, max_length=120)

class CommentIn(BaseModel):
    message: str = Field(min_length=1, max_length=2000)

class UserCreateIn(BaseModel):
    email: EmailStr
    name: str = Field(min_length=2, max_length=120)
    password: str = Field(min_length=12, max_length=72)
    role: str = "engineer"

@app.patch("/api/incidents/{incident_id}")
def edit_incident(incident_id: int, data: IncidentEditIn, db: Session = Depends(get_db), user: User = Depends(require_roles("admin", "engineer"))):
    incident = db.get(Incident, incident_id)
    if not incident:
        raise HTTPException(404, "Incident not found")
    changes = data.model_dump(exclude_unset=True)
    if "severity" in changes and changes["severity"] not in {"SEV1", "SEV2", "SEV3", "SEV4"}:
        raise HTTPException(422, "Invalid severity")
    for field, value in changes.items():
        setattr(incident, field, value)
    if changes:
        db.add(IncidentUpdate(incident_id=incident.id, user_id=user.id, message="Incident details updated: " + ", ".join(sorted(changes))))
    db.commit()
    db.refresh(incident)
    return incident_dict(incident)

@app.post("/api/incidents/{incident_id}/comments")
def comment_incident(incident_id: int, data: CommentIn, db: Session = Depends(get_db), user: User = Depends(require_roles("admin", "engineer"))):
    incident = db.get(Incident, incident_id)
    if not incident:
        raise HTTPException(404, "Incident not found")
    update = IncidentUpdate(incident_id=incident.id, user_id=user.id, message=data.message)
    db.add(update)
    db.commit()
    db.refresh(update)
    return {"id": update.id, "message": update.message, "created_at": update.created_at}

@app.get("/api/users")
def list_users(db: Session = Depends(get_db), user: User = Depends(require_roles("admin"))):
    return [UserOut.model_validate(item).model_dump() for item in db.scalars(select(User).order_by(User.id)).all()]

@app.post("/api/users", response_model=UserOut, status_code=201)
def create_user(data: UserCreateIn, db: Session = Depends(get_db), user: User = Depends(require_roles("admin"))):
    if data.role not in {"admin", "engineer", "viewer"}:
        raise HTTPException(422, "Invalid role")
    if db.scalar(select(User).where(User.email == data.email)):
        raise HTTPException(409, "Email already registered")
    created = User(email=data.email, name=data.name, password_hash=hash_password(data.password), role=data.role)
    db.add(created)
    db.commit()
    db.refresh(created)
    return created

@app.patch("/api/users/{user_id}/role", response_model=UserOut)
def change_user_role(user_id: int, role: str, db: Session = Depends(get_db), user: User = Depends(require_roles("admin"))):
    target = db.get(User, user_id)
    if not target:
        raise HTTPException(404, "User not found")
    if role not in {"admin", "engineer", "viewer"}:
        raise HTTPException(422, "Invalid role")
    if target.id == user.id and role != "admin":
        raise HTTPException(409, "You cannot remove your own admin role")
    target.role = role
    db.commit()
    db.refresh(target)
    return target
