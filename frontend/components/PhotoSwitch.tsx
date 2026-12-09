"use client";
import Image from "next/image";
import { useState } from "react";
import type { Listing } from "../lib/api";

/** 商品卡與詳情共用照片切換，避免兩份互動各自漂移。 */
export function PhotoSwitch({ listing }: { listing: Listing }) {
  const [original, setOriginal] = useState(false);
  const [failed, setFailed] = useState(false);
  return (
    <div className="photo-switch">
      <div className="garment-photo">
        {failed ? (
          <p role="status">Photo unavailable. Refresh to retry.</p>
        ) : (
          <Image
            src={original ? listing.original_url : listing.cleaned_url}
            alt={`${listing.title} — ${original ? "original" : "cleaned"} photo`}
            fill
            unoptimized
            sizes="(max-width: 600px) 100vw, 45vw"
            onError={() => setFailed(true)}
          />
        )}
      </div>
      <div className="segmented" aria-label="Product photo">
        <button
          type="button"
          aria-pressed={!original}
          onClick={() => {
            setOriginal(false);
            setFailed(false);
          }}
        >
          Cleaned
        </button>
        <button
          type="button"
          aria-pressed={original}
          onClick={() => {
            setOriginal(true);
            setFailed(false);
          }}
        >
          Original
        </button>
      </div>
    </div>
  );
}
