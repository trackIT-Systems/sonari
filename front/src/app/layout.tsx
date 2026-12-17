import "./globals.css";
import { Alegreya_Sans } from "next/font/google";

import { ClientProvider } from "@/app/client";
import type { Metadata } from "next";
import Notification from "@/components/Notification";

import { HOST } from "@/api/common";
import { THEME_INIT_SCRIPT } from "@/utils/theme";

// The trackIT text face, as in ecohub. It has no 600 (semibold maps to 700 in globals.css).
const alegreyaSans = Alegreya_Sans({
  subsets: ["latin", "latin-ext"],
  weight: ["100", "400", "500", "700", "800"],
  style: ["normal", "italic"],
  variable: "--font-alegreya-sans",
});

export const metadata: Metadata = {
  title: "Sonari",
  description: "Audio annotation tool for machine learning",
};

export default function RootLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return (
    <html
      lang="en"
      data-theme="light"
      className={alegreyaSans.variable}
      // The init script changes data-theme before React hydrates.
      suppressHydrationWarning
    >
      <head>
      <script dangerouslySetInnerHTML={{ __html: THEME_INIT_SCRIPT }} />
      <link rel="icon" sizes="any" href={`${HOST}/favicon.ico`}/>
      <link rel="icon" type="image/svg+xml" href={`${HOST}/icon.svg`} />
      <link rel="apple-touch-icon" href={`${HOST}/apple-touch-icon.png`} />
      <link rel="manifest" href={`${HOST}/manifest.webmanifest`} />
      </head>
      <body
        className="font-sans text-sm bg-base-200 text-base-content min-h-screen min-w-0 w-full overflow-x-hidden"
      >
        <ClientProvider>
          {children}
          <Notification />
        </ClientProvider>
      </body>
    </html>
  );
}
