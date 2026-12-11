"use client";
import Link from "next/link";
import { useEffect, useState } from "react";
import {
  ApiError,
  explain,
  listingSchema,
  price,
  request,
  type Listing,
} from "../lib/api";
import { PhotoSwitch } from "./PhotoSwitch";
import { TryOnPanel } from "./TryOnPanel";

/** 詳情與試穿綁定商品 ID，換頁時取消舊商品回應。 */
export function ProductDetail({ id }: { id: string }) {
  const [listing, setListing] = useState<Listing | null>(null);
  const [error, setError] = useState("");
  const [gone, setGone] = useState(false);
  const [reload, setReload] = useState(0);
  useEffect(() => {
    const controller = new AbortController();
    request(`/listings/${id}`, listingSchema, { signal: controller.signal })
      .then((item) => {
        if (!controller.signal.aborted) setListing(item);
      })
      .catch((failure: unknown) => {
        if (!controller.signal.aborted) {
          setGone(failure instanceof ApiError && failure.status === 404);
          setError(explain(failure));
        }
      });
    return () => controller.abort();
  }, [id, reload]);
  async function remove() {
    try {
      const response = await fetch(`/api/listings/${id}`, { method: "DELETE" });
      if (!response.ok) throw new Error("delete");
      setGone(true);
      setListing(null);
      setError(
        "This listing has been removed. Browse the collection for another piece.",
      );
    } catch (failure: unknown) {
      setError(explain(failure));
    }
  }
  if (error && !listing)
    return (
      <main className="empty">
        <h1>
          {gone
            ? "This piece has left the rack."
            : "We could not load this piece."}
        </h1>
        <p role="alert">{error}</p>
        {!gone && (
          <button
            onClick={() => {
              setError("");
              setReload((value) => value + 1);
            }}
          >
            Retry
          </button>
        )}{" "}
        <Link href="/">Back to collection</Link>
      </main>
    );
  if (!listing)
    return (
      <main className="empty" role="status">
        Finding your piece…
      </main>
    );
  return (
    <main>
      <Link className="back-link" href="/">
        ← Back to the edit
      </Link>
      <section className="product-detail">
        <PhotoSwitch listing={listing} />
        <div className="product-description">
          <p className="eyebrow">PRE-LOVED / PHOTO READY</p>
          <h1>{listing.title}</h1>
          <p className="detail-price">{price(listing.price_cents)}</p>
          <div className="detail-facts">
            <span>Size</span>
            <strong>{listing.size}</strong>
            <span>Condition</span>
            <strong>Pre-loved</strong>
            <span>Currency</span>
            <strong>USD</strong>
          </div>
          <p>
            The listing photo is a clean white-background shot. The fitting room
            uses the seller&apos;s original photo, which gives the truer try-on.
          </p>
          <a className="button wide" href="#try-on">
            Try it on me ↗
          </a>
          <Link className="text-link" href="/compare">
            See what the pre-flight check catches ↗
          </Link>
          <p className="hint">
            Prototype demo. No checkout or purchase; virtual try-on depends on
            available demo credits.
          </p>
          {listing.is_owner && (
            <details>
              <summary>Manage your listing</summary>
              <p>
                Removing this piece hides it from the collection immediately.
              </p>
              <button className="secondary" onClick={() => void remove()}>
                Remove listing
              </button>
            </details>
          )}
          {error && <p role="alert">{error}</p>}
        </div>
      </section>
      <TryOnPanel key={listing.id} listing={listing} />
    </main>
  );
}
