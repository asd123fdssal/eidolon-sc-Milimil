import type { Metadata } from "next";
import Link from "next/link";

import "./globals.css";
import { copy } from "@/i18n";

export const metadata: Metadata = { title: copy.failure.pageMissing };

export default function GlobalNotFound() {
  return (
    <html lang="ko">
      <body className="grid min-h-svh place-items-center">
        <main className="space-y-4 px-6 text-center">
          <h1 className="text-header font-semibold">{copy.failure.pageMissing}</h1>
          <Link className="underline" href="/">{copy.failure.home}</Link>
        </main>
      </body>
    </html>
  );
}
