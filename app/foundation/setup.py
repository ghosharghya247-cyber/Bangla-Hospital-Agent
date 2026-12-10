"""Tenant configuration and team administration."""
from datetime import date, time
from typing import Annotated
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException
from fastapi.encoders import jsonable_encoder
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator
from sqlalchemy import delete, insert, select, update
from sqlalchemy.exc import IntegrityError

from app.foundation import schema_v1 as s
from app.foundation.identity import Role

Name = Annotated[str, Field(min_length=1, max_length=200)]
Description = Annotated[str, Field(max_length=4000)]
Identifier = Annotated[str, Field(min_length=1, max_length=80)]
Capacity = Annotated[int, Field(ge=1, le=1000)]
Money = Annotated[int, Field(ge=0, le=1_000_000)]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Hospital(Input):
    name: Name
    greeting: Description
    emergency: Description
    address: Description | None = None
    emergency_number: Name | None = None
    voice: Name | None = None
    working_hours: Description | None = None
    fallback_number: Name | None = None


class Line(Input):
    number: Name
    active: bool = True


class Department(Input):
    name_bn: Name
    name_en: Name | None = None
    description: Description | None = None
    keywords: list[Name] = Field(default_factory=list, max_length=100)


class Doctor(Input):
    name: Name
    name_en: Name | None = None
    degrees: Description | None = None
    department_id: Identifier
    fee: Money
    serial_limit: Capacity
    active: bool = True


class Schedule(Input):
    doctor_id: Identifier
    weekday: int = Field(ge=0, le=6)
    starts_at: time
    ends_at: time
    capacity: Capacity

    @model_validator(mode="after")
    def local_hours(self):
        if self.starts_at.tzinfo or self.ends_at.tzinfo or self.starts_at >= self.ends_at:
            raise ValueError("Use ascending local Dhaka times")
        return self


class Leave(Input):
    doctor_id: Identifier
    day: date
    note: Description | None = None


class Session(Input):
    doctor_id: Identifier
    date: date
    arrival: time
    capacity: Capacity

    @model_validator(mode="after")
    def minute_precision(self):
        if self.arrival.tzinfo or self.arrival.second or self.arrival.microsecond:
            raise ValueError("Use HH:MM in Asia/Dhaka")
        return self


class Package(Input):
    name: Name
    tests: list[Name] = Field(min_length=1, max_length=100)
    price: Money
    valid_from: date | None = None
    valid_until: date | None = None


class FAQ(Input):
    question: Name
    answer: Description
    category: Name


class TeamChange(Input):
    role: Role
    active: bool


RESOURCES = {
    "lines": (s.lines, Line), "departments": (s.departments, Department), "doctors": (s.doctors, Doctor),
    "schedules": (s.schedules, Schedule), "leave": (s.leaves, Leave), "sessions": (s.sessions, Session),
    "packages": (s.packages, Package), "faqs": (s.faqs, FAQ),
}


def in_tenant(table, tenant, item=None):
    clause = table.c.hospital_id == tenant
    return clause if item is None else clause & (table.c.id == item)


def write_audit(connection, access, action, table, item, *, before=None, after=None):
    connection.execute(insert(s.audit).values(
        hospital_id=access.tenant, id=str(uuid4()), actor_id=access.user_id, action=action,
        entity=table.name, entity_id=item, before=jsonable_encoder(before), after=jsonable_encoder(after),
    ))


def values_for(model, payload):
    try:
        values = model.model_validate(payload).model_dump()
    except ValidationError as exc:
        raise HTTPException(422, exc.errors(include_url=False, include_input=False, include_context=False)) from None
    if model is Session:
        values["date"] = values["date"].isoformat()
        values["arrival"] = values["arrival"].strftime("%H:%M")
    elif model is Leave:
        values["day"] = values["day"].isoformat()
    return values


def configuration_routes(db, identity):
    router = APIRouter(prefix="/api")

    def admin(access=Depends(identity)):
        if access.role != "hospital-admin":
            raise HTTPException(403, "Hospital admin role required")
        return access

    def resource(key):
        try:
            return RESOURCES[key]
        except KeyError:
            raise HTTPException(404, "Unknown setup resource") from None

    @router.get("/setup/hospital")
    def read_hospital(access=Depends(admin)):
        with db.transaction(access.tenant) as c:
            return dict(c.execute(select(s.hospitals).where(s.hospitals.c.id == access.tenant)).mappings().one())

    @router.put("/setup/hospital")
    def write_hospital(payload: Hospital, access=Depends(admin)):
        with db.transaction(access.tenant) as c:
            clause = s.hospitals.c.id == access.tenant
            before = dict(c.execute(select(s.hospitals).where(clause).with_for_update()).mappings().one())
            result = dict(c.execute(update(s.hospitals).where(clause).values(
                **payload.model_dump()).returning(s.hospitals)).mappings().one())
            write_audit(c, access, "update", s.hospitals, access.tenant, before=before, after=result)
            return result

    @router.get("/setup/{kind}")
    def read_config(kind: str, access=Depends(admin)):
        table, _ = resource(kind)
        with db.transaction(access.tenant) as c:
            return [dict(row) for row in c.execute(select(table).where(
                in_tenant(table, access.tenant)).order_by(table.c.id).limit(200)).mappings()]

    @router.get("/setup/{kind}/{item}")
    def read_item(kind: str, item: str, access=Depends(admin)):
        table, _ = resource(kind)
        with db.transaction(access.tenant) as c:
            row = c.execute(select(table).where(in_tenant(table, access.tenant, item))).mappings().one_or_none()
            if row is None:
                raise HTTPException(404, "Configuration not found")
            return dict(row)

    def write_config(kind, item, payload, access, *, create=False):
        table, model = resource(kind)
        values = values_for(model, payload)
        try:
            with db.transaction(access.tenant) as c:
                before = None
                clause = in_tenant(table, access.tenant, item)
                if not create:
                    row = c.execute(select(table).where(clause).with_for_update()).mappings().one_or_none()
                    if row is None:
                        raise HTTPException(404, "Configuration not found")
                    before = dict(row)
                if model in (Session, Schedule):
                    limit = c.scalar(select(s.doctors.c.serial_limit).where(
                        in_tenant(s.doctors, access.tenant, values["doctor_id"])))
                    if limit is None or values["capacity"] > limit:
                        raise HTTPException(409, "Doctor or session capacity is unavailable")
                if model is Session and before and before["next_serial"] > 1:
                    if (
                        any(before[field] != values[field] for field in ("date", "doctor_id", "arrival"))
                        or values["capacity"] < before["next_serial"] - 1
                    ):
                        raise HTTPException(409, "A session with issued serials cannot be moved or overfilled")
                if create:
                    change = insert(table).values(hospital_id=access.tenant, id=item, **values)
                else:
                    change = update(table).where(clause).values(**values)
                after = dict(c.execute(change.returning(table)).mappings().one())
                write_audit(c, access, "create" if create else "update", table, item, before=before, after=after)
                return after
        except IntegrityError:
            raise HTTPException(409, "Configuration conflicts with tenant data") from None

    @router.post("/setup/{kind}", status_code=201)
    def create_item(kind: str, payload: dict, access=Depends(admin)):
        return write_config(kind, str(uuid4()), payload, access, create=True)

    @router.put("/setup/{kind}/{item}")
    def update_item(kind: str, item: str, payload: dict, access=Depends(admin)):
        return write_config(kind, item, payload, access)

    @router.delete("/setup/{kind}/{item}", status_code=204)
    def delete_item(kind: str, item: str, access=Depends(admin)):
        table, _ = resource(kind)
        try:
            with db.transaction(access.tenant) as c:
                row = c.execute(delete(table).where(in_tenant(table, access.tenant, item))
                                .returning(table)).mappings().one_or_none()
                if row is None:
                    raise HTTPException(404, "Configuration not found")
                write_audit(c, access, "delete", table, item, before=dict(row))
        except IntegrityError:
            raise HTTPException(409, "Configuration is still in use") from None

    @router.get("/team")
    def team(access=Depends(admin)):
        fields = (s.users.c.id, s.users.c.name, s.users.c.email, s.users.c.role, s.users.c.active)
        with db.transaction(access.tenant) as c:
            return [dict(row) for row in c.execute(select(*fields).where(
                in_tenant(s.users, access.tenant)).order_by(s.users.c.id).limit(200)).mappings()]

    @router.put("/team/{item}")
    def update_team(item: str, payload: TeamChange, access=Depends(admin)):
        if item == access.user_id:
            raise HTTPException(409, "Use a separate tenant admin to change your membership")
        with db.transaction(access.tenant) as c:
            clause = in_tenant(s.users, access.tenant, item)
            old = c.execute(select(s.users.c.role, s.users.c.active).where(clause)
                            .with_for_update()).mappings().one_or_none()
            if old is None:
                raise HTTPException(404, "Team member not found")
            values = payload.model_dump()
            c.execute(update(s.users).where(clause).values(**values))
            write_audit(c, access, "update", s.users, item, before=dict(old), after=values)
            return {"id": item, **values}

    return router
