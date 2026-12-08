/// <reference types="vitest/config" />
import { defineConfig, type ProxyOptions } from "vite";
import react from "@vitejs/plugin-react";

// Django runs on :8000. Proxying /api and /media keeps the SPA and the API on one origin in development too,
// so the session cookie and CSRF work exactly as in production (SPA at /, API at /api). The admin (and its static
// files) too: set-password links made in it point at the address it's open on, which must be the app's. Not when
// DEV_LAN_IP opens the app to the network: the admin then stays on this machine (localhost:8000).
const backend = process.env.BACKEND_URL ?? "http://localhost:8000";
const admin: Record<string, ProxyOptions> = process.env.DEV_LAN_IP
  ? {}
  : { "/admin": { target: backend, changeOrigin: false }, "/static": { target: backend, changeOrigin: false } };

export default defineConfig({
  plugins: [react()],
  server: {
    host: true, // reachable through the devcontainer's forwarded port
    port: 5173,
    // Docker on a Windows drive (WSL /mnt/c) never delivers file-change events to the container: poll instead
    watch: process.env.VITE_USE_POLLING ? { usePolling: true, interval: 300 } : undefined,
    // changeOrigin: false keeps the browser's Host (localhost:5173): Django's ALLOWED_HOSTS and its CSRF
    // origin check then see the same origin the browser sends, instead of the proxy target's host.
    proxy: {
      "/api": { target: backend, changeOrigin: false },
      "/media": { target: backend, changeOrigin: false },
      ...admin,
    },
  },
  test: { environment: "node" },
});
