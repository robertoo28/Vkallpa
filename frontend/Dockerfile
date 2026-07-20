FROM node:22-alpine AS build

WORKDIR /app

COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci

COPY frontend ./
RUN npm run build

FROM nginx:1.27-alpine

ENV BACKEND_SCHEME=https \
    BACKEND_HOST=backend.invalid \
    BACKEND_PORT=443 \
    NGINX_ENVSUBST_FILTER=BACKEND_

COPY frontend/nginx.conf /etc/nginx/templates/default.conf.template
COPY --from=build /app/dist /usr/share/nginx/html

EXPOSE 80
