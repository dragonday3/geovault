"""The authenticated user's own account: profile, edit, export, delete.

Identity always comes from the access token (AuthUser). There is no user id in any path or
body here, so one user cannot address another user's account (no BOLA surface).
"""

from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response, status
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse

from app.database import Conn
from app.deps import AppSettings, AuthUser, get_login_limiter, no_store
from app.routers.auth import _clear_session_cookies
from app.schemas.auth import ConsentFields as ConsentIn
from app.schemas.auth import UserOut
from app.schemas.users import (
    DeleteAccountIn,
    MfaCodeIn,
    MfaDisableIn,
    MfaEnabledOut,
    MfaSetupIn,
    MfaSetupOut,
    MfaStatusOut,
    UserUpdateIn,
)
from app.security.audit import audit, client_ip
from app.security.passwords import verify_password
from app.security.rate_limit import LoginLimiter
from app.services import mfa
from app.services import users as svc

router = APIRouter(prefix="/api/users", tags=["users"], dependencies=[Depends(no_store)])


@router.get("/me", response_model=UserOut)
def me(user: AuthUser, conn: Conn):
    return svc.get_me(conn, user.id)


@router.post("/me/consent", response_model=UserOut)
def consent(body: ConsentIn, user: AuthUser, conn: Conn, request: Request):
    """Accept the current privacy notice and confirm 18+ (asked again whenever the notice changes)."""
    row = svc.record_consent(conn, user.id, body.notice_version)
    audit(
        conn, request, "user.consent", actor_id=user.id, target_type="notice", target_id=body.notice_version
    )
    return row


@router.patch("/me", response_model=UserOut)
def update_me(body: UserUpdateIn, user: AuthUser, conn: Conn, request: Request):
    row = svc.update_display_name(conn, user.id, body.display_name)
    audit(conn, request, "user.profile_update", actor_id=user.id, target_type="user", target_id=user.id)
    return row


@router.get("/me/export", responses={200: {"description": "JSON file with all of your data"}})
def export_me(user: AuthUser, conn: Conn, request: Request):
    data = svc.export_data(conn, user.id)
    audit(conn, request, "user.export", actor_id=user.id, target_type="user", target_id=user.id)
    return JSONResponse(
        jsonable_encoder(data),
        headers={
            "Content-Disposition": 'attachment; filename="geovault-export.json"',
            "Cache-Control": "no-store",
        },
    )


@router.delete(
    "/me",
    status_code=status.HTTP_204_NO_CONTENT,
    responses={403: {"description": "Password incorrect"}, 409: {"description": "Last administrator"}},
)
def delete_me(
    body: DeleteAccountIn,
    user: AuthUser,
    conn: Conn,
    request: Request,
    limiter: Annotated[LoginLimiter, Depends(get_login_limiter)],
):
    ip = client_ip(request)
    if wait := limiter.retry_after(user.email, ip):
        return JSONResponse(
            {"detail": "Too many attempts. Try again later."}, 429, headers={"Retry-After": str(wait)}
        )
    pw_hash = conn.execute("SELECT password_hash FROM users WHERE id = %s", (user.id,)).fetchone()
    if not verify_password(pw_hash["password_hash"], body.password):
        limiter.failed(user.email, ip)
        audit(conn, request, "user.delete_denied", actor_id=user.id, target_type="user", target_id=user.id)
        return JSONResponse({"detail": "Password is incorrect."}, status.HTTP_403_FORBIDDEN)

    # Audit first, while the actor still exists; the row survives anonymisation.
    audit(conn, request, "user.delete", actor_id=user.id, target_type="user", target_id=user.id)
    try:
        svc.delete_account(conn, user.id, request.app.state.photo_store)
    except svc.LastAdminError as exc:
        conn.rollback()
        return JSONResponse({"detail": str(exc)}, status.HTTP_409_CONFLICT)
    resp = Response(status_code=status.HTTP_204_NO_CONTENT)
    _clear_session_cookies(resp)
    return resp


# --- multi-factor authentication (TOTP) ------------------------------------------------------


def _password_denied(conn, request, user, password, limiter) -> JSONResponse | None:
    """Shared re-authentication: rate-limited like sign-in; failures audited."""
    ip = client_ip(request)
    if wait := limiter.retry_after(user.email, ip):
        return JSONResponse(
            {"detail": "Too many attempts. Try again later."}, 429, headers={"Retry-After": str(wait)}
        )
    row = conn.execute("SELECT password_hash FROM users WHERE id = %s", (user.id,)).fetchone()
    if not verify_password(row["password_hash"], password):
        limiter.failed(user.email, ip)
        audit(conn, request, "user.mfa_denied", actor_id=user.id, target_type="user", target_id=user.id)
        return JSONResponse({"detail": "Password is incorrect."}, status.HTTP_403_FORBIDDEN)
    return None


@router.get("/me/mfa", response_model=MfaStatusOut)
def mfa_status(user: AuthUser, conn: Conn):
    return MfaStatusOut(
        enabled=user.mfa_enabled, recovery_codes_remaining=mfa.remaining_recovery_codes(conn, user.id)
    )


@router.post("/me/mfa/setup", response_model=MfaSetupOut, responses={403: {}, 409: {}})
def mfa_setup(
    body: MfaSetupIn,
    user: AuthUser,
    conn: Conn,
    request: Request,
    settings: AppSettings,
    limiter: Annotated[LoginLimiter, Depends(get_login_limiter)],
):
    """Step 1: re-authenticate, then get a new secret to add to an authenticator app."""
    if denied := _password_denied(conn, request, user, body.password, limiter):
        return denied
    try:
        secret, uri = mfa.setup(conn, user.id, user.email, settings.mfa_key.get_secret_value())
    except mfa.MfaError as exc:
        return JSONResponse({"detail": str(exc)}, status.HTTP_409_CONFLICT)
    audit(conn, request, "user.mfa_setup", actor_id=user.id, target_type="user", target_id=user.id)
    return MfaSetupOut(secret=secret, otpauth_uri=uri)


def _code_throttled(request, user, limiter) -> JSONResponse | None:
    """Every place a TOTP or recovery code is checked shares one per-account budget with the
    sign-in step (key mfa:<user id>), so codes cannot be guessed through a side door."""
    if wait := limiter.retry_after(f"mfa:{user.id}", client_ip(request)):
        return JSONResponse(
            {"detail": "Too many attempts. Try again later."}, 429, headers={"Retry-After": str(wait)}
        )
    return None


@router.post("/me/mfa/enable", response_model=MfaEnabledOut, responses={400: {}, 429: {}})
def mfa_enable(
    body: MfaCodeIn,
    user: AuthUser,
    conn: Conn,
    request: Request,
    settings: AppSettings,
    limiter: Annotated[LoginLimiter, Depends(get_login_limiter)],
):
    """Step 2: prove the authenticator works. MFA turns on, recovery codes are shown ONCE, and
    every session (including this one) is revoked so the next sign-in passes MFA."""
    if throttled := _code_throttled(request, user, limiter):
        return throttled
    try:
        codes = mfa.enable(conn, user.id, body.code, settings.mfa_key.get_secret_value())
    except mfa.MfaError as exc:
        limiter.failed(f"mfa:{user.id}", client_ip(request))
        audit(
            conn, request, "user.mfa_enable_failed", actor_id=user.id, target_type="user", target_id=user.id
        )
        return JSONResponse({"detail": str(exc)}, status.HTTP_400_BAD_REQUEST)
    audit(conn, request, "user.mfa_enabled", actor_id=user.id, target_type="user", target_id=user.id)
    resp = JSONResponse(
        MfaEnabledOut(recovery_codes=codes).model_dump(), headers={"Cache-Control": "no-store"}
    )
    _clear_session_cookies(resp)
    return resp


@router.delete("/me/mfa", status_code=status.HTTP_204_NO_CONTENT, responses={400: {}, 403: {}, 429: {}})
def mfa_disable(
    body: MfaDisableIn,
    user: AuthUser,
    conn: Conn,
    request: Request,
    settings: AppSettings,
    limiter: Annotated[LoginLimiter, Depends(get_login_limiter)],
):
    """Turn MFA off: needs the password AND a current code (or a recovery code)."""
    if denied := _password_denied(conn, request, user, body.password, limiter):
        return denied
    if throttled := _code_throttled(request, user, limiter):
        return throttled
    key = settings.mfa_key.get_secret_value()
    if not user.mfa_enabled or mfa.verify_login(conn, user.id, body.code, key) is None:
        limiter.failed(f"mfa:{user.id}", client_ip(request))
        audit(conn, request, "user.mfa_denied", actor_id=user.id, target_type="user", target_id=user.id)
        return JSONResponse({"detail": "That code is not valid."}, status.HTTP_400_BAD_REQUEST)
    mfa.disable(conn, user.id)
    audit(conn, request, "user.mfa_disabled", actor_id=user.id, target_type="user", target_id=user.id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
