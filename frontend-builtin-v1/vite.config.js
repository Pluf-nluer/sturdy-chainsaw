// Copyright (C) 2026 cxtra contributors.
// SPDX-License-Identifier: AGPL-3.0-only
import { defineConfig, loadEnv } from "vite";

export default defineConfig(({ mode }) => {
  const fileEnv = loadEnv(mode, process.cwd(), "");
  const env = { ...fileEnv, ...process.env };
  const target =
    process.env.FUZZY_PANCAKE_API_TARGET ||
    process.env.CXTRA_API_TARGET ||
    fileEnv.FUZZY_PANCAKE_API_TARGET ||
    fileEnv.CXTRA_API_TARGET ||
    "http://127.0.0.1:18481";
  const parsed = new URL(target);
  if (
    !["http:", "https:"].includes(parsed.protocol) ||
    parsed.username ||
    parsed.password
  ) {
    throw new Error(
      "FUZZY_PANCAKE_API_TARGET must be an HTTP API origin without credentials.",
    );
  }
  const proxy = Object.fromEntries(
    ["/graphql/", "/auth/csrf/", "/api/"].map((path) => [
      path,
      {
        target: parsed.origin,
        changeOrigin: true,
        // Preserve the browser Origin. Django must explicitly trust the frontend origin.
        // Cookie domains are local to this development proxy; credentials stay HttpOnly.
        cookieDomainRewrite: "",
      },
    ]),
  );
  const mediaOrigin = new URL(
    env.SALEOR_API_TARGET || "http://127.0.0.1:18472",
  );
  if (
    !["http:", "https:"].includes(mediaOrigin.protocol) ||
    mediaOrigin.username ||
    mediaOrigin.password
  ) {
    throw new Error(
      "SALEOR_API_TARGET must be an HTTP origin without credentials.",
    );
  }
  const staticMediaOrigin = new URL(
    env.SALEOR_MEDIA_TARGET || mediaOrigin.origin,
  );
  if (
    !["http:", "https:"].includes(staticMediaOrigin.protocol) ||
    staticMediaOrigin.username ||
    staticMediaOrigin.password
  ) {
    throw new Error(
      "SALEOR_MEDIA_TARGET must be an HTTP origin without credentials.",
    );
  }
  proxy["/saleor-media/"] = {
    target: staticMediaOrigin.origin,
    changeOrigin: true,
    // Nginx exposes /saleor-media/; upstream external media servers expose /media/.
    rewrite: (path) =>
      env.SALEOR_MEDIA_TARGET
        ? path
        : path.replace(/^\/saleor-media\//, "/media/"),
    headers: { cookie: "", authorization: "" },
  };
  proxy["/saleor-thumbnail/"] = {
    target: mediaOrigin.origin,
    changeOrigin: true,
    rewrite: (path) => path.replace(/^\/saleor-thumbnail\//, "/thumbnail/"),
    headers: { cookie: "", authorization: "" },
  };
  return {
    server: {
      port: Number(env.BUILTIN_FRONTEND_PORT || env.FRONTEND_DEV_PORT || 5173),
      strictPort: true,
      host: "127.0.0.1",
      allowedHosts: ["localhost"],
      cors: false,
      proxy,
      fs: { strict: true },
    },
    preview: {
      port: Number(env.BUILTIN_FRONTEND_PORT || env.FRONTEND_DEV_PORT || 5173),
      strictPort: true,
      proxy,
    },
    build: { sourcemap: false },
  };
});
