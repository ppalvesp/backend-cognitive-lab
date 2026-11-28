import type { MetadataRoute } from "next";

export const dynamic = "force-static";

export default function manifest(): MetadataRoute.Manifest {
  return {
    name: "Backend Cognitive Lab — Roadmap 2026",
    short_name: "BackendLab",
    description:
      "Plataforma de estudo ativo para engenharia Backend com FSRS, prática intercalada, Worked/Faded Examples e calibração metacognitiva.",
    start_url: "/",
    display: "standalone",
    orientation: "portrait-primary",
    background_color: "#0B0F17",
    theme_color: "#0B0F17",
    categories: ["education", "developer tools", "productivity"],
    icons: [
      {
        src: "/icons/icon-192.png",
        sizes: "192x192",
        type: "image/png",
        purpose: "any",
      },
      {
        src: "/icons/icon-512.png",
        sizes: "512x512",
        type: "image/png",
        purpose: "maskable",
      },
    ],
  };
}
