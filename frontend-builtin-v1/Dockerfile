# SPDX-License-Identifier: AGPL-3.0-only
ARG NODE_IMAGE=node:24-alpine
ARG FRONTEND_WEB_IMAGE=nginx:stable-alpine
FROM ${NODE_IMAGE} AS build
WORKDIR /work
COPY package.json package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY index.html vite.config.js ./
COPY src ./src
COPY public ./public
RUN npm run build

FROM ${FRONTEND_WEB_IMAGE}
COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /work/dist /usr/share/nginx/html
EXPOSE 8080
