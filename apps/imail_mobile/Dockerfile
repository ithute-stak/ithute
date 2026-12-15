FROM ghcr.io/cirruslabs/flutter:3.32.8 AS build
WORKDIR /app
COPY . .
RUN flutter pub get && flutter build web --release --base-href /webmail/mobile/
FROM nginx:alpine
COPY --from=build /app/build/web /usr/share/nginx/html/webmail/mobile
COPY nginx.conf /etc/nginx/conf.d/default.conf
EXPOSE 8080
