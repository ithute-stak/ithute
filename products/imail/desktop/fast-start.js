// No dependencies. Both Docker builds inline this file before loading the client.
(() => {
  const pc = !document.getElementById('startup');
  const base = '/api/v1/webmail/';
  const externalView = !pc && new URLSearchParams(location.search).get('external') === '1';
  const request = (path, body) => fetch(base + path, {
    cache: 'no-store', mode: 'same-origin', redirect: 'error',
    priority: 'high', credentials: 'same-origin',
    ...(AbortSignal.timeout ? {signal: AbortSignal.timeout(body ? 30000 : 5000)} : {}),
    ...(body ? {method: 'POST', headers: {'Content-Type':'application/json'},
      body: JSON.stringify(body)} : {})
  });

  function mount(host) {
    const root = host.attachShadow({mode:'open'});
    root.innerHTML = `
      <style>
        :host{color-scheme:light dark}
        dialog{position:fixed;inset:0;width:100%;height:100%;max-width:none;max-height:none;
          margin:0;padding:0;border:none;background:#f2f8f5;color:#12372a;font:16px/1.45 system-ui,sans-serif}
        dialog[open]{display:grid;place-items:center}
        section{background:white;width:min(440px,94vw);box-sizing:border-box;padding:clamp(18px,5vw,36px);
          border-radius:24px;border-top:4px solid #cca74e;box-shadow:0 16px 60px #12372a12;margin:14px auto}
        h1{margin:0;font-size:28px;letter-spacing:-1px} h1 span{color:#ba8a24}
        p{margin:10px 0;font-size:14px;overflow-wrap:anywhere}
        input,button{font:inherit;border:1px solid #96b5a7;border-radius:12px;padding:12px}
        input:not([type=checkbox]),button{width:100%;box-sizing:border-box;margin:6px 0 14px}
        label,small{font-size:14px} button{background:#095639;color:white;font-weight:650;cursor:pointer}
        button:disabled{opacity:.6} a{color:inherit} details{padding:12px 0;border-bottom:1px solid #93b09e60;overflow-wrap:anywhere}
        summary{cursor:pointer} strong,small{display:block} summary strong{font-weight:500}
        summary.unread strong{font-weight:750} summary.unread small::before{content:"● ";color:#c39734}
        @media(prefers-color-scheme:dark){dialog{background:#0c1914;color:#edfaf1}section{background:#172c23}button{background:#93e1bb;color:#103727}}
      </style>
      <dialog aria-label="iMail"><section>
        <h1><span>i</span>Mail</h1>
        <p role="status">Opening your mailbox…</p>
        <form hidden method="post">
          <label>Email address<input type="email" required autocomplete="username"></label>
          <label>Mailbox password<input type="password" required autocomplete="current-password"></label>
          <label hidden><input type="checkbox"> Remember me on this device</label>
          <button>Sign in</button>
        </form>
        <div></div>
        <small>Loading the full workspace…</small>
        <p hidden><a href="#">Continue in full view</a></p>
      </section></dialog>`;
    const get = s => root.querySelector(s);
    const dialog = get('dialog'), form = get('form'), status = get('p'), rows = get('div');
    const [address, password, remember, submit] = form.elements;
    remember.parentElement.hidden = pc;
    dialog.oncancel = e => e.preventDefault();
    dialog.showModal();
    let busy = false, released = false, resume;
    const gate = new Promise(resolve => { resume = resolve; });
    function release() {
      released = true;
      form.hidden = true;
      if (status.textContent === 'Welcome back') status.textContent = 'Opening sign-in…';
      password.value = '';
      get('a').parentElement.hidden = true;
      resume();
    }
    // Never replace a partially filled form or race the app's session check.
    window.imailHandoff = () => {
      if (!busy && !address.value && !password.value && !form.contains(root.activeElement)) release();
      else get('a').parentElement.hidden = busy;
      return gate;
    };
    get('a').onclick = event => {
      event.preventDefault();
      if (!busy) release();
    };
    function close() {
      if (!dialog.open) return;
      release();
      dialog.close();
      root.replaceChildren();
      window.removeEventListener('popstate', close);
      delete window.imailHandoff;
      window.removeEventListener('imail-ready', close);
      window.removeEventListener('imail-load-error', close);
      window.removeEventListener('pagehide', close);
    }
    window.addEventListener('imail-ready', close);
    // A missing client signal must never leave an invisible modal blocking the app.
    window.addEventListener('imail-mounted', () => setTimeout(close, 12000), {once:true});
    window.addEventListener('imail-load-error', close);
    window.addEventListener('pagehide', close);
    if (pc) window.addEventListener('popstate', close, {once:true});
    setTimeout(() => {
      if (dialog.open && !busy) {
        get('section > small').textContent = 'The full workspace is taking longer to load.';
        if (!pc && !rows.childElementCount && form.hidden && !released) close();
        else {
          const link = document.createElement('a');
          link.href = pc ? '/webmail/mobile/' : '/webmail';
          link.textContent = pc ? 'Open mobile webmail' : 'Open standard webmail';
          if (pc || !/Android|iPhone|iPad|iPod|Mobile|Tablet/i.test(navigator.userAgent)) get('section').append(link);
        }
      }
    }, 12000);

    async function preview() {
      const response = await request((externalView ? 'external/' : '') + 'messages?folder=INBOX&limit=5&offset=0');
      if (!dialog.open) return;
      if (response.status === 401) {
        if (!released) {
          status.textContent = 'Welcome back';
          form.hidden = false;
        }
        return;
      }
      if (!response.ok) throw Error('Inbox unavailable');
      const data = await response.json();
      if (!dialog.open || !data.address || !Array.isArray(data.items)) return;
      if (!pc) host.setAttribute("data-inbox-available", "");
      status.textContent = data.address + (data.items.length ? ' · Latest inbox messages' : ' · Inbox empty');
      for (const item of data.items) {
        const detail = document.createElement('details');
        const summary = document.createElement('summary');
        if (!item.seen) summary.className = 'unread';
        const sender = document.createElement('small'), title = document.createElement('strong');
        sender.textContent = item.from || 'Unknown sender';
        title.textContent = item.subject || '(No subject)';
        summary.append(sender, title);
        const snippet = document.createElement('p');
        snippet.textContent = item.snippet || 'Open in the full workspace to read more.';
        detail.append(summary, snippet);
        rows.append(detail);
      }
    }
    form.onsubmit = async event => {
      event.preventDefault();
      if (busy || released) return;
      busy = submit.disabled = true;
      get('a').parentElement.hidden = true;
      const credentials = {address:address.value.trim().toLowerCase(),password:password.value};
      password.value = '';
      status.textContent = 'Signing in…';
      try {
        status.textContent = 'Finding secure mail settings…';
        const external = await request('external/auto-session', credentials);
        if (external.status === 200) return location.replace('/webmail/mobile/?external=1');
        if (external.headers.get('X-iMail-Setup') === 'manual') {
          try { sessionStorage.setItem('imail.setup.address', credentials.address); } catch {}
          return location.assign('/webmail/external#' + (external.status === 401 ? 'password' : 'manual'));
        }
        if (external.status === 429) {
          status.textContent = 'Too many attempts. Please wait before signing in again.';
          return;
        }
        if (external.status !== 204) throw Error('Sign-in unavailable');
        const response = await request('session', pc ? credentials : {...credentials, remember_me:remember.checked});
        if (!response.ok) throw Error('Sign-in failed');
        if (externalView) return location.replace('/webmail/mobile/');
        release();
        status.textContent = 'Opening your mailbox…';
        void preview().catch(() => {});
      } catch {
        status.textContent = 'Couldn’t sign in. Check your details and connection.';
        get('a').parentElement.hidden = false;
      } finally {
        busy = submit.disabled = false;
      }
    };
    preview().catch(() => setTimeout(() => {
      if (dialog.open && !busy && !released) void preview().catch(() => close());
    }, 350));
  }
  function start() {
    const host = document.getElementById('imail-fast');
    if (host) mount(host);
    return !!host;
  }
  if (!start()) {
    const observer = new MutationObserver(() => { if (start()) observer.disconnect(); });
    observer.observe(document, {childList:true, subtree:true});
  }
})();
