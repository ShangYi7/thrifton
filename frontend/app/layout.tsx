import type { Metadata } from "next";
import type { ReactNode } from "react";
import "./globals.css";
import Link from "next/link";
import { ModeBanner } from "../components/ModeBanner";

export const metadata: Metadata = {
  title: "ThriftOn — Second hand. First choice.",
  description:
    "Pre-flight garment photo check, clean catalog shots, and virtual try-on for secondhand fashion.",
};

/** 共用英文導覽與可跳過導覽的無障礙入口。 */
export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="en">
      <body>
        <a className="skip-link" href="#content">
          Skip to content
        </a>
        <ModeBanner />
        <nav className="site-nav" aria-label="Main navigation">
          <Link className="brand" href="/">
            <span aria-hidden="true">↻</span> thrift
            <span className="brand-on">on</span>
            <sup>®</sup>
          </Link>
          <div>
            <Link href="/">The edit</Link>
            <Link href="/compare">The check</Link>
            <Link className="nav-sell" href="/sell">
              Sell a piece ↗
            </Link>
          </div>
        </nav>
        <div id="content">{children}</div>
        <footer className="site-footer">
          <Link className="brand" href="/">
            ↻ thrifton
          </Link>
          <p>Good things deserve another go.</p>
          <span>HACKTHEFASHION GLOBAL&apos;26 PROTOTYPE · NO CHECKOUT</span>
        </footer>
      </body>
    </html>
  );
}
