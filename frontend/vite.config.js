import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
// Proxy /api to FastAPI so cookies and Google OAuth stay same-origin.
export default defineConfig({ plugins: [react()], server: { port: 5173, proxy: { "/api": "http://localhost:8000" } } });
