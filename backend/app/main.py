"""FastAPI 進入點：route 只負責解析、驗證與回應，業務邏輯在 imaging / tryon_service。"""

from __future__ import annotations

import base64
import logging
import secrets
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import Annotated

from fastapi import FastAPI, File, Form, HTTPException, Request, Response, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.clothsy import ClothsyClient, ClothsyError, build_client
from app.config import Settings, get_settings
from app.imaging import (
    BackgroundRemover,
    ImageDecodeError,
    MediaPipePersonDetector,
    PersonDetector,
    PersonDetectorUnavailable,
    QualityReport,
    build_remover,
    check_person_photo,
    clean_garment,
    prepare_photo_for_upload,
)
from app.schema import CleanResponse, HealthResponse, ImageSize, QuotaResponse, TryonResponse
from app.storage import Database, QuotaExceededError, QuotaLedger, TryonCache
from app.tryon_service import TryonService

logger = logging.getLogger("thrifton")

SESSION_COOKIE = "thrifton_sid"


@dataclass
class Services:
    settings: Settings
    remover: BackgroundRemover
    person_detector: PersonDetector
    client: ClothsyClient
    quota: QuotaLedger
    tryon: TryonService


# ---------- 工具 ----------


def _error(status: int, code: str, message: str, **extra: object) -> JSONResponse:
    return JSONResponse(status_code=status, content={"error": {"code": code, "message": message, **extra}})


def _data_url(data: bytes, content_type: str = "image/jpeg") -> str:
    return f"data:{content_type};base64,{base64.b64encode(data).decode('ascii')}"


async def _read_upload(upload: UploadFile, max_bytes: int) -> bytes:
    """讀取上傳檔，超過上限就拒絕（多讀 1 byte 判斷是否超過，不整個讀進記憶體）。"""
    data = await upload.read(max_bytes + 1)
    if len(data) > max_bytes:
        raise HTTPException(status_code=413, detail=f"File is too large. The limit is {max_bytes // (1024 * 1024)} MB.")
    return data


def _services(request: Request) -> Services:
    services: Services = request.app.state.services
    return services


def _session_id(request: Request) -> str:
    sid: str = request.state.session_id
    return sid


def _quota_response(services: Services, session_id: str) -> QuotaResponse:
    s = services.tryon.quota_status(session_id)
    return QuotaResponse(
        total_used=s.total_used, total_limit=s.total_limit, session_used=s.session_used, session_limit=s.session_limit
    )


# ---------- App factory ----------


def create_app(
    settings: Settings | None = None,
    *,
    remover: BackgroundRemover | None = None,
    person_detector: PersonDetector | None = None,
    client: ClothsyClient | None = None,
) -> FastAPI:
    """建立 FastAPI app。測試可注入假的去背引擎、人物偵測器與 Clothsy client。"""
    settings = settings or get_settings()
    db = Database(settings.db_path)
    clothsy = client or build_client(settings)
    quota = QuotaLedger(db, settings.quota_total, settings.quota_per_session)
    services = Services(
        settings=settings,
        remover=remover or build_remover(settings.garment_remover),
        person_detector=person_detector or MediaPipePersonDetector(settings.pose_model_path),
        client=clothsy,
        quota=quota,
        tryon=TryonService(
            clothsy,
            TryonCache(db, settings.cache_ttl_hours * 3600),
            quota,
            poll_interval=settings.clothsy_poll_interval_seconds,
            max_wait=settings.clothsy_max_wait_seconds,
        ),
    )

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        yield
        await clothsy.aclose()

    app = FastAPI(title="ThriftOn API", version="0.1.0", lifespan=lifespan)
    app.state.services = services
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST"],
        allow_headers=["Content-Type"],
    )

    @app.middleware("http")
    async def session_cookie(request: Request, call_next: Callable[[Request], Awaitable[Response]]) -> Response:
        # NOTE: CORS 只限制讀取回應；另外阻擋異站發起寫入，避免瀏覽器代送消耗額度的請求。
        origin = request.headers.get("origin")
        if request.method == "POST" and origin is not None and origin not in settings.cors_origins:
            return _error(403, "ORIGIN_NOT_ALLOWED", "This request origin is not allowed.")
        # 伺服器發的隨機 session id，只拿來算「每個 session 的額度」，不綁任何個資
        sid = request.cookies.get(SESSION_COOKIE)
        is_new = not sid or len(sid) > 64
        if is_new:
            sid = secrets.token_urlsafe(24)
        request.state.session_id = sid
        response = await call_next(request)
        if is_new:
            response.set_cookie(
                SESSION_COOKIE,
                sid or "",
                max_age=60 * 60 * 24 * 7,
                httponly=True,
                samesite="lax",
                secure=settings.session_cookie_secure,
            )
        return response

    @app.exception_handler(ImageDecodeError)
    async def _decode_error(_: Request, exc: ImageDecodeError) -> JSONResponse:
        return _error(400, "INVALID_IMAGE", str(exc))

    @app.exception_handler(ClothsyError)
    async def _clothsy_error(_: Request, exc: ClothsyError) -> JSONResponse:
        logger.warning("clothsy error code=%s", exc.code)
        return _error(exc.http_status, exc.code, exc.user_message)

    @app.exception_handler(QuotaExceededError)
    async def _quota_error(_: Request, exc: QuotaExceededError) -> JSONResponse:
        return _error(429, f"QUOTA_EXCEEDED_{exc.scope.upper()}", exc.user_message)

    @app.exception_handler(PersonDetectorUnavailable)
    async def _detector_error(_: Request, exc: PersonDetectorUnavailable) -> JSONResponse:
        logger.error("person detector unavailable: %s", exc)
        return _error(
            503, "PERSON_CHECK_UNAVAILABLE", "Photo check is temporarily unavailable. Please try again later."
        )

    @app.exception_handler(HTTPException)
    async def _http_error(_: Request, exc: HTTPException) -> JSONResponse:
        return _error(exc.status_code, f"HTTP_{exc.status_code}", str(exc.detail))

    @app.get("/health", response_model=HealthResponse)
    async def health() -> HealthResponse:
        return HealthResponse(status="ok", clothsy_mode=settings.clothsy_mode)

    @app.post("/garment/clean", response_model=CleanResponse)
    async def garment_clean(request: Request, file: Annotated[UploadFile, File()]) -> CleanResponse:
        svc = _services(request)
        data = await _read_upload(file, svc.settings.max_upload_bytes)
        # 去背與影像運算是 CPU 密集，丟到 threadpool 不卡住 event loop
        result = await run_in_threadpool(clean_garment, data, svc.remover)
        return CleanResponse(
            image=_data_url(result.jpeg) if result.jpeg else None,
            width=result.width,
            height=result.height,
            bytes=len(result.jpeg) if result.jpeg else 0,
            jpeg_quality=result.jpeg_quality,
            original=ImageSize(width=result.original_width, height=result.original_height),
            report=result.report,
        )

    @app.post("/person/check", response_model=QualityReport)
    async def person_check(request: Request, file: Annotated[UploadFile, File()]) -> QualityReport:
        svc = _services(request)
        data = await _read_upload(file, svc.settings.max_upload_bytes)
        return await run_in_threadpool(check_person_photo, data, svc.person_detector)

    @app.get("/quota", response_model=QuotaResponse)
    async def quota_status(request: Request) -> QuotaResponse:
        return _quota_response(_services(request), _session_id(request))

    @app.post("/tryon", response_model=TryonResponse)
    async def tryon(
        request: Request,
        person: Annotated[UploadFile, File()],
        garment: Annotated[UploadFile, File()],
        consent: Annotated[bool, Form()] = False,
        adult_confirmed: Annotated[bool, Form()] = False,
        title: Annotated[str | None, Form()] = None,
    ) -> TryonResponse | JSONResponse:
        if not consent or not adult_confirmed:
            return _error(
                400, "CONSENT_REQUIRED", "Please confirm you are 18 or older and agree to the photo processing terms."
            )
        svc = _services(request)
        person_raw = await _read_upload(person, svc.settings.max_upload_bytes)
        garment_raw = await _read_upload(garment, svc.settings.max_upload_bytes)

        # 送出前先檢查人物照，不合格就不花額度
        report = await run_in_threadpool(check_person_photo, person_raw, svc.person_detector)
        if not report.ok_to_submit:
            return _error(422, "PERSON_PHOTO_CHECK_FAILED", "Please retake your photo.", report=report.model_dump())

        person_jpeg = await run_in_threadpool(prepare_photo_for_upload, person_raw)
        cleaned = await run_in_threadpool(clean_garment, garment_raw, svc.remover)
        if not cleaned.report.ok_to_submit or cleaned.jpeg is None:
            return _error(
                422,
                "GARMENT_PHOTO_CHECK_FAILED",
                "Please retake the garment photo.",
                report=cleaned.report.model_dump(),
            )
        garment_jpeg = cleaned.jpeg
        session_id = _session_id(request)
        outcome = await svc.tryon.try_on(
            session_id=session_id,
            person_image=person_jpeg,
            person_content_type="image/jpeg",
            garment_image=garment_jpeg,
            garment_content_type="image/jpeg",
            title=title,
        )
        return TryonResponse(
            job_id=outcome.job_id,
            result_image=_data_url(outcome.result_image, outcome.content_type or "image/jpeg")
            if outcome.result_image
            else None,
            result_url=outcome.result_url,
            latency_ms=outcome.latency_ms,
            cached=outcome.cached,
            quota=_quota_response(svc, session_id),
        )

    return app


def app_factory() -> FastAPI:  # pragma: no cover - 由 uvicorn --factory 呼叫
    logging.basicConfig(level=logging.INFO)
    return create_app()
