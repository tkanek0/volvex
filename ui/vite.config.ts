import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// Built files are served by the Python server (src/volvex/server.py) from ui/dist.
export default defineConfig({
  plugins: [react()],
  build: { outDir: "dist", emptyOutDir: true },
});
