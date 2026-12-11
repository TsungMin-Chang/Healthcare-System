import type { Metadata } from "next";
import { Figtree, Geist_Mono } from "next/font/google";
import "leaflet/dist/leaflet.css";
import "./globals.css";
import { RoleProvider } from "@/components/layout/role-provider";
import { AppShell } from "@/components/layout/app-shell";
import { Toaster } from "@/components/ui/sonner";

// Figtree is the brand font from Juan's palette. shadcn's theme reads --font-sans.
const figtree = Figtree({ variable: "--font-sans", subsets: ["latin"], weight: ["400", "500", "700", "800"] });
const geistMono = Geist_Mono({ variable: "--font-geist-mono", subsets: ["latin"] });

export const metadata: Metadata = {
  title: "Ignis & Terra Health",
  description: "ADB 2026 group 5: spatial + graph healthcare system",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" className={`${figtree.variable} ${geistMono.variable} h-full antialiased`}>
      <body className="min-h-full">
        <RoleProvider>
          <AppShell>{children}</AppShell>
        </RoleProvider>
        <Toaster richColors />
      </body>
    </html>
  );
}
