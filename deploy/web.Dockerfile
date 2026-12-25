# NCCOM website (React build served by nginx) for Cloud Run. Build from the repository root:
#   docker build -f deploy/web.Dockerfile .
# At runtime set API_ORIGIN to the API service URL, e.g. https://nccom-api-xxxxx.a.run.app (no trailing slash).
# The browser calls /api on the website's own address and nginx forwards it to API_ORIGIN, exactly as in local use,
# so no API address is baked into the build and no CORS setting is needed.

FROM node:22-alpine AS build
WORKDIR /src
COPY package.json package-lock.json ./
RUN npm ci --no-audit --no-fund --loglevel=error
COPY index.html vite.config.js ./
COPY public/ public/
COPY scripts/ scripts/
COPY shared/ shared/
COPY src/ src/
# Build-time settings read by scripts/vite-config.mjs. VITE_API_URL blank = same-origin.
ENV FRONTEND_HOST=0.0.0.0 FRONTEND_PORT=8080 BACKEND_HOST=127.0.0.1 BACKEND_PORT=8000 VITE_API_URL=
RUN node scripts/vite.mjs build

FROM nginx:1.27-alpine
COPY deploy/nginx.conf.template /etc/nginx/templates/default.conf.template
COPY --from=build /src/dist /usr/share/nginx/html
# The nginx image fills ${PORT} and ${API_ORIGIN} in the template at start.
ENV PORT=8080
EXPOSE 8080
