from datetime import datetime, timezone
from typing import List, Optional
from uuid import UUID, uuid4

from sqlalchemy import Column, DateTime, ForeignKey, Index, UniqueConstraint
from sqlmodel import Field, Relationship, SQLModel


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class User(SQLModel, table=True):
    __tablename__ = "users"

    id: UUID = Field(default_factory=uuid4, primary_key=True)
    email: str = Field(max_length=255, unique=True, index=True)
    full_name: str = Field(max_length=120)
    password_hash: str = Field(max_length=255)
    role: str = Field(default="viewer", max_length=20)
    is_active: bool = Field(default=True)
    created_at: datetime = Field(
        default_factory=utcnow, sa_type=DateTime(timezone=True)
    )
    updated_at: datetime = Field(
        default_factory=utcnow, sa_type=DateTime(timezone=True)
    )


class Service(SQLModel, table=True):
    __tablename__ = "services"
    __table_args__ = (
        UniqueConstraint("name", "environment", name="uq_services_name_environment"),
    )

    id: UUID = Field(default_factory=uuid4, primary_key=True)
    name: str = Field(max_length=120)
    owner: str = Field(max_length=120)
    environment: str = Field(default="dev", max_length=40)
    repo_url: str | None = Field(default=None, max_length=500)
    health_status: str = Field(default="healthy", max_length=20)
    created_at: datetime = Field(
        default_factory=utcnow, sa_type=DateTime(timezone=True)
    )
    updated_at: datetime = Field(
        default_factory=utcnow, sa_type=DateTime(timezone=True)
    )


class Incident(SQLModel, table=True):
    __tablename__ = "incidents"
    __table_args__ = (
        Index(
            "ix_incidents_status_severity_service", "status", "severity", "service_id"
        ),
    )

    id: UUID = Field(default_factory=uuid4, primary_key=True)
    title: str = Field(max_length=200)
    description: str
    severity: str = Field(default="SEV3", max_length=10)
    status: str = Field(default="open", max_length=30)
    service_id: UUID = Field(foreign_key="services.id")
    assignee_id: UUID | None = Field(default=None, foreign_key="users.id")
    assignee_label: str | None = Field(default=None, max_length=120)
    created_by: UUID = Field(foreign_key="users.id")
    created_at: datetime = Field(
        default_factory=utcnow, sa_type=DateTime(timezone=True)
    )
    updated_at: datetime = Field(
        default_factory=utcnow, sa_type=DateTime(timezone=True)
    )
    resolved_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True))
    closed_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True))

    service: Service = Relationship()
    assignee_user: Optional["User"] = Relationship(
        sa_relationship_kwargs={"foreign_keys": "Incident.assignee_id"}
    )
    events: List["IncidentEvent"] = Relationship(
        sa_relationship_kwargs={
            "cascade": "all, delete-orphan",
            "order_by": "IncidentEvent.created_at",
        }
    )


class IncidentEvent(SQLModel, table=True):
    __tablename__ = "incident_events"

    id: UUID = Field(default_factory=uuid4, primary_key=True)
    incident_id: UUID = Field(
        sa_column=Column(ForeignKey("incidents.id", ondelete="CASCADE"), nullable=False)
    )
    author_id: UUID = Field(foreign_key="users.id")
    kind: str = Field(max_length=30)
    body: str
    old_status: str | None = Field(default=None, max_length=30)
    new_status: str | None = Field(default=None, max_length=30)
    created_at: datetime = Field(
        default_factory=utcnow, sa_type=DateTime(timezone=True)
    )


class Deployment(SQLModel, table=True):
    __tablename__ = "deployments"
    __table_args__ = (
        Index("ix_deployments_service_deployed", "service_id", "deployed_at"),
    )

    id: UUID = Field(default_factory=uuid4, primary_key=True)
    service_id: UUID = Field(foreign_key="services.id")
    version: str = Field(max_length=120)
    environment: str = Field(max_length=40)
    status: str = Field(default="pending", max_length=30)
    deployed_by_id: UUID | None = Field(default=None, foreign_key="users.id")
    deployed_by_label: str = Field(max_length=120)
    deployed_at: datetime = Field(
        default_factory=utcnow, sa_type=DateTime(timezone=True)
    )
    created_at: datetime = Field(
        default_factory=utcnow, sa_type=DateTime(timezone=True)
    )
    updated_at: datetime = Field(
        default_factory=utcnow, sa_type=DateTime(timezone=True)
    )

    service: Service = Relationship()
    deployer: Optional["User"] = Relationship(
        sa_relationship_kwargs={"foreign_keys": "Deployment.deployed_by_id"}
    )


class AuditLog(SQLModel, table=True):
    __tablename__ = "audit_logs"
    __table_args__ = (
        Index("ix_audit_logs_resource", "resource_type", "resource_id"),
        Index("ix_audit_logs_created_at", "created_at"),
    )

    id: UUID = Field(default_factory=uuid4, primary_key=True)
    actor_id: UUID | None = Field(default=None, foreign_key="users.id")
    actor_email: str | None = Field(default=None, max_length=255)
    action: str = Field(max_length=60, index=True)
    resource_type: str = Field(max_length=40, index=True)
    resource_id: str | None = Field(default=None, max_length=100)
    details_json: str = Field(default="{}")
    request_id: str | None = Field(default=None, max_length=100)
    created_at: datetime = Field(
        default_factory=utcnow, sa_type=DateTime(timezone=True)
    )


class RefreshToken(SQLModel, table=True):
    __tablename__ = "refresh_tokens"
    __table_args__ = (Index("ix_refresh_tokens_family_id", "family_id"),)

    id: UUID = Field(default_factory=uuid4, primary_key=True)
    user_id: UUID = Field(
        sa_column=Column(
            ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
        )
    )
    family_id: UUID
    token_hash: str = Field(max_length=64, unique=True, index=True)
    expires_at: datetime = Field(sa_type=DateTime(timezone=True))
    revoked_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True))
    replaced_by_id: UUID | None = Field(default=None)
    created_at: datetime = Field(
        default_factory=utcnow, sa_type=DateTime(timezone=True)
    )
