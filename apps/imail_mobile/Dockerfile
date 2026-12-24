FROM ghcr.io/cirruslabs/flutter:3.32.8 AS build
WORKDIR /app
COPY . .
RUN flutter pub get && flutter build web --release --base-href /webmail/mobile/
FROM nginx:alpine
COPY --from=build /app/build/web /usr/share/nginx/html/webmail/mobile
COPY version-assets.sh /tmp/version-assets.sh
# Source archives may be extracted with a restrictive umask. The nginx
# worker must be able to read the compiled public assets, including fonts.
# Precompress immutable build output once. Keep the originals for identity clients.
RUN cd /usr/share/nginx/html/webmail/mobile \
    && sed -i '/<!-- inline fast start -->/r fast-start.js' index.html \
    && find . -type f \( -name '*.js' -o -name '*.wasm' -o -name '*.ttf' -o -name '*.otf' \) -exec gzip -9 -k {} \; \
    && test -s main.dart.js.gz && test -s canvaskit/chromium/canvaskit.wasm.gz \
    && sh /tmp/version-assets.sh \
    && chmod -R a+rX .
COPY nginx.conf /etc/nginx/conf.d/default.conf
EXPOSE 8080
