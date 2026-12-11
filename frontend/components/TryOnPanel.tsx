"use client";
import Image from "next/image";
import { useEffect, useRef, useState } from "react";
import {
  ApiError,
  explain,
  healthSchema,
  qualitySchema,
  quotaSchema,
  request,
  tryonSchema,
  type ClothsyMode,
  type Listing,
  type Quota,
  type Tryon,
} from "../lib/api";
import { FallbackShowcase } from "./FallbackShowcase";

/**
 * 買家試穿：依後端 live/mock 模式與額度顯示狀態；試穿一律送賣家原圖（後端決定）。
 * 額度用完時自動切換顯示已記錄的範例展示，不讓頁面中斷。
 */
export function TryOnPanel({ listing }: { listing: Listing }) {
  const [mode, setMode] = useState<ClothsyMode | null>(null);
  const [quota, setQuota] = useState<Quota | null>(null);
  const [exhaustedScope, setExhaustedScope] = useState<
    "total" | "session" | null
  >(null);
  const [consent, setConsent] = useState(false);
  const [adult, setAdult] = useState(false);
  const [file, setFile] = useState<File | null>(null);
  const [preview, setPreview] = useState("");
  const [quality, setQuality] = useState<ReturnType<
    typeof qualitySchema.parse
  > | null>(null);
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const [elapsed, setElapsed] = useState(0);
  const [result, setResult] = useState<Tryon | null>(null);
  const active = useRef<AbortController | null>(null);
  const started = useRef(0);
  const expires = useRef(0);

  useEffect(() => () => active.current?.abort(), []);

  useEffect(() => {
    const controller = new AbortController();
    Promise.all([
      request("/health", healthSchema, { signal: controller.signal }),
      request("/quota", quotaSchema, { signal: controller.signal }),
    ])
      .then(([health, status]) => {
        if (controller.signal.aborted) return;
        setMode(health.clothsy_mode);
        setQuota(status);
        if (status.total_used >= status.total_limit) {
          setExhaustedScope("total");
        } else if (status.session_used >= status.session_limit) {
          setExhaustedScope("session");
        }
      })
      .catch(() => {
        // 狀態讀取失敗時不阻擋畫面，待實際請求再回饋錯誤。
      });
    return () => controller.abort();
  }, []);

  useEffect(
    () => () => {
      if (preview) URL.revokeObjectURL(preview);
    },
    [preview],
  );
  useEffect(() => {
    if (!busy) return;
    const timer = window.setInterval(
      () => setElapsed((performance.now() - started.current) / 1000),
      100,
    );
    return () => window.clearInterval(timer);
  }, [busy]);
  useEffect(() => {
    if (!file) return;
    // NOTE: 同時清除長時間開著的頁面中的原圖與結果；背景頁籤恢復時再次檢查期限。
    const clearExpired = () => {
      if (Date.now() >= expires.current) {
        reset();
        setError(
          "Your photo session expired after 24 hours. Choose a photo again to continue.",
        );
      }
    };
    const timer = window.setTimeout(
      clearExpired,
      Math.max(0, expires.current - Date.now()),
    );
    document.addEventListener("visibilitychange", clearExpired);
    return () => {
      window.clearTimeout(timer);
      document.removeEventListener("visibilitychange", clearExpired);
    };
  }, [file]);

  function reset() {
    active.current?.abort();
    active.current = null;
    setFile(null);
    setQuality(null);
    setPreview("");
    setResult(null);
    setError("");
    setBusy("");
  }

  /** 尚未同意時不讀取／傳送人物檔案，後端也會再次檢查。 */
  async function check(selected: File | undefined) {
    if (!selected || !consent || !adult) return;
    reset();
    if (
      !["image/jpeg", "image/png", "image/webp"].includes(selected.type) ||
      selected.size > 15 * 1024 * 1024
    ) {
      setError("Choose a JPEG, PNG or WebP smaller than 15 MB.");
      return;
    }
    expires.current = Date.now() + 24 * 60 * 60 * 1000;
    setFile(selected);
    setPreview(URL.createObjectURL(selected));
    const controller = new AbortController();
    active.current = controller;
    started.current = performance.now();
    setElapsed(0);
    setBusy("Checking photo quality");
    const form = new FormData();
    form.append("file", selected);
    form.append("consent", "true");
    form.append("adult_confirmed", "true");
    try {
      const report = await request("/person/check", qualitySchema, {
        method: "POST",
        body: form,
        signal: AbortSignal.any([
          controller.signal,
          AbortSignal.timeout(120000),
        ]),
      });
      if (active.current === controller) setQuality(report);
    } catch (failure: unknown) {
      if (!controller.signal.aborted) setError(explain(failure));
    } finally {
      if (active.current === controller) {
        setBusy("");
        active.current = null;
      }
    }
  }

  async function loadMannequin() {
    const controller = new AbortController();
    active.current = controller;
    try {
      const response = await fetch("/api/demo/mannequin", {
        signal: controller.signal,
      });
      if (!response.ok) throw new Error("demo");
      const blob = await response.blob();
      if (active.current === controller)
        await check(
          new File([blob], "synthetic-mannequin.jpg", { type: "image/jpeg" }),
        );
    } catch (failure: unknown) {
      if (!controller.signal.aborted) setError(explain(failure));
    }
  }

  async function run() {
    if (!file || !quality?.ok_to_submit || !consent || !adult || busy) {
      setError(
        "Agree to both terms and choose a photo that passes the quality check first.",
      );
      return;
    }
    const controller = new AbortController();
    active.current = controller;
    started.current = performance.now();
    setElapsed(0);
    setBusy("Generating your try-on");
    setError("");
    setResult(null);
    const form = new FormData();
    form.append("person", file);
    form.append("consent", "true");
    form.append("adult_confirmed", "true");
    try {
      const data = await request(`/tryon/listing/${listing.id}`, tryonSchema, {
        method: "POST",
        body: form,
        signal: AbortSignal.any([
          controller.signal,
          AbortSignal.timeout(240000),
        ]),
      });
      if (active.current === controller) {
        setResult(data);
        setQuota(data.quota);
        if (data.quota.total_used >= data.quota.total_limit) {
          setExhaustedScope("total");
        } else if (data.quota.session_used >= data.quota.session_limit) {
          setExhaustedScope("session");
        }
      }
    } catch (failure: unknown) {
      if (!controller.signal.aborted) {
        setError(explain(failure));
        if (
          failure instanceof ApiError &&
          failure.code.startsWith("QUOTA_EXCEEDED")
        ) {
          setExhaustedScope(
            failure.code === "QUOTA_EXCEEDED_SESSION" ? "session" : "total",
          );
          // 同步刷新目前額度，確保畫面顯示與伺服器一致。
          void request("/quota", quotaSchema)
            .then((status) => setQuota(status))
            .catch(() => {});
        }
      }
    } finally {
      if (active.current === controller) {
        setElapsed((performance.now() - started.current) / 1000);
        setBusy("");
        active.current = null;
      }
    }
  }

  const isLive = mode === "live";
  const totalLeft = quota
    ? Math.max(0, quota.total_limit - quota.total_used)
    : null;
  const sessionLeft = quota
    ? Math.max(0, quota.session_limit - quota.session_used)
    : null;
  const effectiveExhausted: "total" | "session" | null =
    exhaustedScope ??
    (totalLeft === 0 ? "total" : sessionLeft === 0 ? "session" : null);

  const pillLabel =
    mode === null
      ? "CHECKING SERVICE…"
      : isLive
        ? totalLeft !== null && sessionLeft !== null && quota
          ? `LIVE TRY-ON · ${totalLeft}/${quota.total_limit} LEFT · ${sessionLeft}/${quota.session_limit} THIS SESSION`
          : "LIVE TRY-ON"
        : "MOCK · NO API CREDITS";

  function resultPhoto(value: Tryon) {
    const source = value.result_image ?? value.result_url;
    return source ? (
      <Image
        src={source}
        alt={
          isLive
            ? "AI-generated virtual try-on result by Clothsy"
            : "Try-on result; mock images are synthetic placeholders"
        }
        width={800}
        height={1000}
        unoptimized
      />
    ) : (
      <p>No result image was returned. Please retry.</p>
    );
  }

  return (
    <section className="try-panel" id="try-on" aria-labelledby="try-title">
      <div className="section-heading">
        <div>
          <p className="eyebrow">YOUR FITTING ROOM</p>
          <h2 id="try-title">Picture its next life. On you.</h2>
        </div>
        <span className="pill" role="status">
          {pillLabel}
        </span>
      </div>

      {effectiveExhausted && !result && (
        <FallbackShowcase reason={effectiveExhausted} />
      )}

      {(!effectiveExhausted || result) && (
        <div className="fitting-layout">
          <div className="fitting-form">
            <fieldset disabled={!!effectiveExhausted}>
              <legend>01 / Your permission</legend>
              <div className="checkbox">
                <input
                  id="consent"
                  name="consent"
                  type="checkbox"
                  checked={consent}
                  onChange={(event) => {
                    setConsent(event.target.checked);
                    if (!event.target.checked) reset();
                  }}
                />
                <label htmlFor="consent">
                  I own or have permission to use this photo. I agree to process
                  it for this try-on.
                </label>
              </div>
              <div className="checkbox">
                <input
                  id="adult"
                  name="adult"
                  type="checkbox"
                  checked={adult}
                  onChange={(event) => {
                    setAdult(event.target.checked);
                    if (!event.target.checked) reset();
                  }}
                />
                <label htmlFor="adult">
                  I am 18 or older, and the photo shows only me.
                </label>
              </div>
              <p className="hint">
                {isLive
                  ? "Your photo is checked with MediaPipe and sent to Clothsy AI for virtual try-on. Original person photos are not saved in our database; cached results expire within 24 hours (and reset whenever this Space restarts)."
                  : "Original person photos are not saved to the database. Saved results are deleted within 24 hours while this server runs. In mock mode, photos are never sent to Clothsy."}
              </p>
            </fieldset>
            <fieldset
              disabled={!consent || !adult || !!busy || !!effectiveExhausted}
            >
              <legend>02 / Photo check</legend>
              <label htmlFor="person">
                One adult, head to toe · JPEG, PNG, WebP · up to 15 MB
              </label>
              <div className="file-picker">
                <span>Choose person photo ↗</span>
                <input
                  key={`${consent}-${adult}`}
                  id="person"
                  name="person"
                  type="file"
                  accept="image/jpeg,image/png,image/webp"
                  onChange={(event) => void check(event.target.files?.[0])}
                />
              </div>
              <p className="hint">{file?.name ?? "No photo selected"}</p>
              {mode === "mock" && (
                <button
                  type="button"
                  className="secondary"
                  onClick={() => void loadMannequin()}
                >
                  Use synthetic mannequin
                </button>
              )}
              {file && (
                <button
                  type="button"
                  className="secondary recheck"
                  onClick={() => void check(file)}
                >
                  Recheck selected photo
                </button>
              )}
              <p className="hint">
                {isLive
                  ? "Use a clear, front-facing, full-body photo of one adult in even light. MediaPipe checks framing before spending a live credit."
                  : "No personal photo needed. The mannequin is a synthetic mock fixture; other photos use MediaPipe."}
              </p>
            </fieldset>
            <div className="quality-slot">
              {quality && (
                <div className="quality" role="status">
                  <strong>
                    {quality.ok_to_submit
                      ? "Photo check passed"
                      : "Please retake your photo"}{" "}
                    · {quality.score}/100
                  </strong>
                  {quality.checks
                    .filter((item) => item.status !== "pass")
                    .map((item) => (
                      <p key={item.id}>{item.advice}</p>
                    ))}
                </div>
              )}
            </div>
            <p className="hint">
              The try-on uses the seller&apos;s original garment photo. In our
              tests it gave truer results than the white-background listing
              photo.
            </p>
            <button
              type="button"
              className="primary wide"
              disabled={!!busy || !!effectiveExhausted}
              onClick={() => void run()}
            >
              {busy
                ? "Working…"
                : effectiveExhausted
                  ? "Try-on credits reached"
                  : "Try it on me ↗"}
            </button>
            <div className="progress-slot">
              {busy && (
                <div className="progress" role="status">
                  <progress aria-label={busy} />
                  <span>
                    {busy} · {elapsed.toFixed(1)} s elapsed
                  </span>
                  <p className="hint">
                    Waiting for the server response; this is elapsed time, not a
                    completion estimate.
                  </p>
                </div>
              )}
            </div>
            <div className="feedback" role="alert">
              {error}
            </div>
          </div>
          <div className="person-preview">
            {preview ? (
              <Image
                src={preview}
                alt="Selected person photo"
                width={900}
                height={1300}
                unoptimized
              />
            ) : (
              <div className="preview-empty">
                <span>↗</span>
                <h3>
                  A little curiosity.
                  <br />A new possibility.
                </h3>
                <p>Your photo stays off the public rack.</p>
              </div>
            )}
          </div>
        </div>
      )}

      {result && (
        <div className="single-result" role="status">
          <div>
            <p className="eyebrow">FITTING COMPLETE</p>
            <h3>{isLive ? "Your try-on preview" : "Your mock preview"}</h3>
            <p>
              {(result.latency_ms / 1000).toFixed(2)} s generation ·{" "}
              {elapsed.toFixed(2)} s this request
              {result.cached ? " · cached result" : ""}
            </p>
            <p>
              {isLive
                ? "AI-generated virtual try-on by Clothsy using the seller's original garment photo. Fit and sizing are illustrative."
                : "Synthetic placeholder only. Fit, shape and likeness are not simulated."}
            </p>
          </div>
          {resultPhoto(result)}
        </div>
      )}

      {effectiveExhausted && result && (
        <FallbackShowcase reason={effectiveExhausted} />
      )}
    </section>
  );
}
