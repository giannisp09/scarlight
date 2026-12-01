"""Local session debrief API and standalone dashboard."""

from __future__ import annotations

import hashlib
import hmac
import json
import secrets
from pathlib import Path
from typing import Annotated, Literal

from fastapi import APIRouter, FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field
from starlette.middleware.trustedhost import TrustedHostMiddleware

from . import evaluation, provider, report
from .paths import report_db, review_home, state_db


class ReviewSelection(BaseModel):
    model_config = ConfigDict(extra="forbid")
    provider: str = Field(min_length=1, max_length=256)
    source_ids: list[Annotated[str, Field(min_length=1, max_length=64)]] = Field(
        min_length=1, max_length=128
    )


class ReviewedSelection(ReviewSelection):
    fingerprint: str = Field(pattern=r"^[a-f0-9]{64}$", max_length=64)


def create_router(home: Path | None = None) -> APIRouter:
    router = APIRouter(prefix="/api/debrief")
    directory = home if home is not None else review_home()
    sessions_path = state_db(directory)
    reports_path = report_db(directory)

    def sources_for(session_id):
        try:
            return report.session_sources(sessions_path, session_id)
        except (FileNotFoundError, report.SessionUnavailable):
            raise HTTPException(404, "Completed session unavailable.")

    def get_report(session_id):
        saved = report.read_saved_report(sessions_path, reports_path, session_id)
        if saved is None:
            raise HTTPException(404, "This session has no saved debrief.")
        return saved

    def export(record, kind):
        if kind == "markdown":
            text, media, name = (
                report.render_markdown(record),
                "text/markdown",
                "debrief.md",
            )
        else:
            text, media, name = (
                report.render_json(record),
                "application/json",
                "debrief.json",
            )
        return Response(
            text,
            media_type=media,
            headers={"Content-Disposition": f'attachment; filename="{name}"'},
        )

    def selection(session_id, requested):
        sources = sources_for(session_id)
        try:
            profile = provider.get_profile(directory, requested.provider)
            selected = report.select_sources(sources, requested.source_ids)
        except KeyError:
            raise HTTPException(
                409, "Evidence changed. Reload the session and preview it again."
            )
        except (ValueError, FileNotFoundError) as error:
            raise HTTPException(
                400, "The selected provider profile is unavailable."
            ) from error
        preview = {"profile": profile.public(), "sources": selected}
        fingerprint = hashlib.sha256(
            json.dumps(
                [session_id, preview], ensure_ascii=False, sort_keys=True
            ).encode()
        ).hexdigest()
        return profile, selected, {**preview, "fingerprint": fingerprint}

    @router.get("/sessions")
    def list_completed():
        try:
            return report.list_sessions(sessions_path)
        except FileNotFoundError:
            return []

    @router.get("/demo")
    def demo():
        return json.loads(report.render_json(evaluation.demo_report()))

    @router.get("/demo/export/{kind}")
    def export_demo(kind: Literal["markdown", "json"]):
        return export(evaluation.demo_report(), kind)

    @router.get("/scores")
    def scores():
        return evaluation.score_recordings()

    @router.get("/sessions/{session_id}")
    def session(session_id: str):
        try:
            sources = sources_for(session_id)
        except HTTPException:
            # Previously reviewed sessions can be reopened or removed. Keep the
            # historical report available, while generation still requires completion.
            saved = get_report(session_id)
            sources = {}
        else:
            saved = report.load_report(reports_path, session_id, sources)
        profile_error = ""
        try:
            available_profiles = [
                profile.public() for profile in provider.profiles(directory)
            ]
        except (ValueError, OSError):
            available_profiles = []
            profile_error = "Review profiles could not be loaded. Check the local provider configuration."
        return {
            "sources": sources,
            "report": json.loads(report.render_json(saved))
            if saved is not None
            else None,
            "profiles": available_profiles,
            "profile_error": profile_error,
        }

    @router.get("/sessions/{session_id}/export/{kind}")
    def export_session(session_id: str, kind: Literal["markdown", "json"]):
        return export(get_report(session_id), kind)

    @router.post("/sessions/{session_id}/preview")
    def preview(session_id: str, requested: ReviewSelection):
        return selection(session_id, requested)[2]

    @router.post("/sessions/{session_id}/generate")
    def generate(session_id: str, requested: ReviewedSelection):
        profile, selected, checked = selection(session_id, requested)
        if not hmac.compare_digest(checked["fingerprint"], requested.fingerprint):
            raise HTTPException(
                409, "Evidence or provider changed. Preview the selection again."
            )
        try:
            draft = provider.generate(profile, selected, skill_version="v2")
            record = report.build_report(
                session_id,
                selected,
                draft,
                provider=profile.name,
                model=profile.model,
                skill_version="v2",
            )
        except (ValueError, RuntimeError, OSError) as error:
            # Provider errors can contain private request or response content.
            raise HTTPException(
                502,
                "Provider could not produce a valid review. Check its configuration and try again.",
            ) from error
        report.save_report(reports_path, record)
        return json.loads(report.render_json(get_report(session_id)))

    return router


def create_app(home: Path | None = None, assets: Path | None = None) -> FastAPI:
    app = FastAPI(
        title="Scarlight debrief", docs_url=None, redoc_url=None, openapi_url=None
    )
    token = secrets.token_urlsafe(32)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])
    app.include_router(create_router(home))

    @app.middleware("http")
    async def protect_api(request: Request, call_next):
        if request.url.path.startswith("/api/"):
            supplied = request.headers.get("X-Scarlight-Session-Token", "")
            if not hmac.compare_digest(token.encode(), supplied.encode()):
                return JSONResponse({"detail": "Unauthorized"}, status_code=401)
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        return response

    assets = assets if assets is not None else Path(__file__).with_name("web_dist")
    if (assets / "assets").is_dir():
        app.mount("/assets", StaticFiles(directory=assets / "assets"), name="assets")

    @app.get("/", response_class=HTMLResponse)
    def index():
        try:
            template = (assets / "index.html").read_text(encoding="utf-8")
        except FileNotFoundError:
            raise HTTPException(
                503,
                "Dashboard assets are missing. Reinstall the release wheel or run npm run build:review.",
            )
        return template.replace("__SCARLIGHT_REVIEW_TOKEN__", token)

    return app


def serve(port: int = 9119) -> None:
    import uvicorn

    uvicorn.run(create_app(), host="127.0.0.1", port=port)
