"""GitHub OAuth and JWT authentication helpers."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from urllib.parse import urlencode

import httpx
import jwt
from fastapi import HTTPException, Request

from .config import get_settings
from .db import SessionLocal, User, new_id


def get_github_oauth_url(state: str) -> str:
    """Build the GitHub authorization URL for the configured OAuth app."""
    settings = get_settings()
    query = urlencode(
        {
            "client_id": settings.github_client_id,
            "scope": "user:email",
            "redirect_uri": settings.github_callback_url,
            "state": state,
        }
    )
    return f"https://github.com/login/oauth/authorize?{query}"


def exchange_github_code(code: str) -> str:
    """Exchange an OAuth authorization code for a GitHub access token."""
    settings = get_settings()
    try:
        response = httpx.post(
            "https://github.com/login/oauth/access_token",
            data={
                "client_id": settings.github_client_id,
                "client_secret": settings.github_client_secret,
                "code": code,
            },
            headers={"Accept": "application/json"},
            timeout=15.0,
        )
        payload = response.json()
    except (httpx.HTTPError, ValueError) as exc:
        raise HTTPException(
            status_code=502, detail="Unable to exchange the GitHub authorization code"
        ) from exc

    access_token = payload.get("access_token")
    if payload.get("error") or not access_token:
        detail = (
            payload.get("error_description")
            or payload.get("error")
            or "GitHub did not return an access token"
        )
        raise HTTPException(status_code=400, detail=detail)
    if response.is_error:
        raise HTTPException(status_code=502, detail="GitHub token exchange failed")
    return str(access_token)


def get_github_user(token: str) -> dict:
    """Fetch the GitHub profile and its primary verified email address."""
    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    try:
        with httpx.Client(headers=headers, timeout=15.0) as client:
            user_response = client.get("https://api.github.com/user")
            user_response.raise_for_status()
            github_user = user_response.json()

            emails_response = client.get("https://api.github.com/user/emails")
            emails_response.raise_for_status()
            emails = emails_response.json()
    except (httpx.HTTPError, ValueError) as exc:
        raise HTTPException(status_code=502, detail="Unable to load the GitHub profile") from exc

    email = github_user.get("email")   # the public one, unless the loop finds the primary one
    for item in emails:
        if item.get("primary") and item.get("verified") and item.get("email"):
            email = item["email"]
            break
    if not email:
        raise HTTPException(
            status_code=400,
            detail="No primary verified or public email is available from GitHub",
        )

    github_id = github_user.get("id")
    if github_id is None:
        raise HTTPException(status_code=502, detail="GitHub profile is missing its user ID")

    return {
        "github_id": str(github_id),
        "email": email,
        "name": github_user.get("name") or github_user.get("login") or "GitHub user",
        "avatar_url": github_user.get("avatar_url"),
    }


def create_or_update_user(github_profile: dict) -> User:
    """Create a local user or refresh the name and avatar of an existing one."""
    with SessionLocal() as session:
        user = (
            session.query(User)
            .filter(User.github_id == github_profile["github_id"])
            .first()
        )
        if user is None:
            user = User(
                id=new_id(),
                github_id=github_profile["github_id"],
                email=github_profile["email"],
                name=github_profile["name"],
                avatar_url=github_profile.get("avatar_url"),
            )
            session.add(user)
        else:
            user.name = github_profile["name"]
            user.avatar_url = github_profile.get("avatar_url")

        session.commit()
        return user


def create_jwt(user_id: str) -> str:
    """Create an HS256 JWT for the given local user ID."""
    settings = get_settings()
    expires_at = datetime.now(timezone.utc) + timedelta(days=settings.jwt_expire_days)
    return jwt.encode(
        {"sub": user_id, "exp": expires_at},
        settings.jwt_secret_key,
        algorithm="HS256",
    )


def verify_jwt(token: str) -> str:
    """Validate a JWT and return its subject user ID."""
    settings = get_settings()
    try:
        payload = jwt.decode(
            token,
            settings.jwt_secret_key,
            algorithms=["HS256"],
        )
        user_id = payload.get("sub")
        if not isinstance(user_id, str) or not user_id:
            raise ValueError("JWT subject is missing")
        return user_id
    except Exception as exc:
        raise HTTPException(status_code=401, detail="Invalid or expired token") from exc


def get_current_user(request: Request) -> User:
    """Resolve the bearer token in a request to its local user record."""
    authorization = request.headers.get("Authorization", "")
    if not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Not authenticated")

    user_id = verify_jwt(authorization.removeprefix("Bearer ").strip())
    with SessionLocal() as session:
        user = session.get(User, user_id)
        if user is None:
            raise HTTPException(status_code=401, detail="User not found")
        return user
