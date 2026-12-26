import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "IRRU — Personal AI Assistant",
  description: "IRRU, a private, local-first personal AI assistant.",
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
