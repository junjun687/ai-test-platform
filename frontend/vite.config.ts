import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

const devApiProxyTarget = process.env.VITE_DEV_API_PROXY_TARGET ?? "http://127.0.0.1:8000";

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: {
      "/api": devApiProxyTarget,
      "/healthz": devApiProxyTarget,
      "/readyz": devApiProxyTarget
    }
  }
});
