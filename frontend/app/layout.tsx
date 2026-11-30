
import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "Product Video Generator",
  description: "AI-powered product promotional video generator",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
