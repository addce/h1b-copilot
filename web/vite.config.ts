import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

export default defineConfig({
  plugins: [react()],
  // "npm run dev" serves the page on its own port and forwards API calls to "make api".
  server: { proxy: { "/api": "http://localhost:8000" } },
});
