FROM oven/bun:1.4.5-slim@sha256:b780593f3e10918cbdaec3d5a08d52224b9198069a65eb47812085c2ec007643 AS bun
FROM node:24.22.3-bookworm-slim@sha256:873f586f3794f52281bd039bf02c048a0be08fde619338f9941bad1eb6b34530 AS build
COPY --from=bun /usr/local/bin/bun /usr/local/bin/bun
WORKDIR /srv
COPY package.json bun.lock ./
RUN bun install --frozen-lockfile --ignore-scripts
COPY . .
ENV MIRROR_NODE_BUILD=1
RUN npm run build && test -f .output/server/index.mjs

FROM node:24.22.3-bookworm-slim@sha256:873f586f3794f52281bd039bf02c048a0be08fde619338f9941bad1eb6b34530
WORKDIR /srv
COPY --from=build /srv/.output .output
COPY deploy/gateway.mjs .
ENV NODE_ENV=production HOST=0.0.0.0 PORT=3100 MIRROR_CLOUD=1
USER node
HEALTHCHECK --interval=10s --timeout=4s --retries=4 CMD ["node","-e","fetch('http://127.0.0.1:3100/',{headers:{'x-mirror-gateway':process.env.MIRROR_GATEWAY_KEY}}).then(r=>process.exit(r.ok?0:1))"]
CMD ["node",".output/server/index.mjs"]
