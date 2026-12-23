import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// En développement, /api et /health sont redirigés vers le backend FastAPI.
// 127.0.0.1 plutôt que localhost : sous Windows, Node résout localhost en IPv6 (::1)
// alors qu'uvicorn écoute en IPv4 par défaut.
const backend = process.env.VITE_BACKEND_URL || "http://127.0.0.1:8000";

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: {
      "/api": backend,
      "/health": backend,
    },
  },
});
