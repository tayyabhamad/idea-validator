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

FROM nginxinc/nginx-unprivileged:1.30.6-alpine3.24@sha256:f5116ed4606f3eb015dd4a8e28cb9b351476dc0ad4bc6e9f93b19cec130cdf03
COPY --chmod=0644 docker/nginx.conf /etc/nginx/conf.d/default.conf
COPY --chmod=0644 docker/security-headers.conf /etc/nginx/security-headers.conf
COPY --chmod=0755 docker/40-write-config.sh /docker-entrypoint.d/40-write-config.sh
COPY --from=build /app/dist /usr/share/nginx/html
# The base image already runs as the unprivileged nginx user. Stated by number so that
# Kubernetes can check runAsNonRoot. Everything written at run time goes to /tmp.
USER 101
EXPOSE 8080
# Probes: GET /health on port 8080 returns 200.
