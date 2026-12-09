"""API 回應資料結構；集中管理欄位，避免 route 混入資料模型責任。"""

from pydantic import BaseModel

from app.imaging import QualityReport


class ImageSize(BaseModel):
    width: int
    height: int


class CleanResponse(BaseModel):
    image: str | None
    width: int
    height: int
    bytes: int
    jpeg_quality: int | None
    original: ImageSize
    report: QualityReport


class QuotaResponse(BaseModel):
    total_used: int
    total_limit: int
    session_used: int
    session_limit: int


class TryonResponse(BaseModel):
    job_id: str
    result_image: str | None
    result_url: str | None
    latency_ms: int
    cached: bool
    quota: QuotaResponse


class HealthResponse(BaseModel):
    status: str
    clothsy_mode: str
