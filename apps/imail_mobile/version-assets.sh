#!/bin/sh
# Run once in the nginx image, after Flutter compilation and compression.
set -eu
cd /usr/share/nginx/html/webmail/mobile
digest() {
  find "$@" -type f ! -name '*.gz' -exec sha256sum {} \; | LC_ALL=C sort | sha256sum | cut -c1-32
}
# Independent URLs keep the renderer warm when only application code changes.
engine=$(digest canvaskit)
app=$(digest main.dart.js)
assets=$(digest assets)
editor=$(digest imail-editor.js)
sed -i -e "s@IMAIL_ENGINE_ROOT@v/$engine/@g" \
       -e "s@IMAIL_APP_ROOT@v/$app/@g" \
       -e "s@IMAIL_ASSET_ROOT@v/$assets/@g" flutter_bootstrap.js
gzip -9 -kf flutter_bootstrap.js
boot=$(digest flutter_bootstrap.js)
for hash in "$engine" "$app" "$assets" "$editor" "$boot"; do mkdir -p "v/$hash"; done
cp -al canvaskit "v/$engine/"
cp -al assets "v/$assets/"
cp -al main.dart.js main.dart.js.gz "v/$app/"
cp -al imail-editor.js imail-editor.js.gz "v/$editor/"
cp -al flutter_bootstrap.js flutter_bootstrap.js.gz "v/$boot/"
sed -i -e "s@'flutter_bootstrap.js'@'v/$boot/flutter_bootstrap.js'@g" \
       -e "s@src=\"flutter_bootstrap.js\"@src=\"v/$boot/flutter_bootstrap.js\"@g" \
       -e "s@src=\"imail-editor.js\"@src=\"v/$editor/imail-editor.js\"@g" \
       -e "s@href=\"assets/assets/brand/@href=\"v/$assets/assets/assets/brand/@g" index.html
grep -q "v/$boot/flutter_bootstrap.js" index.html
grep -q "v/$app/" flutter_bootstrap.js
gzip -9 -kf index.html
