import react from "@vitejs/plugin-react";
import { defineConfig, loadEnv } from "vite";

// Built files are served by the Python server (src/volvex/server.py) from ui/dist.
// `volvex app --dev` runs this dev server instead (hot reload) and passes the Python
// server's address in VOLVEX_BACKEND, so the UI's WebSocket is forwarded there.
export default defineConfig(({ mode }) => {
  const backend = loadEnv(mode, ".", "VOLVEX_").VOLVEX_BACKEND;
  return {
    plugins: [react()],
    build: { outDir: "dist", emptyOutDir: true },
    server: backend ? { proxy: { "/ws": { target: backend, ws: true } } } : {},
  };
});
