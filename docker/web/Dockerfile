# SysML v2 Viewer frontend: production build with a pinned Node.js, served by an unprivileged nginx that also proxies
# /api to the backend service (one origin for the browser, no CORS). Build context: repository root.
FROM node:22.23.2-bookworm-slim@sha256:48e4b67d85f87bd551df43704e24d252f56cc5f8e9718841aace50f19948f0f9 AS build
WORKDIR /src/frontend
COPY frontend/package.json frontend/package-lock.json ./
# exactly the versions of the committed lock file
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

# 'docker compose run --rm frontend-tests': vitest + typecheck in the build environment
FROM build AS test
CMD ["sh", "-c", "npm test && npm run typecheck"]

FROM nginxinc/nginx-unprivileged:1.28.2-alpine@sha256:7377697a821c131a924a7105fafbe7414db4e9fcc77a6f08f776f33f141ec3f8 AS web
COPY docker/web/nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /src/frontend/dist/ /usr/share/nginx/html/
EXPOSE 8080
