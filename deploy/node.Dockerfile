# Builds either Next app from the monorepo root:  docker build -f deploy/node.Dockerfile --build-arg APP=web .
FROM node:22-slim AS build
ARG APP=web
WORKDIR /repo
COPY package.json package-lock.json ./
COPY packages ./packages
COPY apps ./apps
RUN npm ci
# API_URL is baked into the rewrite table at build time.
ARG API_URL=http://api:5000
# 1 skips the TypeScript check inside `next build` (saves memory and time on a small server; CI and `npm run typecheck` still check).
ARG SKIP_TYPECHECK=0
ENV API_URL=$API_URL NEXT_TELEMETRY_DISABLED=1 SKIP_TYPECHECK=$SKIP_TYPECHECK
RUN npm run build -w @crm/$APP

FROM node:22-slim
ARG APP=web
# The running server needs API_URL too, not just the build: server-rendered pages such as the shared society page
# (/s/<token>) call the API directly, and without it they try localhost:5000 inside this container and fail.
ARG API_URL=http://api:5000
ENV NODE_ENV=production NEXT_TELEMETRY_DISABLED=1 APP=$APP API_URL=$API_URL
WORKDIR /repo
COPY --from=build /repo /repo
RUN useradd --create-home --uid 10001 app && chown -R app:app /repo/apps/$APP/.next
USER app
CMD ["sh", "-c", "npm run start -w @crm/$APP"]
