
// Added by Reefora: puts a password into the browser's own password store after
// the user said so. Only a component of the browser may do this. Helium has the
// store, but took out the question whether to save.
{
    const call = (area, name, ...args) => new Promise((resolve, reject) => {
        chrome[area][name](...args, result => {
            const e = chrome.runtime.lastError;
            if ( e ) { reject(new Error(e.message)); } else { resolve(result); }
        });
    });
    const enabled = ( ) => new Promise(resolve => {
        chrome.privacy.services.passwordSavingEnabled.get({}, d => {
            void chrome.runtime.lastError;
            resolve(d?.value === true);
        });
    });
    const store = async ({ url, username, password }) => {
        const entry = { url, username, password, note: '', useAccountStore: false };
        try {
            await call('passwordsPrivate', 'addPassword', entry);
            return;
        } catch ( e ) {
            if ( /wasn't created/.test(e.message) ) { throw e; }
        }
        // There is one with this name already, so this is a new password.
        const { origin } = new URL(url);
        const list = await call('passwordsPrivate', 'getSavedPasswordList');
        const old = list.find(c => c.username === username &&
            c.affiliatedDomains?.some(d => URL.canParse(d.url) && new URL(d.url).origin === origin));
        if ( old === undefined ) { throw new Error('The password could not be saved'); }
        await call('passwordsPrivate', 'changeCredential', { ...old, password });
    };
    // The store only answers while its page is open.
    const save = async request => {
        const tab = await call('tabs', 'create', { url: 'chrome://password-manager/passwords', active: false });
        try {
            for ( let tries = 0; ; tries++ ) {
                try {
                    return await store(request);
                } catch ( e ) {
                    if ( tries === 40 || /wasn't created/.test(e.message) === false ) { throw e; }
                }
                await new Promise(r => setTimeout(r, 100));
            }
        } finally {
            await call('tabs', 'remove', tab.id).catch(( ) => { });
        }
    };
    // The bookmarks bar, for "Save this website".
    const BAR = '1';
    const bookmark = async ({ action, url, name }) => {
        const found = (await call('bookmarks', 'getChildren', BAR)).filter(b => b.url === url);
        if ( action === 'add' && found.length === 0 ) {
            await call('bookmarks', 'create', { parentId: BAR, title: name, url });
        }
        if ( action === 'remove' ) {
            for ( const { id } of found ) { await call('bookmarks', 'remove', id); }
        }
        return { ok: true, has: action === 'has' ? found.length !== 0 : action === 'add' };
    };
    chrome.runtime.onMessageExternal.addListener((message, sender, reply) => {
        if ( sender.id !== '@ASTRA_ID@' ) { return; }
        if ( message?.astra === 'bookmark' ) {
            bookmark(message).then(reply, e => reply({ ok: false, error: e.message }));
            return true;
        }
        if ( message?.astra === 'passwords-enabled' ) {
            enabled().then(on => reply({ ok: on }));
            return true;
        }
        if ( message?.astra === 'save-password' ) {
            save(message).then(( ) => reply({ ok: true }), e => reply({ ok: false, error: e.message }));
            return true;
        }
    });
}
