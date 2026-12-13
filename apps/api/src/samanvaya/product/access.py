"""Verified principals, workspace membership and shared daily operation limits."""
from datetime import datetime, timezone
import hashlib
import os
from threading import Lock

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field
from typing import Literal

from .ports import RequestContext
from .store import local_mode, segment, store

router = APIRouter(prefix="/api/v1")
init_lock = Lock()


def verify(token):
    if local_mode() and token == "local":
        return {"uid": "local", "email": "local@example.test"}
    if not token or local_mode() or not os.getenv("GOOGLE_CLOUD_PROJECT"):
        raise HTTPException(401, "Sign in to continue.")
    import firebase_admin
    from firebase_admin import auth
    with init_lock:
        try:
            app = firebase_admin.get_app()
        except ValueError:
            app = firebase_admin.initialize_app(options={"projectId": os.environ["GOOGLE_CLOUD_PROJECT"]})
    try:
        user = auth.verify_id_token(token, app=app)
    except (ValueError, auth.InvalidIdTokenError):
        raise HTTPException(401, "Your sign-in expired. Please sign in again.")
    if not user.get("email_verified") or not user.get("email"):
        raise HTTPException(403, "Verify your email before opening a workspace.")
    return user


def principal(authorization: str = Header("")):
    scheme, _, token = authorization.partition(" ")
    return verify(token if scheme.lower() == "bearer" else "")


def personal(uid):
    return "local" if local_mode() and uid == "local" else hashlib.sha256(uid.encode()).hexdigest()[:32]


def member_context(wid, uid):
    segment(wid)
    segment(uid)
    if wid == personal(uid):
        return RequestContext(uid, wid, frozenset(("admin","buyer","supplier")),
                              frozenset(("demo" if wid == "local" else "primary",)))
    member = store.get(wid, "members", uid)
    if not member or not member.get("roles"):
        raise HTTPException(403, "This account does not have access to that workspace.")
    return RequestContext(uid, wid, frozenset(member["roles"]), frozenset(member["supplier_ids"]),
                          frozenset(member.get("excluded_supplier_ids", ())))


def authorize(wid, token):
    return member_context(wid, verify(token)["uid"])


def context(wid: str, user=Depends(principal)):
    return member_context(wid, user["uid"])


def require_role(ctx, role):
    if role not in ctx.roles:
        raise HTTPException(403, "Your role does not allow this action.")


def own_supply(ctx: RequestContext, item: dict) -> bool:
    """Match trusted workspace identities, independent of the supplier display name."""
    supplier = item.get("supplier_id")
    return (supplier in ctx.supplier_ids or supplier in ctx.excluded_supplier_ids
            or ctx.uid in (item.get("published_by"), item.get("drafted_by")))


def budget(ctx, kind):
    if local_mode():
        return
    # Project-wide counters prevent new workspaces from multiplying paid limits.
    maximum = {"text":100, "extract":30, "write":1000, "inventory":500}[kind]
    maximum = int(os.getenv(f"MAX_DAILY_{kind.upper()}", str(maximum)))
    today = datetime.now(timezone.utc).date().isoformat()
    def consume(tx):
        used = (tx.get("usage", kind) or {})
        count = used.get("count", 0) if used.get("date") == today else 0
        if count >= maximum:
            raise HTTPException(429, "The daily usage limit has been reached. Try again tomorrow.")
        tx.put("usage", kind, {"date": today, "count": count + 1})
    store.atomic("_service_limits", consume)


@router.get("/config")
def configuration():
    return {"local":local_mode(), "projectId":os.getenv("GOOGLE_CLOUD_PROJECT",""),
            "apiKey":os.getenv("FIREBASE_WEB_API_KEY",""), "appId":os.getenv("FIREBASE_APP_ID","")}


@router.get("/me")
def me(workspace: str = Query(""), user=Depends(principal)):
    from .inventory_mcp import connected_suppliers

    uid = user["uid"]
    wid = workspace or personal(uid)
    ctx = member_context(wid, uid)
    profile = store.get(wid, "settings", "profile") or {}
    return {"uid":uid, "email":user["email"], "workspace_id":wid,
            "workspace_name":profile.get("name","My workspace" if wid == personal(uid) else "Shared workspace"),
            "roles":sorted(ctx.roles), "supplier_ids":sorted(ctx.supplier_ids),
            "voice":bool(os.getenv("LIVE_MODEL")), "extraction":bool(os.getenv("TEXT_MODEL")),
            "inventory_suppliers":connected_suppliers(ctx)}


class Profile(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    name: str = Field(min_length=2, max_length=64)


class Member(BaseModel):
    uid: str = Field(pattern=r"^[a-zA-Z0-9_-]{8,128}$")
    role: Literal["buyer","supplier","remove"]
    supplier_id: str = Field(default="", pattern=r"^[a-zA-Z0-9_-]{0,64}$")


@router.put("/workspaces/{wid}/profile")
def rename(wid:str, profile:Profile, ctx=Depends(context)):
    require_role(ctx,"admin")
    budget(ctx,"write")
    store.put(wid,"settings","profile",profile.model_dump())
    return profile


@router.get("/workspaces/{wid}/members")
def members(wid:str, ctx=Depends(context)):
    require_role(ctx,"admin")
    return [{key: m[key] for key in ("uid", "roles", "supplier_ids")}
            for m in store.list(wid,"members") if m.get("roles")]


@router.put("/workspaces/{wid}/members")
def assign(wid:str, member:Member, ctx=Depends(context)):
    from .marketplace import record_affiliations

    require_role(ctx,"admin")
    if member.uid==ctx.uid:
        raise HTTPException(422,"Workspace owners already have access.")
    if member.role=="supplier" and not member.supplier_id:
        raise HTTPException(422,"Choose the supplier this person can manage.")
    if member.role == "supplier" and member.supplier_id in ctx.supplier_ids:
        raise HTTPException(422, "That supplier ID belongs to the owner. Choose a different supplier ID.")
    budget(ctx,"write")
    record={"uid":member.uid,"roles":[] if member.role=="remove" else [member.role],
            "supplier_ids":[member.supplier_id] if member.role=="supplier" else []}
    def update(tx):
        previous = tx.get("members", member.uid) or {}
        excluded = set(previous.get("excluded_supplier_ids", ()))
        excluded.update(previous.get("supplier_ids", ()))
        excluded.update(record["supplier_ids"])
        record_affiliations(tx, member.uid, excluded)
        tx.put("members", member.uid, {**record, "excluded_supplier_ids": sorted(excluded)})
    store.atomic(wid, update)
    return record
