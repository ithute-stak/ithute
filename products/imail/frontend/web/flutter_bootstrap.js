{{flutter_js}}
{{flutter_build_config}}

// Keep rendering assets on the same origin as the mailbox.
// A direct Flutter build still works without the nginx packaging step.
const root = path => new URL(path.startsWith('IMAIL_') ? './' : path, document.baseURI).href;
const mailConfig = {
  entryPointBaseUrl: root('IMAIL_APP_ROOT'),
  assetBase: root('IMAIL_ASSET_ROOT'),
  canvasKitBaseUrl: root('IMAIL_ENGINE_ROOT') + 'canvaskit/',
};
const reportStartupError = () => window.dispatchEvent(new Event('imail-load-error'));
_flutter.loader.load({
  onEntrypointLoaded: async (initializer) => {
    try {
      const engine = await initializer.initializeEngine(mailConfig);
      await window.imailHandoff?.();
      await engine.runApp();
    } catch (error) {
      reportStartupError();
      console.error(error);
    }
  },
  config: mailConfig,
}).catch(reportStartupError);
