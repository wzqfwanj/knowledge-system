import { defineConfig } from "vite";
import vue from "@vitejs/plugin-vue";

export default defineConfig({
  plugins: [vue()],
  // 相对路径产物：站点既能部署在根路径，也能挂在 wkeeli.cn/know/ 这类子路径下
  base: "./",
  build: {
    assetsDir: "static",
  },
  server: {
    port: 5173,
    proxy: {
      "/api": "http://127.0.0.1:8340",
      "/uploads": "http://127.0.0.1:8340",
    },
  },
});
