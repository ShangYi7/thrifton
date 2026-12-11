"use client";

import Image from "next/image";
import Link from "next/link";
import { useEffect, useState } from "react";
import {
  explain,
  request,
  showcaseSchema,
  type ShowcaseItem,
} from "../lib/api";

type ShowcaseData = { license: string; items: ShowcaseItem[] };

/**
 * 額度用完時自動顯示的範例展示：呈現把關攔下 vs 通過且用原圖試穿成功的已記錄結果，
 * 明確標註 Pexels 衣服照來源與 Clothsy 在 AI 虛構人物上的生成說明，不消耗額度。
 */
export function FallbackShowcase({ reason }: { reason: "total" | "session" }) {
  const [data, setData] = useState<ShowcaseData | null>(null);
  const [configured, setConfigured] = useState(true);
  const [busy, setBusy] = useState(true);
  const [error, setError] = useState("");
  const [reload, setReload] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    request("/showcase", showcaseSchema, { signal: controller.signal })
      .then((body) => {
        if (controller.signal.aborted) return;
        if (body.configured) {
          setData({ license: body.license, items: body.items });
        } else {
          setConfigured(false);
        }
      })
      .catch((failure: unknown) => {
        if (!controller.signal.aborted) setError(explain(failure));
      })
      .finally(() => {
        if (!controller.signal.aborted) setBusy(false);
      });
    return () => controller.abort();
  }, [reload]);

  const cleared =
    data?.items
      .filter(
        (item) =>
          item.gate === "pass" && item.images.includes("tryon-original"),
      )
      .slice(0, 3) ?? [];
  const stopped =
    data?.items.filter((item) => item.gate === "retake").slice(0, 3) ?? [];
  const featured = [...cleared, ...stopped];

  return (
    <div className="fallback-showcase" role="region" aria-label="Recorded try-on examples">
      <div className="quota-notice">
        <p className="eyebrow">
          {reason === "total"
            ? "DEMO CREDITS REACHED · SHOWCASE MODE"
            : "SESSION LIMIT REACHED · SHOWCASE MODE"}
        </p>
        <h3>
          {reason === "total"
            ? "All live try-on credits for this demo have been used."
            : "You have reached this session's live try-on limit."}
        </h3>
        <p>
          You can still upload garment photos on the{" "}
          <Link href="/sell">Seller Studio</Link> for free pre-flight checks and
          white-background catalog cleanup. Below are recorded Clothsy try-on
          examples (generated on a fictional AI person) showing what the
          pre-flight gate clears vs. stops.
        </p>
      </div>

      {busy ? (
        <div className="empty" role="status">
          Loading recorded try-on examples…
        </div>
      ) : error ? (
        <div className="empty" role="alert">
          <p>{error}</p>
          <button
            type="button"
            className="secondary"
            onClick={() => {
              setError("");
              setBusy(true);
              setReload((value) => value + 1);
            }}
          >
            Retry examples
          </button>
        </div>
      ) : !configured || featured.length === 0 ? (
        <div className="empty">
          <p>
            Offline recorded examples are not loaded on this server. You can
            still test the free garment pre-flight check or browse the
            collection.
          </p>
          <Link className="button" href="/sell">
            Check a garment photo ↗
          </Link>
        </div>
      ) : (
        <>
          <div className="showcase-grid">
            {featured.map((item) => {
              const isStopped = item.gate === "retake";
              return (
                <article className="showcase-card" key={item.id}>
                  <header>
                    <h2>{item.id}</h2>
                    <span className={`badge ${isStopped ? "fail" : "pass"}`}>
                      {isStopped ? "Retake" : "Cleared"} · {item.score}/100
                    </span>
                  </header>
                  <div className="showcase-images">
                    <figure>
                      <div className="showcase-photo">
                        <Image
                          src={`/api/showcase/${item.id}/original`}
                          alt={`Seller photo ${item.id}`}
                          fill
                          unoptimized
                          sizes="(max-width: 1000px) 30vw, 15vw"
                        />
                      </div>
                      <figcaption>Seller photo</figcaption>
                    </figure>
                    <figure>
                      <div className="showcase-photo">
                        <Image
                          src={`/api/showcase/${item.id}/catalog`}
                          alt={`Catalog photo ${item.id}`}
                          fill
                          unoptimized
                          sizes="(max-width: 1000px) 30vw, 15vw"
                        />
                      </div>
                      <figcaption>
                        {isStopped ? "Catalog (not sent)" : "Catalog photo"}
                      </figcaption>
                    </figure>
                    <figure>
                      {item.images.includes("tryon-original") ? (
                        <div className="showcase-photo">
                          <Image
                            src={`/api/showcase/${item.id}/tryon-original`}
                            alt={`AI try-on result for ${item.id}`}
                            fill
                            unoptimized
                            sizes="(max-width: 1000px) 30vw, 15vw"
                          />
                        </div>
                      ) : (
                        <div className="showcase-photo missing">Not recorded</div>
                      )}
                      <figcaption>
                        AI try-on (fictional AI person)
                      </figcaption>
                    </figure>
                  </div>
                  <p className="fallback-note">{item.note}</p>
                  <p className="showcase-credit">
                    Garment photo by {item.author} on{" "}
                    <a href={item.source_url} target="_blank" rel="noreferrer">
                      Pexels ↗
                    </a>{" "}
                    · Try-on generated by Clothsy AI on a fictional person.
                  </p>
                </article>
              );
            })}
          </div>
          <div className="fallback-footer">
            <p className="hint">{data?.license}</p>
            <Link className="text-link" href="/compare">
              Open full pre-flight showcase ↗
            </Link>
          </div>
        </>
      )}
    </div>
  );
}
