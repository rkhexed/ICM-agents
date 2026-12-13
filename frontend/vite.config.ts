import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// The API runs locally (uv run uvicorn apdesk.api:app --port 8010); /api is proxied to it.
// Without it the app replays public/data (apdesk.bench.export); base "./" lets the build sit under any path.
export default defineConfig({
  base: "./",
  plugins: [react()],
  server: {
    port: 5173,
    proxy: { "/api": { target: process.env.API_URL || "http://127.0.0.1:8010", rewrite: (p) => p.replace(/^\/api/, "") } },
  },
});
