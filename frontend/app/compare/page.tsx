"use client";
import Image from "next/image";
import Link from "next/link";
import { useEffect, useState } from "react";
import {
  explain,
  request,
  showcaseSchema,
  type ImageKind,
  type ShowcaseItem,
} from "../../lib/api";
import { messages as t } from "../../lib/messages";

type Data = { license: string; items: ShowcaseItem[] };
type Filter = "retake" | "pass";

/** 只顯示 manifest 有的圖；沒有的格子保留同樣比例，避免卡片高度跳動。 */
function Photo({
  item,
  kind,
  caption,
}: {
  item: ShowcaseItem;
  kind: ImageKind;
  caption: string;
}) {
  const available = item.images.includes(kind);
  return (
    <figure>
      {available ? (
        <div className="showcase-photo">
          <Image
            src={`/api/showcase/${item.id}/${kind}`}
            alt={`${caption} for ${item.id}`}
            fill
            unoptimized
            sizes="(max-width: 1000px) 30vw, 15vw"
          />
        </div>
      ) : (
        <div className="showcase-photo missing">Not generated</div>
      )}
      <figcaption>{caption}</figcaption>
    </figure>
  );
}

function Card({ item }: { item: ShowcaseItem }) {
  const stopped = item.gate === "retake";
  const issues = item.checks.filter((check) => check.status !== "pass");
  const retest =
    item.pivot.status === "blocked"
      ? "Stopped at the gate. 1 credit saved."
      : item.pivot.status === "submitted"
        ? `Sent. Scored ${item.pivot.score ?? "?"}/8. ${item.pivot.verdict ?? ""}`
        : "Not part of the retest.";
  return (
    <article className="showcase-card">
      <header>
        <h2>{item.id}</h2>
        <span className={`badge ${stopped ? "fail" : "pass"}`}>
          {stopped ? "Retake" : "Cleared"} · {item.score}/100
        </span>
      </header>
      <div className="showcase-images">
        <Photo item={item} kind="original" caption="Seller photo" />
        <Photo
          item={item}
          kind="catalog"
          caption={stopped ? "Listing photo (not sent)" : "Listing photo"}
        />
        <Photo
          item={item}
          kind={
            item.images.includes("tryon-pivot")
              ? "tryon-pivot"
              : "tryon-original"
          }
          caption={
            item.images.includes("tryon-pivot")
              ? "Try-on from listing photo (retest)"
              : "Recorded try-on from the raw photo"
          }
        />
      </div>
      {issues.length > 0 && (
        <ul aria-label="Check results">
          {issues.map((check) => (
            <li key={check.id}>
              <span className={`badge ${check.status}`}>
                {check.status === "fail" ? "Retake" : "Check"}
              </span>
              <span>
                <strong>
                  {t.labels[check.id as keyof typeof t.labels] ?? check.label}
                </strong>{" "}
                {check.advice}
              </span>
            </li>
          ))}
        </ul>
      )}
      <dl>
        <dt>Why</dt>
        <dd>{item.note}</dd>
        <dt>A/B run</dt>
        <dd>
          Raw photo {item.ab.original}/8 · old cleanup {item.ab.cleaned}/8.{" "}
          {item.ab.verdict}
        </dd>
        <dt>Retest</dt>
        <dd>{retest}</dd>
      </dl>
      <p className="showcase-credit">
        Photo by {item.author} on{" "}
        <a href={item.source_url} target="_blank" rel="noreferrer">
          Pexels ↗
        </a>
      </p>
    </article>
  );
}

/** 離線唯讀展示：重播已記錄的結果，不呼叫試穿、不花額度。 */
export default function ComparePage() {
  const [data, setData] = useState<Data | null>(null);
  const [configured, setConfigured] = useState(true);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(true);
  const [reload, setReload] = useState(0);
  const [filter, setFilter] = useState<Filter>("retake");

  useEffect(() => {
    const controller = new AbortController();
    async function load() {
      try {
        const body = await request("/showcase", showcaseSchema, {
          signal: controller.signal,
        });
        if (controller.signal.aborted) return;
        if (body.configured) {
          setData({ license: body.license, items: body.items });
        } else {
          setConfigured(false);
        }
      } catch (failure: unknown) {
        if (!controller.signal.aborted) setError(explain(failure));
      } finally {
        if (!controller.signal.aborted) setBusy(false);
      }
    }
    void load();
    return () => controller.abort();
  }, [reload]);

  const stopped = data?.items.filter((item) => item.gate === "retake") ?? [];
  const cleared = data?.items.filter((item) => item.gate === "pass") ?? [];
  const retested =
    data?.items.filter((item) => item.pivot.status !== "not_retested") ?? [];
  const saved = retested.filter(
    (item) => item.pivot.status === "blocked",
  ).length;
  const sent = retested.filter((item) => item.pivot.status === "submitted");
  const wins = sent.filter(
    (item) => (item.pivot.score ?? 0) > item.ab.original,
  ).length;
  const shown = filter === "retake" ? stopped : cleared;

  return (
    <main>
      <header className="page-heading">
        <p className="eyebrow">THE PRE-FLIGHT CHECK</p>
        <h1>
          Stopped before
          <br />
          <em>a credit was spent.</em>
        </h1>
        <p>
          A read-only replay of 15 recorded stock photos. Nothing on this page
          calls the try-on service.
        </p>
      </header>
      {busy ? (
        <div className="empty" role="status">
          Loading the recorded run…
        </div>
      ) : error ? (
        <div className="empty">
          <h2>The showcase could not load</h2>
          <p role="alert">{error}</p>
          <button
            onClick={() => {
              setError("");
              setBusy(true);
              setReload((value) => value + 1);
            }}
          >
            Retry
          </button>
        </div>
      ) : !configured || !data ? (
        <div className="empty">
          <h2>The offline showcase isn&apos;t set up on this server.</h2>
          <p>
            The operator can build it with scripts/build_showcase.py and set
            SHOWCASE_DIR.
          </p>
          <Link href="/sell">Check your own photo ↗</Link>
        </div>
      ) : data.items.length === 0 ? (
        <div className="empty">
          <h2>No recorded photos yet.</h2>
          <Link href="/sell">Check your own photo ↗</Link>
        </div>
      ) : (
        <>
          <section className="showcase-stats" aria-label="Summary">
            <div>
              <strong>
                {stopped.length} of {data.items.length}
              </strong>
              <span>photos stopped before try-on</span>
            </div>
            <div>
              <strong>{saved}</strong>
              <span>
                credits saved in the retest of {retested.length} photos
              </span>
            </div>
            <div>
              <strong>
                {wins} of {sent.length}
              </strong>
              <span>
                sent listing photos beat the recorded raw-photo try-on
              </span>
            </div>
          </section>
          <div
            className="segmented showcase-filter"
            role="group"
            aria-label="Filter photos"
          >
            <button
              aria-pressed={filter === "retake"}
              onClick={() => setFilter("retake")}
            >
              Stopped ({stopped.length})
            </button>
            <button
              aria-pressed={filter === "pass"}
              onClick={() => setFilter("pass")}
            >
              Cleared ({cleared.length})
            </button>
          </div>
          <div className="showcase-grid">
            {shown.map((item) => (
              <Card key={item.id} item={item} />
            ))}
          </div>
          <p className="hint">{data.license}</p>
        </>
      )}
    </main>
  );
}
