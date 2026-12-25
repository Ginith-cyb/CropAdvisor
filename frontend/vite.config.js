import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import path from "node:path";
import { cropAdvisorSwPrecachePlugin } from "./scripts/swPrecache.js";

export default defineConfig({
  plugins: [react(), cropAdvisorSwPrecachePlugin(__dirname)],
  server: {
    port: 5173,
    strictPort: true,
    fs: {
      allow: [path.resolve(__dirname, "..")]
    }
  },
  resolve: {
    alias: {
      "@offline": path.resolve(__dirname, "../offline")
    }
  }
});
