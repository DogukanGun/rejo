# The signed-in app (Next.js standalone).
FROM node:24-slim AS build
WORKDIR /web
COPY web/package.json web/package-lock.json ./
RUN npm ci
COPY web ./
ENV NEXT_TELEMETRY_DISABLED=1 API_INTERNAL_URL=http://api:8000 AUTH_REQUIRED=true NEXT_PUBLIC_SITE_URL=https://investrejo.com
RUN npm run build

FROM node:24-slim
# Chromium renders the IC memo PDF on demand (app/theses/[id]/memo/pdf): one at a time, closed after each.
RUN apt-get update && apt-get install -y --no-install-recommends chromium fonts-dejavu-core \
 && rm -rf /var/lib/apt/lists/*
WORKDIR /app
ENV NODE_ENV=production NEXT_TELEMETRY_DISABLED=1 HOSTNAME=0.0.0.0 PORT=3000 CHROMIUM_PATH=/usr/bin/chromium
COPY --from=build /web/.next/standalone ./
COPY --from=build /web/.next/static ./.next/static
COPY --from=build /web/public ./public
USER node
CMD ["node", "server.js"]
