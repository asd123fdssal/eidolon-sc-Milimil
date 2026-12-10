"""Signing browsers in: sessions kept in the store, held by the browser in a cookie.

The cookie is httpOnly, so no script on the page can read it, and SameSite=Lax, so other
sites' pages cannot make the browser send it with their forms; over HTTPS in production
it is Secure as well. On top of that every request that changes something must come
from the site's own origin (`origin_allowed`). A session lasts `SESSION_LIFETIME` after it
was last used; each renewal renews the cookie too.
"""

import os
import re
from collections.abc import Awaitable, Callable
from typing import TYPE_CHECKING, Annotated
from urllib.parse import urlsplit

from fastapi import Depends, Header, HTTPException, Request, Response
from fastapi.responses import JSONResponse

from eidolon.config import Settings
from eidolon.store import SESSION_LIFETIME, User

if TYPE_CHECKING:
    from eidolon.assembly import Backend

SESSION_COOKIE = "eidolon_session"

_SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}
_LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}
# Browser actions on the configured tunnel. Keep development-only routes local.
_TUNNEL_WRITE_PATHS = {
    "POST": re.compile(
        r"/api/(?:offer|conversations(?:/[^/]+/(?:turns|(?:messages|reach-outs)/[^/]+/read-aloud))?"
        r"|groups|group/[^/]+/(?:name|on|members|messages|topic)|groups/all-on"
        r"|account/(?:consent|logout-everywhere|delete|data-package"
        r"|keys/(?:(?:llm|memory-llm|tts|stt|image)/check|llm/models))"
        r"|auth/logout|gifts/(?:draws|resets)|characters/[^/]+/gifts|schedule/weeks/[^/]+"
        r"|cycles/[^/]+/records|moments/[^/]+/comment"
        r"|bar/(?:tts|visits(?:/[^/]+/(?:serves|retry))?))"
        r"|/api/admin/(?:backups|config/[^/]+/models|prices/refresh|users/[^/]+/ban"
        r"|announcements(?:/[^/]+/(?:publish|pin))?|invites|gifts/reset-card-grants)"
    ),
    "PATCH": re.compile(r"/api/offer"),
    "PUT": re.compile(
        r"/api/(?:profile|letters/[^/]+/(?:read|popped)|moments/[^/]+/like"
        r"|account/(?:reach-outs|cycles|moments)|cycles/records/[^/]+|push/(?:subscription|preferences)"
        r"|conversations/[^/]+/read/\d+"
        r"|admin/(?:config/[^/]+|prices|users/[^/]+/limits|announcements/[^/]+|sponsor(?:/image)?))"
    ),
    "DELETE": re.compile(
        r"/api/(?:conversations/[^/]+|group/[^/]+|memories(?:/[^/]+)?"
        r"|moments/[^/]+/(?:like|comment)|letters/[^/]+|account/sign-in-methods/[^/]+"
        r"|schedule/weeks/[^/]+|bar/visits/[^/]+|cycles/records/[^/]+|push/subscription"
        r"|admin/(?:config/[^/]+|prices|users/[^/]+(?:/(?:ban|limits))?"
        r"|announcements/[^/]+(?:/(?:publish|pin))?|invites/[^/]+|sponsor))"
    ),
}


def set_session_cookie(response: Response, token: str, settings: Settings) -> None:
    response.set_cookie(
        SESSION_COOKIE,
        token,
        max_age=int(SESSION_LIFETIME.total_seconds()),
        path="/",
        httponly=True,
        samesite="lax",
        secure=settings.domain is not None,
    )


def clear_session_cookie(response: Response, settings: Settings) -> None:
    response.delete_cookie(
        SESSION_COOKIE, path="/", httponly=True, samesite="lax", secure=settings.domain is not None
    )


def origin_allowed(origin: str | None, signed_in: bool, settings: Settings) -> bool:
    """Whether a request that changes something may come from `origin`. Browsers always
    say where such a request comes from, so one that carries the session cookie must;
    one without the cookie gets nowhere anyway. In development any page on this machine
    is the site."""
    if origin is None:
        return not signed_in
    if settings.domain is not None:
        return origin == settings.public_origin
    parts = urlsplit(origin)
    return parts.scheme == "http" and parts.hostname in _LOCAL_HOSTS


def session_middleware(
    settings: Settings,
) -> Callable[[Request, Callable[[Request], Awaitable[Response]]], Awaitable[Response]]:
    """Refuses requests that change something from other origins, and renews the cookie
    of a session that was renewed while answering the request."""
    tunnel_origin = os.getenv("EIDOLON_TUNNEL_ORIGIN")

    async def middleware(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        if request.method not in _SAFE_METHODS:
            origin = request.headers.get("origin")
            if settings.domain is None and tunnel_origin is not None and origin == tunnel_origin:
                paths = _TUNNEL_WRITE_PATHS.get(request.method)
                allowed = paths is not None and paths.fullmatch(request.url.path) is not None
            else:
                allowed = origin_allowed(origin, SESSION_COOKIE in request.cookies, settings)
            if not allowed:
                return JSONResponse({"detail": "다른 사이트에서 보낸 요청이어서 거부했어요."}, status_code=403)
        response = await call_next(request)
        if (token := getattr(request.state, "renewed_session", None)) is not None:
            set_session_cookie(response, token, settings)
        return response

    return middleware


async def session_user(request: Request) -> User | None:
    """The user whose session the request's cookie carries, if any; renews the session
    (and, through the session middleware, the cookie) now and then."""
    backend: "Backend" = request.app.state.backend
    token = request.cookies.get(SESSION_COOKIE)
    session = await backend.store.use_session(token, backend.clock()) if token else None
    if session is None:
        return None
    if session.renewed:
        request.state.renewed_session = token
    return session.user


async def signed_in_user(request: Request) -> User:
    """The signed-in user; 401 if the browser is not signed in, 403 if the user is banned
    (banning ends their sessions, so only a request under way when it did gets this)."""
    user = await session_user(request)
    if user is None:
        raise HTTPException(401, "먼저 로그인해 주세요.")
    if user.banned_at is not None:
        raise HTTPException(403, "차단된 사용자예요.")
    return user


SignedIn = Annotated[User, Depends(signed_in_user)]


CONSENT_REQUIRED = 428
"""The status of every request, save agreeing, signing out and deleting their data, from
a user who has not yet agreed to the privacy policy and terms of use."""


def current_user(user: SignedIn) -> str:
    """The signed-in user's id, once they have agreed to the privacy policy and terms of
    use; until then, `CONSENT_REQUIRED`."""
    if user.consented_at is None:
        raise HTTPException(CONSENT_REQUIRED, "먼저 개인정보 처리방침과 이용약관을 읽고 동의해 주세요.")
    return user.id


UserId = Annotated[str, Depends(current_user)]

DeviceTimezone = Annotated[str | None, Header(alias="X-Timezone")]
"""The time zone the browser detected; the producer profile's own time zone overrides it."""
