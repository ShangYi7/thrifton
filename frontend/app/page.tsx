import Link from "next/link";
import Image from "next/image";
import { Collection } from "../components/Collection";

/** 首頁以編輯選物的視覺串起賣家與買家入口。 */
export default function HomePage() {
  return (
    <main>
      <section className="hero">
        <div className="hero-copy">
          <p className="eyebrow">LESS NEW. MORE YOU.</p>
          <h1>
            Second hand.
            <br />
            <em>First choice.</em>
          </h1>
          <p className="hero-description">
            A fresh look at pre-loved clothes.
            <br />
            See the piece. Try the possibility.
          </p>
          <div className="hero-actions">
            <a className="button" href="#collection">
              Explore the edit ↘
            </a>
            <Link href="/sell">Give a piece a new start ↗</Link>
          </div>
          <div className="hero-footnote">
            <span>01 / CLEAN THE PHOTO</span>
            <span>02 / FIND YOUR FIT</span>
            <span>03 / KEEP IT CIRCULAR</span>
          </div>
        </div>
        <div className="hero-art">
          <span className="edition">
            THE NEXT CHAPTER
            <br />
            VOL. 01 — 2026
          </span>
          <Image
            src="/demo/forest-original.jpg"
            alt="Synthetic forest-green striped top, no person pictured"
            fill
            priority
            sizes="(max-width: 700px) 100vw, 45vw"
          />
          <span className="art-caption">
            A GOOD PIECE DESERVES ANOTHER LOOK.
          </span>
          <span className="circular-stamp" aria-hidden="true">
            wear
            <br />
            again. ↻
          </span>
        </div>
      </section>
      <div className="manifesto">
        <span>↻</span>
        <p>
          Better photos. Less guesswork. <em>More second chances.</em>
        </p>
        <Link href="/compare">See what the check catches ↗</Link>
      </div>
      <Collection />
    </main>
  );
}
