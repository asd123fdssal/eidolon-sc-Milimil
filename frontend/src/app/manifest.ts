import type { MetadataRoute } from "next";

export default function manifest(): MetadataRoute.Manifest {
  return {
    id: "/",
    name: "SC Chat",
    short_name: "SC Chat",
    lang: "ko",
    start_url: "/",
    scope: "/",
    display: "standalone",
    icons: [{ src: "/apple-icon.png", sizes: "180x180", type: "image/png" },
            { src: "/icon.svg", sizes: "any", type: "image/svg+xml" }],
  };
}
