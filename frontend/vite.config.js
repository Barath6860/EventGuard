import { defineConfig } from "vite";

const proxy = {
    "/api/auth": {
        target: "http://127.0.0.1:8000",
        changeOrigin: false
    },

    "/api/lab": {
        target: "http://127.0.0.1:8000",
        changeOrigin: false,
        rewrite: path => path.replace(/^\/api/, "")
    },

    "/api/dashboard": {
        target: "http://127.0.0.1:8000",
        changeOrigin: false,
        rewrite: path => path.replace(/^\/api/, "")
    },

    "/api/events": {
        target: "http://127.0.0.1:8000",
        changeOrigin: false,
        rewrite: path => path.replace(/^\/api/, "")
    },

    "/api/metrics": {
        target: "http://127.0.0.1:8000",
        changeOrigin: false,
        rewrite: path => path.replace(/^\/api/, "")
    },

    "/api/alerts": {
        target: "http://127.0.0.1:8000",
        changeOrigin: false,
        rewrite: path => path.replace(/^\/api/, "")
    }
};

export default defineConfig({
    server: { proxy },
    preview: { proxy }
});