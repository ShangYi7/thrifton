"use client";
import Link from "next/link";
import { useEffect, useState } from "react";
import {
  explain,
  listingSchema,
  pageSchema,
  request,
  type Listing,
} from "../../lib/api";
import { TryOnPanel } from "../../components/TryOnPanel";

/** 比較結果保留各自成功狀態與延遲，live 時仍沿用同一個回應契約。 */
export default function ComparePage() {
  const [items, setItems] = useState<Listing[]>([]);
  const [selected, setSelected] = useState<Listing | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(true);
  const [offset, setOffset] = useState(0);
  const [total, setTotal] = useState(0);
  const [reload, setReload] = useState(0);
  useEffect(() => {
    const controller = new AbortController();
    async function load() {
      try {
        const data = await request(
          `/listings?limit=48&offset=${offset}`,
          pageSchema,
          { signal: controller.signal },
        );
        if (controller.signal.aborted) return;
        setItems(data.items);
        setTotal(data.total);
        const id = new URLSearchParams(window.location.search).get("listing");
        const detail =
          id && offset === 0
            ? await request(`/listings/${id}`, listingSchema, {
                signal: controller.signal,
              })
            : data.items[0];
        if (!controller.signal.aborted) setSelected(detail ?? null);
      } catch (failure: unknown) {
        if (!controller.signal.aborted) setError(explain(failure));
      } finally {
        if (!controller.signal.aborted) setBusy(false);
      }
    }
    void load();
    return () => controller.abort();
  }, [reload, offset]);
  return (
    <main>
      <header className="page-heading">
        <p className="eyebrow">THE PHOTO EXPERIMENT</p>
        <h1>
          Same piece.
          <br />
          <em>A different starting point.</em>
        </h1>
        <p>
          Original input vs. cleaned input. One person, one garment, two
          measured outcomes.
        </p>
      </header>
      {busy ? (
        <div className="empty" role="status">
          Loading pieces…
        </div>
      ) : error ? (
        <div className="empty">
          <h2>Comparison could not load</h2>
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
          <Link href="/">Browse collection</Link>
        </div>
      ) : !selected ? (
        <div className="empty">
          <h2>No pieces to compare yet.</h2>
          <Link href="/sell">List a piece first ↗</Link>
        </div>
      ) : (
        <>
          <div className="compare-selector">
            <label htmlFor="piece">Choose a piece</label>
            <select
              id="piece"
              value={selected.id}
              onChange={(event) =>
                setSelected(
                  items.find((item) => item.id === event.target.value) ?? null,
                )
              }
            >
              {!items.some((item) => item.id === selected.id) && (
                <option value={selected.id}>{selected.title}</option>
              )}
              {items.map((item) => (
                <option key={item.id} value={item.id}>
                  {item.title}
                </option>
              ))}
            </select>
            <span className="hint">Mock simulation, not a benchmark.</span>
            {total > 48 && (
              <div className="pagination">
                <button
                  disabled={!offset}
                  onClick={() => {
                    setBusy(true);
                    setOffset(Math.max(0, offset - 48));
                  }}
                >
                  Previous pieces
                </button>
                <button
                  disabled={offset + 48 >= total}
                  onClick={() => {
                    setBusy(true);
                    setOffset(offset + 48);
                  }}
                >
                  Next pieces
                </button>
              </div>
            )}
          </div>
          <TryOnPanel key={selected.id} listing={selected} compare />
        </>
      )}
    </main>
  );
}
