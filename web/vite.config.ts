import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";

export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: {
    port: 5173,
    proxy: {
      "/api": {
        target: "http://127.0.0.1:8765",
        changeOrigin: true,
        ws: true,
      },
    },
  },
  build: {
    outDir: "dist",
    emptyOutDir: true,
    chunkSizeWarningLimit: 1200,
    rollupOptions: {
      output: {
        manualChunks(id) {
          const nid = id.replace(/\\/g, "/");
          if (!nid.includes("node_modules")) return undefined;
          if (nid.includes("node_modules/echarts") || nid.includes("node_modules/zrender")) {
            return "vendor-echarts";
          }
          if (nid.includes("node_modules/@tanstack")) {
            return "vendor-tanstack";
          }
          if (nid.includes("node_modules/lucide-react")) {
            return "vendor-icons";
          }
          if (
            nid.includes("node_modules/react/") ||
            nid.includes("node_modules/react-dom/") ||
            nid.includes("node_modules/react-router") ||
            nid.includes("node_modules/zustand")
          ) {
            return "vendor-react";
          }
          return undefined;
        },
      },
    },
  },
});
