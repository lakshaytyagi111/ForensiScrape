# The web pages, built once and served by nginx (Dockerfile.dev is for development only).
# Built from the top folder, so that the licences are included:  docker compose build
# What gets in is listed in frontend/Dockerfile.dockerignore
FROM node:22.24.0-alpine@sha256:83d923b3c7447fd998cbada9d918d67f64efc7375a104f4ce681f0e8cd496400 AS build
WORKDIR /app
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ .
RUN npm run build

# nginx without root, on port 8080
FROM nginxinc/nginx-unprivileged:1.30.6-alpine@sha256:f5116ed4606f3eb015dd4a8e28cb9b351476dc0ad4bc6e9f93b19cec130cdf03
# The image fills these into nginx.conf at the start. The second one adds NGINX_LOCAL_RESOLVERS, the name server of Docker
ENV BACKEND_URL=http://backend:5000 \
    NGINX_ENTRYPOINT_LOCAL_RESOLVERS=1 \
    TRUST_FORWARDED_FROM=127.0.0.1
COPY LICENSE NOTICE THIRD_PARTY_NOTICES /usr/share/licenses/forensiscrape/
COPY frontend/nginx.conf /etc/nginx/templates/default.conf.template
COPY --from=build /app/dist /usr/share/nginx/html
