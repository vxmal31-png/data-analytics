import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
  },
  build: {
    rollupOptions: {
      output: {
        manualChunks(id) {
          const path = id.replace(/\\/g, "/");
          if (/\/node_modules\/(recharts|d3-[^/]+|victory-vendor)\//.test(path)) return "charts";
          if (/\/node_modules\/(react|react-dom|scheduler)\//.test(path)) return "react-vendor";
        },
      },
    },
  },
});
