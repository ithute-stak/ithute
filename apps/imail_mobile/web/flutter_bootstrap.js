{{flutter_js}}
{{flutter_build_config}}

// Keep rendering assets on the same origin as the mailbox.
_flutter.loader.load({
  config: {canvasKitBaseUrl: new URL('canvaskit/', document.baseURI).href},
});
