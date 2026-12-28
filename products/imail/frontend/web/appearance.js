// Also used by the offline reader. Only read the appearance setting.
(() => {
  const system = window.matchMedia('(prefers-color-scheme: dark)');
  function apply() {
    let theme;
    try {
      theme = JSON.parse(localStorage.getItem('ithute-imail-preferences-v4'))?.theme;
    } catch { /* Fall back to the device setting. */ }
    const dark = theme === 'dark' || (!['light', 'ithute'].includes(theme) && system.matches);
    document.documentElement.dataset.theme = dark ? 'dark' : 'light';
  }
  system.addEventListener('change', apply);
  window.addEventListener('storage', apply);
  apply();
})();
