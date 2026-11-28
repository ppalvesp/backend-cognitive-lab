import type { Metadata, Viewport } from "next";
import "@fontsource-variable/inter";
import "@fontsource-variable/jetbrains-mono";
import { PwaProvider } from "@/components/pwa/PwaProvider";
import { AuthProvider } from "@/lib/auth-context";
import { ReadingComfortProvider } from "@/lib/reading-comfort";
import "./globals.css";

export const metadata: Metadata = {
  title: {
    default: "Backend Cognitive Lab — Roadmap 2026",
    template: "%s | Backend Cognitive Lab",
  },
  description:
    "Plataforma de estudo ativo para desenvolvimento Backend baseada no Backend Developer Roadmap (2026) e em evidências da ciência cognitiva.",
  manifest: "/manifest.webmanifest",
  appleWebApp: {
    capable: true,
    statusBarStyle: "black-translucent",
    title: "BackendLab",
  },
  icons: {
    icon: "/icons/icon-192.png",
    apple: "/icons/apple-touch-icon.png",
  },
};

export const viewport: Viewport = {
  themeColor: "#0B0F17",
  width: "device-width",
  initialScale: 1,
  viewportFit: "cover",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="pt-BR">
      <body className="min-h-dvh bg-canvas font-sans text-slate-200 antialiased selection:bg-accent/30 selection:text-white">
        <ReadingComfortProvider>
          <AuthProvider>
            <PwaProvider>{children}</PwaProvider>
          </AuthProvider>
        </ReadingComfortProvider>
      </body>
    </html>
  );
}
