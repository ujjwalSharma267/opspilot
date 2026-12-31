"""Idempotent CLI script to seed realistic OpsPilot demo data for walkthroughs."""

from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from .database import SessionLocal
from .models import Deployment, Incident, IncidentEvent, Service, User
from .security import hash_password


def seed() -> dict[str, int]:
    created = {"users": 0, "services": 0, "incidents": 0, "deployments": 0}
    now = datetime.now(timezone.utc)

    with SessionLocal() as db:
        demo_users = [
            ("admin@opspilot.dev", "Demo Admin", "AdminDemo!2026", "admin"),
            ("engineer@opspilot.dev", "Demo Engineer", "EngineerDemo!2026", "engineer"),
            ("viewer@opspilot.dev", "Demo Viewer", "ViewerDemo!2026", "viewer"),
        ]
        users_by_email: dict[str, User] = {}
        for email, full_name, password, role in demo_users:
            existing = db.scalar(select(User).where(User.email == email))
            if existing is None:
                existing = User(
                    email=email,
                    full_name=full_name,
                    password_hash=hash_password(password),
                    role=role,
                )
                db.add(existing)
                created["users"] += 1
            users_by_email[email] = existing
        db.flush()

        demo_services = [
            (
                "Payments API",
                "Platform",
                "prod",
                "https://github.com/example/payments",
                "healthy",
            ),
            (
                "Customer Portal",
                "Web",
                "prod",
                "https://github.com/example/portal",
                "degraded",
            ),
            ("Identity Service", "Security", "staging", None, "healthy"),
            (
                "Webhook Dispatcher",
                "Integrations",
                "prod",
                "https://github.com/example/webhooks",
                "healthy",
            ),
        ]
        services_by_name: dict[str, Service] = {}
        for name, owner, env, repo_url, health in demo_services:
            existing = db.scalar(
                select(Service).where(Service.name == name, Service.environment == env)
            )
            if existing is None:
                existing = Service(
                    name=name,
                    owner=owner,
                    environment=env,
                    repo_url=repo_url,
                    health_status=health,
                )
                db.add(existing)
                created["services"] += 1
            services_by_name[name] = existing
        db.flush()

        admin = users_by_email["admin@opspilot.dev"]
        engineer = users_by_email["engineer@opspilot.dev"]

        if not db.scalar(select(Incident.id)):
            inc1 = Incident(
                title="Checkout latency spike after release",
                description="p95 checkout API latency crossed 1.8s following deploy v2.14.0.",
                severity="SEV2",
                status="investigating",
                service_id=services_by_name["Payments API"].id,
                assignee_id=engineer.id,
                assignee_label=engineer.full_name,
                created_by=admin.id,
                created_at=now - timedelta(hours=3),
            )
            inc2 = Incident(
                title="Portal login retries increasing",
                description="Intermittent 502 responses observed from auth gateway edge nodes.",
                severity="SEV1",
                status="open",
                service_id=services_by_name["Customer Portal"].id,
                assignee_id=admin.id,
                assignee_label=admin.full_name,
                created_by=engineer.id,
                created_at=now - timedelta(minutes=45),
            )
            inc3 = Incident(
                title="Webhook queue backlog cleared",
                description="Retry backoff stalled outbound webhooks before worker scale-up.",
                severity="SEV3",
                status="resolved",
                service_id=services_by_name["Webhook Dispatcher"].id,
                assignee_id=engineer.id,
                assignee_label=engineer.full_name,
                created_by=engineer.id,
                created_at=now - timedelta(hours=6),
                resolved_at=now - timedelta(hours=5, minutes=18),
            )
            db.add_all([inc1, inc2, inc3])
            db.flush()
            db.add_all(
                [
                    IncidentEvent(
                        incident_id=inc1.id,
                        author_id=engineer.id,
                        kind="status_change",
                        body="Started correlating latency metrics with deploy v2.14.0.",
                        old_status="open",
                        new_status="investigating",
                    ),
                    IncidentEvent(
                        incident_id=inc3.id,
                        author_id=engineer.id,
                        kind="status_change",
                        body="Scaled dispatcher replicas from 2 to 4; queue drained.",
                        old_status="investigating",
                        new_status="resolved",
                    ),
                ]
            )
            created["incidents"] = 3

        if not db.scalar(select(Deployment.id)):
            db.add_all(
                [
                    Deployment(
                        service_id=services_by_name["Payments API"].id,
                        version="v2.14.0",
                        environment="prod",
                        status="succeeded",
                        deployed_by_id=engineer.id,
                        deployed_by_label=engineer.full_name,
                        deployed_at=now - timedelta(hours=4),
                    ),
                    Deployment(
                        service_id=services_by_name["Customer Portal"].id,
                        version="v4.8.2",
                        environment="prod",
                        status="rolled_back",
                        deployed_by_id=admin.id,
                        deployed_by_label=admin.full_name,
                        deployed_at=now - timedelta(days=1),
                    ),
                    Deployment(
                        service_id=services_by_name["Identity Service"].id,
                        version="v1.19.1",
                        environment="staging",
                        status="succeeded",
                        deployed_by_id=engineer.id,
                        deployed_by_label=engineer.full_name,
                        deployed_at=now - timedelta(days=2),
                    ),
                ]
            )
            created["deployments"] = 3

        db.commit()
    return created


if __name__ == "__main__":
    summary = seed()
    print(f"Seed complete: {summary}")
