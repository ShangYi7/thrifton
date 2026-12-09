"use client";

import Image from "next/image";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { cleanGarment, type CleanResult } from "../../lib/garment";
import { errorMessage, messages as t } from "../../lib/messages";
import { explain, listingSchema, request, type Listing } from "../../lib/api";

/** 賣家先確認前後對照與品質，再下載商品照；此頁不建立試穿工作。 */
export default function SellerPage() {
  const [file, setFile] = useState<File | null>(null);
  const [preview, setPreview] = useState<string | null>(null);
  const [result, setResult] = useState<CleanResult | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [title, setTitle] = useState("");
  const [size, setSize] = useState("");
  const [price, setPrice] = useState("");
  const [published, setPublished] = useState<Listing | null>(null);
  const [publishing, setPublishing] = useState(false);
  const active = useRef<AbortController | null>(null);

  useEffect(
    () => () => {
      if (preview) URL.revokeObjectURL(preview);
    },
    [preview],
  );
  useEffect(() => () => active.current?.abort(), []);

  /** 換圖時取消舊工作，避免稍晚回來的結果覆蓋目前選擇。 */
  function chooseFile(selected: File | undefined) {
    active.current?.abort();
    active.current = null;
    setBusy(false);
    setResult(null);
    setPublished(null);
    setError(null);
    setPreview(null);
    setFile(null);
    if (!selected) return;
    if (!["image/jpeg", "image/png", "image/webp"].includes(selected.type)) {
      setError(t.unsupported);
      return;
    }
    if (selected.size > 15 * 1024 * 1024) {
      setError(t.uploadTooLarge);
      return;
    }
    setFile(selected);
    setPreview(URL.createObjectURL(selected));
  }

  /** 失敗時保留原圖，讓賣家可以直接重試。 */
  async function submit() {
    if (!file || busy) return;
    const controller = new AbortController();
    active.current = controller;
    let timedOut = false;
    const timeout = window.setTimeout(() => {
      timedOut = true;
      controller.abort();
    }, 120_000);
    setBusy(true);
    setError(null);
    try {
      const cleaned = await cleanGarment(file, controller.signal);
      if (active.current === controller) setResult(cleaned);
    } catch (failure: unknown) {
      if (active.current === controller)
        setError(timedOut ? t.timeout : errorMessage(failure));
    } finally {
      window.clearTimeout(timeout);
      if (active.current === controller) {
        setBusy(false);
        active.current = null;
      }
    }
  }

  /** 刊登失敗保留照片與輸入，成功後提供可瀏覽的 SQLite 商品頁。 */
  async function publish() {
    if (!file || !result?.report.ok_to_submit || publishing) return;
    const controller = new AbortController();
    active.current = controller;
    setPublishing(true);
    setError(null);
    const form = new FormData();
    form.append("file", file);
    form.append("title", title);
    form.append("size", size);
    form.append("price_cents", String(Math.round(Number(price) * 100)));
    try {
      const item = await request("/listings", listingSchema, {
        method: "POST",
        body: form,
        signal: AbortSignal.any([
          controller.signal,
          AbortSignal.timeout(120000),
        ]),
      });
      if (active.current === controller) setPublished(item);
    } catch (failure: unknown) {
      if (!controller.signal.aborted) setError(explain(failure));
    } finally {
      if (active.current === controller) {
        setPublishing(false);
        active.current = null;
      }
    }
  }

  return (
    <div className="seller-shell">
      <main>
        <header className="page-heading">
          <p className="eyebrow">THE SELLER STUDIO</p>
          <h1>{t.pageTitle}</h1>
          <p>{t.intro}</p>
        </header>
        <section className="upload" aria-labelledby="upload-title">
          <div>
            <h2 id="upload-title">{t.uploadTitle}</h2>
            <p>{t.uploadHint}</p>
          </div>
          <form
            onSubmit={(event) => {
              event.preventDefault();
              void submit();
            }}
          >
            <label htmlFor="garment">{t.fileLabel}</label>
            <div className="file-picker">
              <span>Choose garment photo ↗</span>
              <input
                id="garment"
                name="garment"
                disabled={publishing}
                type="file"
                accept="image/jpeg,image/png,image/webp"
                aria-describedby="formats"
                onChange={(event) => chooseFile(event.target.files?.[0])}
              />
            </div>
            <p className="hint">{file?.name ?? "No photo selected"}</p>
            <p id="formats">{t.formats}</p>
            <button type="submit" disabled={!file || busy}>
              {busy ? t.busy : t.submit}
            </button>
          </form>
        </section>
        <div className="status" role="status" aria-live="polite">
          {error || (busy ? t.busy : "")}
        </div>
        <div className="workbench" aria-busy={busy}>
          <section className="comparison" aria-label={t.pageTitle}>
            <figure>
              <figcaption>{t.before}</figcaption>
              <div className="photo">
                {preview ? (
                  <Image
                    src={preview}
                    alt={t.before}
                    fill
                    unoptimized
                    sizes="(max-width: 760px) 100vw, 35vw"
                  />
                ) : (
                  <p>{t.beforeEmpty}</p>
                )}
              </div>
            </figure>
            <figure>
              <figcaption>{t.after}</figcaption>
              <div className="photo white">
                {result?.image ? (
                  <Image
                    src={result.image}
                    alt={t.after}
                    fill
                    unoptimized
                    sizes="(max-width: 760px) 100vw, 35vw"
                  />
                ) : (
                  <p>{result ? t.noGarment : t.afterEmpty}</p>
                )}
              </div>
            </figure>
            {result?.image && (
              <div className="output">
                <span>
                  {t.dimensions} {result.width} × {result.height} px · {t.size}{" "}
                  {(result.bytes / 1024).toFixed(0)} KB
                </span>
                <a href={result.image} download="thrifton-garment.jpg">
                  {t.download}
                </a>
              </div>
            )}
          </section>
          <section className="report" aria-labelledby="report-title">
            <h2 id="report-title">{t.report}</h2>
            {result ? (
              <>
                <div className="score">
                  <strong>{result.report.score}</strong>
                  <span>/ 100 {t.score}</span>
                </div>
                <p className="verdict">
                  {result.report.ok_to_submit ? t.reportReady : t.reportRetake}
                </p>
                <ul>
                  {result.report.checks.map((check) => (
                    <li key={check.id}>
                      <div className="check-title">
                        <h3>
                          {t.labels[check.id as keyof typeof t.labels] ??
                            check.label}
                        </h3>
                        <span className={`badge ${check.status}`}>
                          {t[check.status]}
                        </span>
                      </div>
                      <p lang="en" aria-label={t.advice}>
                        {check.advice}
                      </p>
                    </li>
                  ))}
                </ul>
              </>
            ) : (
              <p className="empty-report">{t.reportEmpty}</p>
            )}
          </section>
        </div>
        <section className="publish-panel" aria-labelledby="publish-title">
          <div>
            <p className="eyebrow">02 / GIVE IT A NEXT CHAPTER</p>
            <h2 id="publish-title">Ready for the rack.</h2>
            <p>
              Clean the photo first. We save both versions so buyers can see the
              whole picture.
            </p>
          </div>
          <form
            onSubmit={(event) => {
              event.preventDefault();
              void publish();
            }}
          >
            <label htmlFor="title">
              Title (required · up to 120 characters)
            </label>
            <input
              id="title"
              name="title"
              value={title}
              onChange={(event) => setTitle(event.target.value)}
              maxLength={120}
              required
            />
            <label htmlFor="size">Size (required)</label>
            <input
              id="size"
              name="size"
              value={size}
              onChange={(event) => setSize(event.target.value)}
              maxLength={32}
              required
            />
            <label htmlFor="price">Price in USD (required)</label>
            <input
              id="price"
              name="price"
              type="number"
              min="0.01"
              max="1000000"
              step="0.01"
              value={price}
              onChange={(event) => setPrice(event.target.value)}
              required
            />
            <button
              type="submit"
              disabled={
                publishing || !!published || !result?.report.ok_to_submit
              }
            >
              {publishing
                ? "Publishing…"
                : published
                  ? "Published"
                  : "Publish listing ↗"}
            </button>
            {!result?.report.ok_to_submit && (
              <p className="hint">
                Complete the photo cleanup and quality check to unlock
                publishing.
              </p>
            )}
            {published && (
              <p role="status">
                Your piece is on the rack.{" "}
                <Link href={`/products/${published.id}`}>View listing ↗</Link>
              </p>
            )}
          </form>
        </section>
        <p className="hint">{t.privacy}</p>
      </main>
    </div>
  );
}
