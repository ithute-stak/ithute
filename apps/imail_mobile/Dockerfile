FROM ghcr.io/cirruslabs/flutter:3.32.8 AS build
WORKDIR /workspace/apps/imail_mobile
COPY products/office/frontend/ /workspace/products/office/frontend/
COPY shared/frontend/ /workspace/shared/frontend/
COPY products/imail/frontend/ /workspace/products/imail/frontend/
COPY products/imail/desktop/fast-start.js /workspace/products/imail/desktop/fast-start.js
COPY apps/imail_mobile/ ./
RUN flutter pub get && flutter build web --release --base-href /webmail/mobile/
FROM nginx:alpine
COPY --from=build /workspace/apps/imail_mobile/build/web /usr/share/nginx/html/webmail/mobile
COPY products/imail/frontend/integrated/version-assets.sh /tmp/version-assets.sh
# Source archives may be extracted with a restrictive umask. The nginx
# worker must be able to read the compiled public assets, including fonts.
# Precompress immutable build output once. Keep the originals for identity clients.
RUN cd /usr/share/nginx/html/webmail/mobile \
    && sed -i '/<!-- inline fast start -->/r fast-start.js' index.html \
    && find . -type f \( -name '*.js' -o -name '*.wasm' -o -name '*.ttf' -o -name '*.otf' \) -exec gzip -9 -k {} \; \
    && test -s main.dart.js.gz && test -s canvaskit/chromium/canvaskit.wasm.gz \
    && sh /tmp/version-assets.sh \
    && chmod -R a+rX .
COPY products/imail/frontend/integrated/nginx.conf /etc/nginx/conf.d/default.conf
EXPOSE 8080
