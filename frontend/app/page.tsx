"use client";

import Image from "next/image";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { cleanGarment, type CleanResult } from "../lib/garment";
import { errorMessage, messages as t } from "../lib/messages";

/** 賣家先確認前後對照與品質，再下載商品照；此頁不建立試穿工作。 */
export default function SellerPage() {
  const [file, setFile] = useState<File | null>(null);
  const [preview, setPreview] = useState<string | null>(null);
  const [result, setResult] = useState<CleanResult | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const active = useRef<AbortController | null>(null);

  useEffect(() => () => { if (preview) URL.revokeObjectURL(preview); }, [preview]);
  useEffect(() => () => active.current?.abort(), []);

  /** 換圖時取消舊工作，避免稍晚回來的結果覆蓋目前選擇。 */
  function chooseFile(selected: File | undefined) {
    active.current?.abort();
    active.current = null;
    setBusy(false);
    setResult(null);
    setError(null);
    setPreview(null);
    setFile(null);
    if (!selected) return;
    if (!["image/jpeg", "image/png", "image/webp"].includes(selected.type)) { setError(t.unsupported); return; }
    if (selected.size > 15 * 1024 * 1024) { setError(t.uploadTooLarge); return; }
    setFile(selected);
    setPreview(URL.createObjectURL(selected));
  }

  /** 失敗時保留原圖，讓賣家可以直接重試。 */
  async function submit() {
    if (!file || busy) return;
    const controller = new AbortController();
    active.current = controller;
    let timedOut = false;
    const timeout = window.setTimeout(() => { timedOut = true; controller.abort(); }, 120_000);
    setBusy(true);
    setError(null);
    try {
      const cleaned = await cleanGarment(file, controller.signal);
      if (active.current === controller) setResult(cleaned);
    } catch (failure: unknown) {
      if (active.current === controller) setError(timedOut ? t.timeout : errorMessage(failure));
    } finally {
      window.clearTimeout(timeout);
      if (active.current === controller) { setBusy(false); active.current = null; }
    }
  }

  return <div className="shell">
    <aside className="sidebar">
      <Link className="brand" href="/" aria-label={t.brand}><span aria-hidden="true">↻</span>{t.brand}</Link>
      <p className="workspace">{t.workspace}</p>
      <span className="current">{t.step}</span>
      <p className="local">{t.local}</p>
    </aside>
    <main>
      <header><h1>{t.pageTitle}</h1><p>{t.intro}</p></header>
      <section className="upload" aria-labelledby="upload-title">
        <div><h2 id="upload-title">{t.uploadTitle}</h2><p>{t.uploadHint}</p></div>
        <form onSubmit={(event) => { event.preventDefault(); void submit(); }}>
          <label htmlFor="garment">{t.fileLabel}</label>
          <input id="garment" type="file" accept="image/jpeg,image/png,image/webp" aria-describedby="formats" onChange={(event) => chooseFile(event.target.files?.[0])} />
          <p id="formats">{t.formats}</p>
          <button type="submit" disabled={!file || busy}>{busy ? t.busy : t.submit}</button>
        </form>
      </section>
      <div className="status" role="status" aria-live="polite">{error || (busy ? t.busy : "")}</div>
      <div className="workbench" aria-busy={busy}>
        <section className="comparison" aria-label={t.pageTitle}>
          <figure><figcaption>{t.before}</figcaption><div className="photo">{preview ? <Image src={preview} alt={t.before} fill unoptimized sizes="(max-width: 760px) 100vw, 35vw" /> : <p>{t.beforeEmpty}</p>}</div></figure>
          <figure><figcaption>{t.after}</figcaption><div className="photo white">{result?.image ? <Image src={result.image} alt={t.after} fill unoptimized sizes="(max-width: 760px) 100vw, 35vw" /> : <p>{result ? t.noGarment : t.afterEmpty}</p>}</div></figure>
          {result?.image && <div className="output"><span>{t.dimensions} {result.width} × {result.height} px · {t.size} {(result.bytes / 1024).toFixed(0)} KB</span><a href={result.image} download="thrifton-garment.jpg">{t.download}</a></div>}
        </section>
        <section className="report" aria-labelledby="report-title">
          <h2 id="report-title">{t.report}</h2>
          {result ? <>
            <div className="score"><strong>{result.report.score}</strong><span>/ 100 {t.score}</span></div>
            <p className="verdict">{result.report.ok_to_submit ? t.reportReady : t.reportRetake}</p>
            <ul>{result.report.checks.map((check) => <li key={check.id}>
              <div className="check-title"><h3>{t.labels[check.id as keyof typeof t.labels] ?? check.label}</h3><span className={`badge ${check.status}`}>{t[check.status]}</span></div>
              <p lang="en" aria-label={t.advice}>{check.advice}</p>
            </li>)}</ul>
          </> : <p className="empty-report">{t.reportEmpty}</p>}
        </section>
      </div>
      <footer>{t.privacy}</footer>
    </main>
  </div>;
}
