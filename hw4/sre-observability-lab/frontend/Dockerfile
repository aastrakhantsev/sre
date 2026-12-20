FROM node:20-alpine AS build
WORKDIR /src
# Доверяем корпоративному CA, чтобы npm ci мог скачать пакеты
# (в корпоративной сети внешние TLS-сертификаты перехватываются прокси).
COPY corp-ca.crt /usr/local/share/ca-certificates/corp-ca.crt
ENV NODE_EXTRA_CA_CERTS=/usr/local/share/ca-certificates/corp-ca.crt
COPY package.json package-lock.json ./
RUN npm ci
COPY . .
RUN npm run build

FROM nginx:1.27-alpine
COPY --from=build /src/dist /usr/share/nginx/html
COPY nginx.conf /etc/nginx/conf.d/default.conf
EXPOSE 80