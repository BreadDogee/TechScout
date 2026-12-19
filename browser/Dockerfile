FROM node:22-alpine
RUN apk add --no-cache chromium
WORKDIR /app
RUN npm install --no-audit --no-fund --save-exact playwright-core@1.49.1
COPY search.cjs .
USER node
CMD ["node", "search.cjs"]
