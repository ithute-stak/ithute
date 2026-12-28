import type { ReactNode } from "react";
import "./globals.css";

export const metadata = {
  title: "iMail",
  robots: { index: false, follow: false },
  icons: { icon: "/brand/imail-mark.webp" },
};

export default function RootLayout({ children }: { children: ReactNode }) {
  return <html lang="en"><body>{children}</body></html>;
}
