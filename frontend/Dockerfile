# Phase 1 runs the Vite dev server for fast iteration; Phase 8 switches to a
# multi-stage build (build + nginx) for production-like serving.
FROM node:22-slim

WORKDIR /app

COPY package*.json ./
RUN npm install

COPY . .

EXPOSE 5173

CMD ["npm", "run", "dev", "--", "--host", "0.0.0.0", "--port", "5173"]
