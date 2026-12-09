"use client";
import Image from "next/image";
import { useEffect, useRef, useState } from "react";
import {
  ApiError,
  compareSchema,
  explain,
  qualitySchema,
  request,
  tryonSchema,
  type Comparison,
  type Listing,
  type Tryon,
} from "../lib/api";

/** 同一套同意、品質檢查與等待流程供單次試穿和比較使用。 */
export function TryOnPanel({
  listing,
  compare = false,
}: {
  listing: Listing;
  compare?: boolean;
}) {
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
  const [comparison, setComparison] = useState<Comparison | null>(null);
  const [variant, setVariant] = useState("cleaned");
  const active = useRef<AbortController | null>(null);
  const started = useRef(0);
  const expires = useRef(0);
  useEffect(() => () => active.current?.abort(), []);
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
    setComparison(null);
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
    setBusy(compare ? "Comparing both photos" : "Generating your try-on");
    setError("");
    setResult(null);
    setComparison(null);
    const form = new FormData();
    form.append("person", file);
    form.append("consent", "true");
    form.append("adult_confirmed", "true");
    form.append("variant", variant);
    try {
      const init = {
        method: "POST",
        body: form,
        signal: AbortSignal.any([
          controller.signal,
          AbortSignal.timeout(240000),
        ]),
      };
      if (compare) {
        const data = await request(
          `/compare/${listing.id}`,
          compareSchema,
          init,
        );
        if (active.current === controller) setComparison(data);
      } else {
        const data = await request(
          `/tryon/listing/${listing.id}`,
          tryonSchema,
          init,
        );
        if (active.current === controller) setResult(data);
      }
    } catch (failure: unknown) {
      if (!controller.signal.aborted) setError(explain(failure));
    } finally {
      if (active.current === controller) {
        setElapsed((performance.now() - started.current) / 1000);
        setBusy("");
        active.current = null;
      }
    }
  }

  function resultPhoto(value: Tryon) {
    const source = value.result_image ?? value.result_url;
    return source ? (
      <Image
        src={source}
        alt="Try-on result; mock images are synthetic placeholders"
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
          <h2 id="try-title">
            {compare
              ? "Does a better photo help?"
              : "Picture its next life. On you."}
          </h2>
        </div>
        <span className="pill">MOCK · NO API CREDITS</span>
      </div>
      <div className="fitting-layout">
        <div className="fitting-form">
          <fieldset>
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
              Original person photos are not saved to the database. Saved
              results are deleted within 24 hours while this local server runs.
              This demo never sends photos to Clothsy.
            </p>
          </fieldset>
          <fieldset disabled={!consent || !adult || !!busy}>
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
            <button
              type="button"
              className="secondary"
              onClick={() => void loadMannequin()}
            >
              Use synthetic mannequin
            </button>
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
              No personal photo needed. The mannequin is a synthetic mock
              fixture; other photos use MediaPipe.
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
          {!compare && (
            <fieldset disabled={!!busy}>
              <legend>03 / Garment input</legend>
              <div className="radios">
                {["cleaned", "original"].map((value) => (
                  <label key={value}>
                    <input
                      name="variant"
                      type="radio"
                      value={value}
                      checked={variant === value}
                      onChange={() => {
                        setVariant(value);
                        setResult(null);
                      }}
                    />
                    {value === "cleaned" ? "Cleaned photo" : "Original photo"}
                  </label>
                ))}
              </div>
            </fieldset>
          )}
          <button
            type="button"
            className="primary wide"
            disabled={!!busy}
            onClick={() => void run()}
          >
            {busy
              ? "Working…"
              : compare
                ? "Run the comparison ↗"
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
      {result && (
        <div className="single-result" role="status">
          <div>
            <p className="eyebrow">FITTING COMPLETE</p>
            <h3>Your mock preview</h3>
            <p>
              {(result.latency_ms / 1000).toFixed(2)} s generation ·{" "}
              {elapsed.toFixed(2)} s this request
              {result.cached ? " · cached result" : ""}
            </p>
            <p>
              Synthetic placeholder only. Fit, shape and likeness are not
              simulated.
            </p>
          </div>
          {resultPhoto(result)}
        </div>
      )}
      {comparison && (
        <div className="comparison-results" role="status">
          {(["original", "cleaned"] as const).map((key) => {
            const side = comparison[key];
            return (
              <article key={key}>
                <p className="eyebrow">
                  {key === "original"
                    ? "01 / ORIGINAL INPUT"
                    : "02 / CLEANED INPUT"}
                </p>
                <h3>
                  {side.status === "succeeded" ? "Succeeded" : "Not generated"}{" "}
                  · {(side.latency_ms / 1000).toFixed(2)} s
                </h3>
                {side.result?.cached && (
                  <p className="hint">Cached · original generation latency</p>
                )}
                {side.result ? (
                  resultPhoto(side.result)
                ) : (
                  <div className="failed-result">
                    <span>↗</span>
                    <p>
                      {side.error
                        ? explain(
                            new ApiErrorForSide(
                              side.error.code,
                              side.error.message,
                            ),
                          )
                        : "Try again with a clearer photo."}
                    </p>
                  </div>
                )}
              </article>
            );
          })}
          <p className="comparison-note">
            {comparison.mode.toUpperCase()} experiment · Generation latency;
            cached results retain their original timing. Original inputs have a
            deterministic 75% rejection rule; cleaned inputs have no extra
            rejection rule. This is simulated behavior, not measured AI
            accuracy.
          </p>
        </div>
      )}
    </section>
  );
}

class ApiErrorForSide extends ApiError {
  constructor(code: string, message: string) {
    super(code.includes("REJECTED") ? 422 : 502, code, message);
  }
}
