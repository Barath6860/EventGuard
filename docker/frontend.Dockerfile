FROM node:24.13.0-bookworm-slim AS build

WORKDIR /app
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
ENV VITE_EVENTGUARD_RECEIVER_URL=http://receiver:8001/demo/receive
RUN npm run build

FROM nginxinc/nginx-unprivileged:1.28-alpine

COPY --from=build /app/dist /usr/share/nginx/html
COPY docker/nginx.conf.template /etc/nginx/eventguard.conf.template
COPY --chmod=0755 docker/start-nginx.sh /usr/local/bin/start-eventguard-nginx

ENTRYPOINT ["/usr/local/bin/start-eventguard-nginx"]
