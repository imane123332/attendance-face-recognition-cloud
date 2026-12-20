FROM nginx:1.27-alpine
COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY index.html /usr/share/nginx/html/index.html
COPY --chmod=755 40-runtime-config.sh /docker-entrypoint.d/40-runtime-config.sh
EXPOSE 80
