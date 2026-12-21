"""Validate the built nginx image, encrypted storage and a fresh offline navigation."""
from playwright.sync_api import sync_playwright

with sync_playwright() as p:
    b=p.chromium.launch(channel='chrome')
    ctx=b.new_context()
    base='http://127.0.0.1:18080'
    src=ctx.new_page();src.goto(base+'/healthz')
    src.evaluate("""window.ch=new BroadcastChannel('imail-save-'+'a'.repeat(32)); ch.onmessage=()=>ch.postMessage(JSON.stringify({subject:'Invoice443',from:'Sender',date:'Today',text:'<b>PrivateMessage</b>'}))""")
    url=base+'/webmail/mobile/offline/index.html'
    a=ctx.new_page(); a.set_default_timeout(5500);a.on('pageerror',lambda msg:print('page error',msg));a.on('dialog',lambda d:d.accept())
    a.goto(url+'#'+'a'*32);a.wait_for_selector('#go:enabled')
    secret='test only passphrase 312'
    def unlock(pw):
        a.fill('#pass',pw);a.click('#go')
    a.fill('#confirm',secret);unlock(secret);a.wait_for_selector('details')
    raw=a.evaluate('JSON.stringify(localStorage)')
    assert all(x not in raw for x in ['PrivateMessage','Invoice443',secret,'Sender'])
    print('encrypted storage passed')
    a.close();ctx.set_offline(True)
    a=ctx.new_page();a.set_default_timeout(4500);a.on('dialog',lambda d:d.accept());a.goto(url);a.wait_for_selector('#pass')
    unlock('wrong passphrase');a.wait_for_selector('#error:not(:empty)');assert a.locator('article').count()==0
    unlock(secret);a.wait_for_selector('details');a.click('summary')
    assert a.inner_text('article')=='<b>PrivateMessage</b>' and a.locator('article b').count()==0
    print('offline reopen / wrong passphrase / literal HTML passed')
    a.fill('#search','nomatch');assert not a.locator('details').count()
    a.fill('#search','invoice');a.click('summary');a.click('details button');a.wait_for_selector('details',state='detached')
    a.click('#lock');unlock(secret);a.wait_for_selector('#opened');assert not a.locator('details').count()
    a.click('#clear');a.wait_for_function('localStorage.length === 0');print('search, removal, erase passed')
    b.close()
