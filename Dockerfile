FROM node:22-alpine AS build
WORKDIR /workspace
COPY package*.json ./
RUN npm install
COPY . .
RUN npm run build

FROM nginx:alpine
COPY --from=build /workspace/dist/atc-site/browser/ /usr/share/nginx/html/
COPY default.conf /etc/nginx/templates/default.conf.template
ENV API_UPSTREAM=http://api:8000 DNS_RESOLVER=127.0.0.11

EXPOSE 8080
