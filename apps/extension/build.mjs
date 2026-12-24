/**
 * Production build for AI JobPilot Pro Chrome Extension.
 *
 * Each entry point is built separately so every output file is self-contained.
 * Chrome content scripts are classic scripts and cannot contain ES import
 * statements, so shared chunks must not be emitted.
 */
import { build } from "vite";
import react from "@vitejs/plugin-react";
import fs from "fs";
import path from "path";
import { fileURLToPath } from "url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const distDir = path.resolve(__dirname, "dist");

// Replace the transitive `setimmediate` polyfill (docx/jszip/mammoth) with a
// safe setTimeout shim so no `new Function` dynamic-code sink ships in any
// bundle. This satisfies the security invariant without weakening tests.
const safeSetImmediate = path.resolve(__dirname, "src/lib/safe-setimmediate.js");

// Some dependencies (jszip, xml-js) inline the setimmediate polyfill rather
// than importing the package, so a resolve.alias alone cannot remove the eval
// sink. This transform rewrites `new Function(""+cb)` to a safe fallback in
// every module source at build time. Normal (function) callbacks are preserved.
const stripDynamicCode = () => ({
  name: "strip-dynamic-code",
  enforce: "pre",
  transform(code, id) {
    if (!/\.(js|mjs|cjs|ts|tsx)$/.test(id)) return null;
    if (!/new\s+Function\s*\(\s*["']{2}\s*\+/.test(code)) return null;
    const out = code.replace(
      /new\s+Function\s*\(\s*["']{2}\s*\+\s*([A-Za-z_$][\w$]*)\s*\)/g,
      "(typeof $1 === 'function' ? $1 : function(){ throw new Error('Dynamic code execution is disabled'); })"
    );
    return { code: out, map: null };
  },
});

const entries = {
  background: "src/background/background.ts",
  content: "src/content/content.ts",
  popup: "src/popup/popup.tsx",
  side_panel: "src/side_panel/side_panel.tsx",
  "ai-settings": "src/ai-settings/ai-settings.tsx",
  dashboard: "src/dashboard/dashboard.tsx",
};

// Clean once so stale/development artifacts never ship.
fs.rmSync(distDir, { recursive: true, force: true });
fs.mkdirSync(distDir, { recursive: true });

const names = Object.keys(entries);
for (let i = 0; i < names.length; i++) {
  const name = names[i];
  await build({
    configFile: false,
    root: __dirname,
    logLevel: "warn",
    plugins: [react(), stripDynamicCode()],
    resolve: {
      alias: [
        { find: /^setimmediate$/, replacement: safeSetImmediate },
        { find: /^setimmediate\/setImmediate\.js$/, replacement: safeSetImmediate },
      ],
    },
    build: {
      outDir: "dist",
      emptyOutDir: false,
      target: "es2021",
      minify: "esbuild",
      sourcemap: false,
      copyPublicDir: i === 0, // copy manifest/HTML/icons from public/ once
      rollupOptions: {
        input: path.resolve(__dirname, entries[name]),
        output: {
          entryFileNames: `${name}.js`,
          // No shared chunks: force every dependency into the single entry file.
          codeSplitting: false,
          chunkFileNames: `${name}-[hash].js`,
          assetFileNames: "[name][extname]",
        },
      },
    },
  });
  console.log(`Built ${name}.js`);
}

// Vite's public-directory copy can be skipped by repeated configFile:false builds.
// Copy the manifest and HTML entry pages explicitly after all bundle builds.
fs.cpSync(path.resolve(__dirname, "public"), distDir, { recursive: true, force: true });

const manifestPath = path.join(distDir, "manifest.json");
if (!fs.existsSync(manifestPath)) throw new Error("Production manifest.json was not copied to dist/");
const manifest = JSON.parse(fs.readFileSync(manifestPath, "utf8"));
const requiredPaths = [
  "background.js",
  "content.js",
  "popup.js",
  "side_panel.js",
  "ai-settings.js",
  "dashboard.js",
  manifest.background?.service_worker,
  manifest.action?.default_popup,
  manifest.side_panel?.default_path,
  ...(manifest.content_scripts || []).flatMap((item) => item.js || []),
].filter(Boolean);
for (const relativePath of new Set(requiredPaths)) {
  if (!fs.existsSync(path.join(distDir, relativePath))) {
    throw new Error(`Required MV3 extension asset missing from dist/: ${relativePath}`);
  }
}

// Development-only HTML stubs inherited from public/ are not part of the MV3 extension.
for (const stale of ["background.html", "content.html"]) {
  const stalePath = path.join(distDir, stale);
  if (fs.existsSync(stalePath)) fs.unlinkSync(stalePath);
}

console.log("Production build complete: dist/");
