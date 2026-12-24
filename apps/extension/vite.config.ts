import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import path from "path";
import { fileURLToPath } from "url";
import tailwindcss from "tailwindcss";
import autoprefixer from "autoprefixer";

const __dirname = path.dirname(fileURLToPath(import.meta.url));

// https://vitejs.dev/config/
export default defineConfig({
  plugins: [
    react(),
  ],
  build: {
    target: "es2021",
    minify: "esbuild",
    copyPublicDir: true,
    // Multiple entry points
    rollupOptions: {
      input: {
        background: path.resolve(__dirname, "src/background/background.ts"),
        content: path.resolve(__dirname, "src/content/content.ts"),
        popup: path.resolve(__dirname, "src/popup/popup.tsx"),
        side_panel: path.resolve(__dirname, "src/side_panel/side_panel.tsx"),
      },
    },
  },
  // Optimize dependencies (don't bundle Chrome APIs)
  optimizeDeps: {
    exclude: ["chrome"],
  },
  // CSS configuration (Tailwind)
  css: {
    postcss: {
      plugins: [
        tailwindcss("./tailwind.config.cjs"),
        autoprefixer,
      ],
    },
  },
  // Server configuration (not used in prod, but for preview)
  server: {
    port: 5173,
    host: true,
  },
});
