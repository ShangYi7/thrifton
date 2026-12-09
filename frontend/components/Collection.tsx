"use client";
import Link from "next/link";
import { useEffect, useState } from "react";
import { explain, pageSchema, price, request, type Listing } from "../lib/api";
import { PhotoSwitch } from "./PhotoSwitch";

/** 分頁載入讓大量刊登不會一次灌進畫面。 */
export function Collection() {
  const [items, setItems] = useState<Listing[]>([]);
  const [total, setTotal] = useState(0);
  const [page, setPage] = useState(0);
  const [reload, setReload] = useState(0);
  const [busy, setBusy] = useState(true);
  const [error, setError] = useState("");
  useEffect(() => {
    const controller = new AbortController();
    request(`/listings?offset=${page * 12}&limit=12`, pageSchema, {
      signal: controller.signal,
    })
      .then((data) => {
        setItems(data.items);
        setTotal(data.total);
        setError("");
      })
      .catch((failure: unknown) => {
        if (!controller.signal.aborted) setError(explain(failure));
      })
      .finally(() => {
        if (!controller.signal.aborted) setBusy(false);
      });
    return () => controller.abort();
  }, [page, reload]);
  return (
    <section id="collection" aria-labelledby="collection-title">
      <div className="section-heading">
        <div>
          <p className="eyebrow">THE CIRCULAR EDIT / 001</p>
          <h2 id="collection-title">Good clothes. Next chapter.</h2>
        </div>
        <span>{total} pieces / USD</span>
      </div>
      {busy ? (
        <div className="empty" role="status">
          Opening the collection…
        </div>
      ) : error ? (
        <div className="empty" role="alert">
          <h3>Collection could not load</h3>
          <p>{error}</p>
          <button
            onClick={() => {
              setBusy(true);
              setReload((value) => value + 1);
            }}
          >
            Try again
          </button>
        </div>
      ) : !items.length ? (
        <div className="empty">
          <h3>The rack is empty.</h3>
          <p>Give a pre-loved piece its next beginning.</p>
          <Link className="button" href="/sell">
            List the first piece
          </Link>
        </div>
      ) : (
        <div className="collection-grid">
          {items.map((item, index) => (
            <article className="product-card" key={item.id}>
              <div className="card-label">
                <span>
                  NO. {String(page * 12 + index + 1).padStart(2, "0")}
                </span>
                <span>PHOTO READY</span>
              </div>
              <PhotoSwitch listing={item} />
              <div className="product-title">
                <Link href={`/products/${item.id}`}>
                  <h3>{item.title}</h3>
                </Link>
                <strong>{price(item.price_cents)}</strong>
              </div>
              <div className="product-meta">
                <span>Size {item.size} · Pre-loved</span>
                <Link href={`/products/${item.id}#try-on`}>
                  Try it on me ↗
                </Link>
              </div>
            </article>
          ))}
        </div>
      )}
      {total > 12 && (
        <nav className="pagination" aria-label="Collection pages">
          <button
            disabled={!page || busy}
            onClick={() => {
              setBusy(true);
              setPage(page - 1);
            }}
          >
            Previous
          </button>
          <span>Page {page + 1}</span>
          <button
            disabled={(page + 1) * 12 >= total || busy}
            onClick={() => {
              setBusy(true);
              setPage(page + 1);
            }}
          >
            Next
          </button>
        </nav>
      )}
    </section>
  );
}
