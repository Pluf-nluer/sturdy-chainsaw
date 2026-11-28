// Copyright (C) 2026 rango-udi. SPDX-License-Identifier: AGPL-3.0-only
import { defineConfig, loadEnv } from "vite";
import { fileURLToPath } from "node:url";
export default defineConfig(({ mode }) => {
  const env = { ...loadEnv(mode, process.cwd(), ""), ...process.env };
  const api = new URL(env.FUZCAKE_API_TARGET || "http://127.0.0.1:18471");
  if (
    !["http:", "https:"].includes(api.protocol) ||
    api.username ||
    api.password ||
    api.pathname !== "/" ||
    api.search ||
    api.hash
  )
    throw new Error(
      "FUZCAKE_API_TARGET must be an HTTP origin without credentials or a path.",
    );
  const proxy = {
    "/api/": {
      target: api.origin,
      changeOrigin: true,
      cookieDomainRewrite: "",
    },
  };
  for (const path of ["/auth/", "/graphql/"])
    proxy[path] = { ...proxy["/api/"] };
  const saleor = new URL(env.FUZCAKE_SALEOR_TARGET || "http://127.0.0.1:18472");
  const media = new URL(env.FUZCAKE_MEDIA_TARGET || saleor.origin);
  for (const origin of [saleor, media]) {
    if (
      !["http:", "https:"].includes(origin.protocol) ||
      origin.username ||
      origin.password ||
      origin.pathname !== "/" ||
      origin.search ||
      origin.hash
    )
      throw new Error(
        "Media targets must be HTTP origins without credentials or a path.",
      );
  }
  proxy["/saleor-media/"] = {
    target: media.origin,
    changeOrigin: true,
    rewrite: (path) =>
      env.FUZCAKE_MEDIA_TARGET
        ? path
        : path.replace(/^\/saleor-media\//, "/media/"),
    headers: { cookie: "", authorization: "" },
  };
  proxy["/saleor-thumbnail/"] = {
    target: saleor.origin,
    changeOrigin: true,
    rewrite: (path) => path.replace(/^\/saleor-thumbnail\//, "/thumbnail/"),
    headers: { cookie: "", authorization: "" },
  };
  return {
    server: {
      host: "0.0.0.0",
      port: 5175,
      strictPort: true,
      allowedHosts: ["localhost"],
      proxy,
      fs: {
        strict: true,
        allow: [
          fileURLToPath(new URL(".", import.meta.url)),
          fileURLToPath(new URL("../fuzcake-data/assets", import.meta.url)),
        ],
      },
    },
    preview: { host: "0.0.0.0", port: 5175, strictPort: true, proxy },
    build: { sourcemap: false },
    test: { include: ["tests/*.test.{js,jsx}"], globals: false },
  };
});
