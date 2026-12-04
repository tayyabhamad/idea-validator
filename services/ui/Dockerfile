# Build context is this directory: docker build -t idea-validator-ui services/ui
#
# The image holds no API address. At start-up docker/40-write-config.sh writes /config.js
# from the API_BASE_URL environment variable, so one image runs against any gateway.

FROM node:24.19.0-alpine3.24@sha256:d32cdf619f63fe0471182d08996dd516c6275bb5fd31ae06e55a570bd9e1ad43 AS build
WORKDIR /app
COPY package.json package-lock.json .npmrc ./
RUN npm ci --no-audit
COPY index.html tsconfig.json tsconfig.node.json vite.config.ts ./
COPY public ./public
COPY mock ./mock
COPY src ./src
# public/config.js is the development copy. It must not reach the image.
RUN npm run build && rm dist/config.js

# Official nginx image, pinned by digest. The nginx-unprivileged variant had no build with the
# 1.30.7 security fixes when this was written, so the official image is made unprivileged here:
# docker/nginx-main.conf drops the "user" directive and keeps the pid and temp files in /tmp.
FROM nginx:1.30.8-alpine3.24@sha256:8eb04fe3b385090e9aa02961f77398ad09b6bf33ab07f6669a5bb7acce22c0d3
# OS security updates published after the base image was built. The CI scan fails on CRITICAL.
RUN apk upgrade --no-cache
COPY --chmod=0644 docker/nginx-main.conf /etc/nginx/nginx.conf
COPY --chmod=0644 docker/nginx.conf /etc/nginx/conf.d/default.conf
COPY --chmod=0644 docker/security-headers.conf /etc/nginx/security-headers.conf
COPY --chmod=0755 docker/40-write-config.sh /docker-entrypoint.d/40-write-config.sh
COPY --from=build /app/dist /usr/share/nginx/html
# uid 101 is the image's nginx user. Stated by number so that Kubernetes can check
# runAsNonRoot. Everything written at run time goes to /tmp.
USER 101
EXPOSE 8080
# Probes: GET /health on port 8080 returns 200.
