import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "CCTV Command Center | Distributed HAR System",
  description: "Real-Time Distributed Human Activity Recognition CCTV Monitoring Dashboard",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="en" className="dark">
      <body className="bg-background text-gray-200 antialiased min-h-screen">
        {children}
      </body>
    </html>
  );
}
