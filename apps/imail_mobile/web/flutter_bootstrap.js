{{flutter_js}}
{{flutter_build_config}}

// Keep rendering assets on the same origin as the mailbox.
const mailConfig = {canvasKitBaseUrl: new URL('canvaskit/', document.baseURI).href};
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
