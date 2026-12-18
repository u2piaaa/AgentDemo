import react from "@vitejs/plugin-react";
import { defineConfig, normalizePath } from "vite";

// Resolve the whole visitor graph (including the icons) in a separate build.
// The owner app and its plugins keep their own React runtime.
export default defineConfig({
  resolve: { alias: { "react-dom": "preact/compat", react: "preact/compat" } },
  plugins: [
    react(),
    {
      name: "verify-visitor-entry",
      generateBundle(_, bundle) {
        for (const output of Object.values(bundle)) {
          if (output.type !== "chunk") continue;
          // The gateway serves only files explicitly linked from guest.html.
          if (output.dynamicImports.length) this.error("Visitor scripts must load with guest.html");
          for (const id of Object.keys(output.modules).map(normalizePath)) {
            if (/\/node_modules\/(react|react-dom|scheduler)\//.test(id)) {
              this.error("The visitor entry must not bundle a second renderer");
            }
          }
        }
      },
    },
  ],
  build: {
    emptyOutDir: false,
    copyPublicDir: false,
    rolldownOptions: { input: { guest: "guest.html" } },
  },
});
