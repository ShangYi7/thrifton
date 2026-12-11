"""一次完整 live 試穿；預設只送自行繪製的 CC0 合成人偶與合成衣服。

可選 `--person` 指定 repo 外、已取得同意的人物照；此時結果只能存到 repo 外的 `--results-dir`，
報告不記錄照片路徑、檔名或結果 URL，只記錄 URL 的形狀。
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import time
from collections.abc import Awaitable, Callable
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

import httpx

from app.clothsy import LiveClothsyClient, TryonJob, TryonRequest, run_tryon
from app.config import PROJECT_ROOT, Settings
from app.demo import garment_image, mannequin_image
from app.imaging import ThresholdRemover, clean_garment, prepare_photo_for_upload
from app.live_quota import LiveQuotaLedger
from app.storage import compute_tryon_key, idempotency_key_for

logger = logging.getLogger(__name__)

GarmentVariant = Literal["original", "cleaned"]


@dataclass(frozen=True)
class SmokeOptions:
    """單次煙霧測試的素材選擇。

    Attributes:
        person_path: repo 外的人物照；None 代表使用合成人偶。
        garment_variant: 送整理前（original）或整理後（cleaned）的衣服。
        results_dir: 結果圖目錄；None 代表根目錄 `data/`。指定人物照時必填且必須在 repo 外。
    """

    person_path: Path | None = None
    garment_variant: GarmentVariant = "cleaned"
    results_dir: Path | None = None


def _is_inside(path: Path, root: Path) -> bool:
    try:
        path.resolve().relative_to(root.resolve())
    except ValueError:
        return False
    return True


def describe_result_url(url: str) -> str:
    """只保留結果 URL 的形狀；URL 本身是 24 小時內免 key 可讀的憑證，不能寫進報告。"""
    parsed = urlsplit(url)
    segments = [s for s in parsed.path.split("/") if s]
    shape = "/".join([*segments[:-1], f"<token {len(segments[-1])} 字元>"]) if segments else ""
    query = "?<query>" if parsed.query else ""
    return f"{parsed.scheme}://{parsed.hostname}/{shape}{query}"


class TimedLiveClient(LiveClothsyClient):
    """沿用產品 client，只在公開操作外圍量測耗時，包含重試等待。"""

    def __init__(
        self,
        settings: Settings,
        ledger: LiveQuotaLedger,
        *,
        request_hook: Callable[[httpx.Request], Awaitable[None]] | None = None,
    ) -> None:
        assert settings.clothsy_api_key is not None
        super().__init__(
            settings.clothsy_api_key.get_secret_value(),
            settings.clothsy_base_url,
            timeout=settings.clothsy_timeout_seconds,
            max_retries=settings.clothsy_max_retries,
            ledger=ledger,
        )
        self.timings: dict[str, float] = {"upload_ms": 0, "create_ms": 0, "poll_http_ms": 0}
        # NOTE: 只記方法、路徑樣板、狀態碼和欄位名稱，不記內容，用來比對真實格式與 mock 的差異。
        self.http_log: list[dict[str, object]] = []
        self._client.event_hooks["response"] = [self._record_response]
        if request_hook is not None:
            self._client.event_hooks["request"] = [request_hook]

    async def _record_response(self, response: httpx.Response) -> None:
        await response.aread()
        path = response.request.url.path
        template = "GET /tryons/{id}" if "/tryons/" in path else f"{response.request.method} /{path.rsplit('/', 1)[-1]}"
        entry: dict[str, object] = {"呼叫": template, "HTTP": response.status_code}
        try:
            body = response.json()
        except ValueError:
            body = None
        if isinstance(body, dict):
            entry["欄位"] = sorted(body)
            if isinstance(body.get("status"), str):
                entry["status"] = body["status"]
        self.http_log.append(entry)

    async def upload_image(self, data: bytes, content_type: str) -> str:
        started = time.monotonic()
        try:
            return await super().upload_image(data, content_type)
        finally:
            self.timings["upload_ms"] += (time.monotonic() - started) * 1000

    async def create_tryon(self, request: TryonRequest, idempotency_key: str) -> TryonJob:
        started = time.monotonic()
        try:
            return await super().create_tryon(request, idempotency_key)
        finally:
            self.timings["create_ms"] += (time.monotonic() - started) * 1000

    async def get_tryon(self, job_id: str) -> TryonJob:
        started = time.monotonic()
        try:
            return await super().get_tryon(job_id)
        finally:
            self.timings["poll_http_ms"] += (time.monotonic() - started) * 1000


async def save_result(url: str, destination: Path) -> None:
    """只接受官方主機，無憑證下載且不跟隨重導；保留原始 AI 標記。"""
    parsed = urlsplit(url)
    if (
        parsed.scheme != "https"
        or parsed.hostname != "api.clothsyai.fabricvton.com"
        or parsed.port not in (None, 443)
        or parsed.username
        or parsed.password
    ):
        raise ValueError("Result host requires operator review")
    async with (
        httpx.AsyncClient(timeout=75, follow_redirects=False) as client,
        client.stream("GET", url) as response,
    ):
        if response.status_code != 200 or response.headers.get("content-type", "").split(";")[0] not in (
            "image/jpeg",
            "image/png",
        ):
            raise ValueError("Invalid result response")
        content = bytearray()
        async for chunk in response.aiter_bytes():
            content.extend(chunk)
            if len(content) > 15 * 1024 * 1024:
                raise ValueError("Result image too large")
    destination.write_bytes(content)


async def smoke(settings: Settings, options: SmokeOptions | None = None) -> int:
    options = options or SmokeOptions()
    # NOTE: 先檢查 key 與上限，不能因為測試操作先送出任何上傳。
    key = settings.clothsy_api_key.get_secret_value().strip() if settings.clothsy_api_key else ""
    if not key or not key.startswith("clothsy_"):
        logger.error("請先在專案根目錄 .env 放入有效的 CLOTHSY_API_KEY；未送出請求。")
        return 1
    ledger = LiveQuotaLedger(settings.live_credit_db_path, settings.live_credit_hard_cap)
    before = ledger.status()
    if before.remaining < 1:
        logger.error("本機 live 硬上限沒有剩餘額度；請先查帳，未送出請求。")
        return 1
    if options.person_path is not None:
        # NOTE: 私人照片的結果不得落在 repo 內，避免誤 commit；不符合就在送出前拒絕。
        if options.results_dir is None or _is_inside(options.results_dir, PROJECT_ROOT):
            logger.error("使用自訂人物照時，--results-dir 必須指定在專案外；未送出請求。")
            return 1
        if _is_inside(options.person_path, PROJECT_ROOT):
            logger.error("自訂人物照必須放在專案外；未送出請求。")
            return 1
        person = prepare_photo_for_upload(options.person_path.read_bytes())
        material = "主人同意使用的人物照（repo 外，未保存副本）與合成衣服"
    else:
        person = mannequin_image()
        material = "自行繪製 CC0 合成人偶與合成衣服；非真人"
    results_dir = options.results_dir or PROJECT_ROOT / "data"
    raw_garment = garment_image()
    if options.garment_variant == "original":
        # 與產品流程相同：原圖只做轉正／縮放／JPEG，不去背。
        garment_jpeg = prepare_photo_for_upload(raw_garment)
    else:
        garment = clean_garment(raw_garment, ThresholdRemover())
        if garment.jpeg is None or not garment.report.ok_to_submit:
            logger.error("合成衣服未通過整理檢查；未送出請求。")
            return 1
        garment_jpeg = garment.jpeg
    title = "Forest green striped shirt"
    cache_key = compute_tryon_key(person, garment_jpeg, title, options.garment_variant)
    was_used = ledger.is_used(idempotency_key_for(cache_key))
    client = TimedLiveClient(settings, ledger)
    started = time.monotonic()
    finished = None
    status, failure, download = "未完成", None, None
    result_url_shape: str | None = None
    try:
        person_id = await client.upload_image(person, "image/jpeg")
        garment_id = await client.upload_image(garment_jpeg, "image/jpeg")
        result = await run_tryon(
            client,
            TryonRequest(person_id, garment_id, title, options.garment_variant),
            idempotency_key_for(cache_key),
            poll_interval=settings.clothsy_poll_interval_seconds,
            max_wait=settings.clothsy_max_wait_seconds,
        )
        finished = time.monotonic()
        status = "成功"
        if not result.result_url:
            failure = "上游成功回應缺少結果 URL"
        if result.result_url:
            result_url_shape = describe_result_url(result.result_url)
            results_dir.mkdir(parents=True, exist_ok=True)
            destination = (
                results_dir / f"smoke-{options.garment_variant}-{datetime.now(UTC).strftime('%Y%m%dT%H%M%S%f')}.image"
            )
            try:
                await save_result(result.result_url, destination)
                # NOTE: repo 外的位置一律不寫路徑，只寫「私人資料夾」。
                download = (
                    destination.relative_to(PROJECT_ROOT).as_posix()
                    if _is_inside(destination, PROJECT_ROOT)
                    else "repo 外私人資料夾"
                )
            except Exception as exc:
                download = None
                failure = f"下載未完成：{type(exc).__name__}"
    except Exception as exc:
        # NOTE: 422 只記錄一次，不重跑整個流程，也不把上游原文或憑證寫進報告。
        failure = type(exc).__name__
        # NOTE: 只保存固定的公開錯誤碼，不保存上游原文，防止憑證或私人內容被回顯。
        code = getattr(exc, "code", None)
        if code in {"PERSON_PHOTO_REJECTED", "GARMENT_REJECTED", "IMAGE_REJECTED", "INVALID_REQUEST"}:
            failure += f"：{code}"
    finally:
        total = ((finished or time.monotonic()) - started) * 1000
        await client.aclose()
    timing = {name: round(value, 1) for name, value in client.timings.items()}
    timing["total_ms"] = round(total, 1)
    timing["poll_with_wait_ms"] = round(max(0, total - timing["upload_ms"] - timing["create_ms"]), 1)
    after = ledger.status()
    report = {
        "時間": datetime.now(UTC).isoformat(),
        "狀態": status,
        "原因": failure,
        "素材": material,
        "衣服版本": options.garment_variant,
        "HTTP 紀錄": client.http_log,
        "結果 URL 形狀": result_url_shape,
        "延遲": timing,
        "本次新增已用額度": int(ledger.is_used(idempotency_key_for(cache_key)) and not was_used),
        "本機帳本": asdict(after),
        "硬上限剩餘": after.remaining,
        "本機結果": download,
        "注意": "本機餘額不等於 Clothsy 帳戶餘額；pending 仍占上限；重跑相同素材沿用冪等鍵。",
    }
    report_path = PROJECT_ROOT / "docs" / f"smoke-live-{datetime.now(UTC).strftime('%Y%m%dT%H%M%S%f')}.json"
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    logger.info("試穿%s；報告：%s", status, report_path.relative_to(PROJECT_ROOT))
    return 0 if status == "成功" and failure is None else 1


def parse_options(argv: list[str] | None = None) -> SmokeOptions:
    parser = argparse.ArgumentParser(description="一次 live 試穿煙霧測試（會花真實額度）")
    parser.add_argument("--person", type=Path, help="repo 外、已取得同意的人物照")
    parser.add_argument("--garment", choices=["original", "cleaned"], default="cleaned", help="送整理前或整理後的衣服")
    parser.add_argument("--results-dir", type=Path, help="結果圖目錄；使用 --person 時必須在 repo 外")
    args = parser.parse_args(argv)
    return SmokeOptions(person_path=args.person, garment_variant=args.garment, results_dir=args.results_dir)


def main() -> None:
    options = parse_options()
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    # NOTE: httpx INFO 會列出結果 URL，因此煙霧測試禁止記錄 HTTP 層資訊。
    logging.getLogger("httpx").setLevel(logging.WARNING)
    try:
        code = asyncio.run(smoke(Settings(), options))
    except Exception as exc:
        logger.error("煙霧測試未完成：%s", type(exc).__name__)
        code = 1
    raise SystemExit(code)


if __name__ == "__main__":
    main()
