import type { Metadata } from "next";
import type { ReactNode } from "react";
import "./globals.css";

export const metadata: Metadata = { title: "ThriftOn｜商品照片整理", description: "二手衣商品照片整理工作台" };

/** 提供共用語言與頁面結構，讓輔助工具正確朗讀繁體中文。 */
export default function RootLayout({ children }: { children: ReactNode }) {
  return <html lang="zh-Hant"><body>{children}</body></html>;
}
