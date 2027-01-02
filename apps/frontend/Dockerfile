FROM node:26-alpine AS deps
WORKDIR /app
COPY apps/frontend/package.json apps/frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund

# Materialize the host's compatibility links inside the isolated image.
FROM node:26-alpine AS source
WORKDIR /app
COPY apps/frontend/ ./
RUN rm -rf app/webmail public/webmail-sw.js fast-start.js install-start.cjs
COPY products/imail/desktop/app/webmail/ ./app/webmail/
COPY products/imail/desktop/public/webmail-sw.js ./public/
COPY products/imail/desktop/fast-start.js products/imail/desktop/install-start.cjs ./

FROM node:26-alpine AS dev
WORKDIR /app
ENV NODE_ENV=development
COPY --from=deps /app/node_modules ./node_modules
COPY --from=source /app/ ./
EXPOSE 3000
CMD ["npm", "run", "dev"]

FROM node:26-alpine AS builder
WORKDIR /app
ENV NODE_ENV=production
ARG NEXT_PUBLIC_API_URL=http://localhost:8006/api/v1
ENV NEXT_PUBLIC_API_URL=${NEXT_PUBLIC_API_URL}
COPY --from=deps /app/node_modules ./node_modules
COPY --from=source /app/ ./
RUN npm run build && node install-start.cjs

FROM node:26-alpine AS runner
WORKDIR /app
ENV NODE_ENV=production
ENV HOSTNAME=0.0.0.0
ENV PORT=3000
COPY --from=builder /app/.next/standalone ./
# Next created its standalone copy before the startup installer ran.
COPY --from=builder /app/.next/server/app/webmail.html ./.next/server/app/webmail.html
COPY --from=builder /app/.next/static ./.next/static
COPY --from=builder /app/public ./public
EXPOSE 3000
CMD ["node", "server.js"]
