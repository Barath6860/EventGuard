import hmac
import json
import os
from dataclasses import dataclass
from datetime import UTC, datetime
from ipaddress import ip_address
from pathlib import Path

import jwt
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field, SecretStr, ValidationError
from starlette.concurrency import run_in_threadpool

from backend.app.passwords import hash_password
from backend.app.runtime import in_container

COOKIE = "eventguard_session"
COOKIE_PATH = "/api/auth"
COOKIE_SCOPE = "/"
IDLE_SECONDS = 60 * 60
ABSOLUTE_SECONDS = 8 * 60 * 60
RENEWAL_INTERVAL_SECONDS = 15
ISSUER = "eventguard"
AUDIENCE = "eventguard-dashboard"


@dataclass(frozen=True)
class LocalAccount:
    username: str
    salt: bytes
    password_digest: bytes
    signing_key: bytes
    display_name: str | None = None


class Credentials(BaseModel):
    model_config = ConfigDict(extra="forbid")
    username: str = Field(min_length=1, max_length=64)
    password: SecretStr = Field(min_length=1, max_length=256)


class SessionView(BaseModel):
    username: str
    display_name: str
    expires_at: datetime
    absolute_expires_at: datetime


def auth_directory() -> Path:
    return Path(__file__).resolve().parents[2] / ".env.auth-local"


def load_account() -> LocalAccount:
    path = Path(os.getenv("EVENTGUARD_AUTH_CONFIG") or auth_directory() / "local-auth.json")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        account = LocalAccount(data["username"], bytes.fromhex(data["salt"]),
                               bytes.fromhex(data["password_digest"]), bytes.fromhex(data["signing_key"]),
                               data.get("display_name"))
        if not isinstance(account.username, str) or not account.username or len(account.signing_key) < 32:
            raise ValueError("Invalid auth configuration")
        if len(account.salt) < 16 or len(account.password_digest) != 64:
            raise ValueError("Invalid password configuration")
        if account.display_name is not None and (
            not isinstance(account.display_name, str) or not 1 <= len(account.display_name.strip()) <= 64
        ):
            raise ValueError("Invalid display name")
        return account
    except (OSError, ValueError, KeyError, TypeError) as error:
        raise HTTPException(503, "Local sign-in is not configured.", headers={"Cache-Control": "no-store"}) from error


def is_local_client(request: Request) -> bool:
    try:
        if request.client is not None and ip_address(request.client.host).is_loopback:
            return True
    except ValueError:
        pass

    if not in_container() or request.url.hostname not in ("localhost", "127.0.0.1", "::1"):
        return False
    if request.scope.get("eventguard.local_bridge") is True:
        return True
    supplied = request.headers.get("X-EventGuard-Local-Proxy")
    secret_path = os.getenv("EVENTGUARD_PROXY_TOKEN_FILE")
    if not supplied or not secret_path:
        return False
    try:
        expected = Path(secret_path).read_bytes().strip()
    except OSError:
        return False
    return len(expected) == 64 and hmac.compare_digest(supplied.encode("latin-1"), expected)


def require_local(request: Request) -> None:
    if not is_local_client(request) or request.url.hostname not in ("localhost", "127.0.0.1", "::1"):
        raise HTTPException(404, "Not found.")


def session_cookie_name() -> str:
    return "eventguard_docker_session" if in_container() else COOKIE


def require_same_origin(request: Request) -> None:
    origin = request.headers.get("origin")
    if origin != f"{request.url.scheme}://{request.url.netloc}":
        raise HTTPException(403, "This action requires a same-origin request.")


def unauthorized(detail="Sign in to continue.") -> HTTPException:
    return HTTPException(401, detail, headers={"Cache-Control": "no-store"})


router = APIRouter(prefix=COOKIE_PATH, tags=["local sign-in"], dependencies=[Depends(require_local)])


def session_now() -> int:
    return int(datetime.now(UTC).timestamp())


def session_view(account: LocalAccount, started: int, active: int) -> SessionView:
    absolute = started + ABSOLUTE_SECONDS
    return SessionView(
        username=account.username,
        display_name=account.display_name or account.username,
        expires_at=datetime.fromtimestamp(min(active + IDLE_SECONDS, absolute), UTC),
        absolute_expires_at=datetime.fromtimestamp(absolute, UTC),
    )


def issue_session(request: Request, response: Response, account: LocalAccount, started: int, now: int) -> SessionView:
    view = session_view(account, started, now)
    expires = int(view.expires_at.timestamp())
    token = jwt.encode(
        {"sub": account.username, "iss": ISSUER, "aud": AUDIENCE,
         "iat": started, "active_at": now, "exp": expires},
        account.signing_key,
        algorithm="HS256",
    )
    response.set_cookie(session_cookie_name(), token, max_age=expires - now, path=COOKIE_SCOPE,
                        httponly=True, samesite="strict", secure=request.url.scheme == "https")
    return view


def read_session(request: Request, now: int) -> tuple[LocalAccount, int, int]:
    token = request.cookies.get(session_cookie_name())
    if not token:
        raise unauthorized()
    return verify_session(token, now, load_account())


def verify_session(token: str, now: int, account: LocalAccount) -> tuple[LocalAccount, int, int]:
    try:
        # Use the same server clock to enforce both limits for all auth routes.
        claims = jwt.decode(
            token, account.signing_key, algorithms=["HS256"], issuer=ISSUER, audience=AUDIENCE,
            options={"require": ["sub", "iss", "aud", "iat", "active_at", "exp"],
                     "verify_iat": False, "verify_exp": False},
        )
    except jwt.InvalidTokenError as error:
        raise unauthorized() from error
    started, active, expires = claims["iat"], claims["active_at"], claims["exp"]
    if claims["sub"] != account.username or any(type(value) is not int for value in (started, active, expires)):
        raise unauthorized()
    if not (started <= active <= now < expires and expires == min(active + IDLE_SECONDS, started + ABSOLUTE_SECONDS)):
        raise unauthorized("Your session expired. Sign in again to continue.")
    return account, started, active


def require_dashboard_session(request: Request) -> None:
    read_session(request, session_now())


@router.post("/login", response_model=SessionView, dependencies=[Depends(require_same_origin)])
async def login(request: Request, response: Response) -> SessionView:
    try:
        # Keep credential values out of schema error responses.
        body = bytearray()
        async for chunk in request.stream():
            if len(body) + len(chunk) > 4096:
                raise HTTPException(413, "Sign-in request is too large.")
            body.extend(chunk)
        credentials = Credentials.model_validate_json(bytes(body))
    except ValidationError as error:
        raise HTTPException(422, "Enter a valid username and password.") from error

    account = load_account()
    digest = await run_in_threadpool(hash_password, credentials.password.get_secret_value(), account.salt)
    digest_matches = hmac.compare_digest(digest, account.password_digest)
    if not digest_matches or credentials.username != account.username:
        raise unauthorized("Incorrect username or password.")

    now = session_now()
    response.headers["Cache-Control"] = "no-store"
    # Clear the narrower Milestone 14 cookie so it cannot shadow the dashboard cookie.
    response.delete_cookie(session_cookie_name(), path=COOKIE_PATH, httponly=True, samesite="strict",
                           secure=request.url.scheme == "https")
    return issue_session(request, response, account, now, now)


@router.get("/session", response_model=SessionView)
def session(request: Request, response: Response) -> SessionView:
    account, started, active = read_session(request, session_now())
    response.headers["Cache-Control"] = "no-store"
    return session_view(account, started, active)


@router.post("/renew", response_model=SessionView, dependencies=[Depends(require_same_origin)])
def renew(request: Request, response: Response) -> SessionView:
    now = session_now()
    account, started, active = read_session(request, now)
    response.headers["Cache-Control"] = "no-store"
    if now - active < RENEWAL_INTERVAL_SECONDS:
        return session_view(account, started, active)
    return issue_session(request, response, account, started, now)


@router.post("/logout", status_code=204, dependencies=[Depends(require_same_origin)])
def logout(request: Request) -> Response:
    response = Response(status_code=204, headers={"Cache-Control": "no-store"})
    response.delete_cookie(session_cookie_name(), path=COOKIE_SCOPE, httponly=True, samesite="strict",
                           secure=request.url.scheme == "https")
    response.delete_cookie(session_cookie_name(), path=COOKIE_PATH, httponly=True, samesite="strict",
                           secure=request.url.scheme == "https")
    return response
