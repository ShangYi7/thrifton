import type { Metadata } from "next";
import type { ReactNode } from "react";
import "./globals.css";
import Link from "next/link";

export const metadata: Metadata = {
  title: "ThriftOn — Second hand. First choice.",
  description: "A fresh look at pre-loved clothes. A local mock fitting room.",
};

/** 共用英文導覽與可跳過導覽的無障礙入口。 */
export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="en">
      <body>
        <a className="skip-link" href="#content">
          Skip to content
        </a>
        <div className="announcement">
          A LOCAL EXPERIMENT IN CIRCULAR FASHION{" "}
          <span>MOCK MODE / NO REAL AI FITTING</span>
        </div>
        <nav className="site-nav" aria-label="Main navigation">
          <Link className="brand" href="/">
            <span aria-hidden="true">↻</span> thrift
            <span className="brand-on">on</span>
            <sup>®</sup>
          </Link>
          <div>
            <Link href="/">The edit</Link>
            <Link href="/compare">The experiment</Link>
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
          <span>LOCAL MOCK PROTOTYPE · NO CHECKOUT</span>
        </footer>
      </body>
    </html>
  );
}
