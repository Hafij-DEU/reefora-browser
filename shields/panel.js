
/******************************************************************************/

// Reefora's Shields panel. It uses uBlock Origin's engine through the same
// messages as the panel above, which is still there as the "expert view".

{
    const ASTRA = '@ASTRA_ID@';
    const $ = id => document.getElementById(id);
    const send = (what, details = {}) =>
        vAPI.messaging.send('popupPanel', { what, tabId: data.tabId, ...details });
    let data;

    const ask = async (cmd, details = {}) => {
        const reply = await chrome.runtime.sendMessage(ASTRA, { cmd, tabId: data.tabId, ...details });
        if ( reply?.ok === false ) { throw new Error(reply.error); }
        return reply;
    };
    const say = text => {
        $('astraMessage').textContent = text;
        $('astraMessage').hidden = text === '';
    };
    const reload = () => send('reloadTab', { url: data.rawURL });

    const show = fresh => {
        data = fresh;
        const web = /^https?:/.test(data.rawURL) && data.pageHostname !== '';
        const up = web && data.netFilteringSwitch !== false && data.isTrustedSite !== true;
        $('astraState').textContent = web === false
            ? 'Shields are not used here'
            : up ? 'Shields are up' : 'Shields are down';
        $('astraHost').textContent = web ? data.pageHostname : '';
        $('astraPower').checked = up;
        $('astraPower').disabled = web === false;
        $('astraBlocked').textContent = (data.pageCounts?.blocked.any ?? 0).toLocaleString();
        $('astraTotal').textContent = data.globalBlockedRequestCount.toLocaleString();
        $('astraHint').hidden = up === false;
        $('astraAdvanced').hidden = up === false;
        $('astraPage').hidden = $('astraSave').hidden = web === false;
        const rule = data.firewallRules['. * 3p-script'];
        $('astraMode').value = rule?.endsWith(' 1') ? 'aggressive' : 'standard';
        for ( const box of document.querySelectorAll('#astra [data-switch]') ) {
            box.checked = (data[box.dataset.state] === true) !== ('inverted' in box.dataset);
        }
        $('astraPick').disabled = data.canElementPicker !== true || data.userFiltersAreEnabled !== true;
        $('astraZap').disabled = data.canElementPicker !== true;
        const items = Object.entries(data.hostnameDict)
            .map(([ name, { counts } ]) => [ name, counts.blocked.any ])
            .filter(([ name, n ]) => name !== '*' && n > 0)
            .sort((a, b) => b[1] - a[1]);
        $('astraDomains').hidden = items.length === 0;
        $('astraDomains').querySelector('ul').replaceChildren(...items.map(([ name, n ]) => {
            const li = document.createElement('li');
            for ( const text of [ name, n.toLocaleString() ] ) {
                li.append(Object.assign(document.createElement('span'), { textContent: text }));
            }
            return li;
        }));
        $('astra').hidden = false;
        return web;
    };

    const refresh = async tabId => show(await vAPI.messaging.send('popupPanel', { what: 'getPopupData', tabId }));

    const showPage = async () => {
        const state = await ask('state');
        $('astraDark').checked = state.dark;
        $('astraDarkAll').checked = state.darkAll;
        $('astraApp').checked = state.app;
        $('astraNotify').checked = state.notify;
        $('astraAppRow').hidden = $('astraNotifyRow').hidden = state.secure !== true || state.helper !== true;
    };

    const showSaved = async () => {
        const saved = await ask('saved');
        $('astraSaveBookmarks').checked = saved.bookmarks;
        $('astraSaveStart').checked = saved.start;
    };

    const on = (id, type, action) => $(id).addEventListener(type, async ev => {
        say('');
        try {
            await action(ev.target);
        } catch (e) {
            say(`This did not work: ${e.message}`);
            showPage().catch(() => {});
        }
    });

    on('astraPower', 'change', async box => {
        await send('toggleTrustedStatus', { url: data.pageURL, scope: '', state: box.checked === false });
        await refresh(data.tabId);
        await reload();
    });
    on('astraMode', 'change', async list => {
        for ( const requestType of [ '3p-script', '3p-frame' ] ) {
            await send('toggleFirewallRule', {
                pageHostname: data.pageHostname,
                srcHostname: data.pageHostname,
                desHostname: '*',
                requestType,
                action: list.value === 'aggressive' ? 1 : 0,
                persist: true,
            });
        }
        await reload();
    });
    for ( const box of document.querySelectorAll('#astra [data-switch]') ) {
        box.addEventListener('change', async () => {
            await send('toggleHostnameSwitch', {
                name: box.dataset.switch,
                hostname: data.pageHostname,
                state: box.checked !== ('inverted' in box.dataset),
                persist: true,
            });
            await reload();
        });
    }
    on('astraPick', 'click', async () => {
        await send('launchElementPicker');
        vAPI.closePopup();
    });
    on('astraZap', 'click', async () => {
        await send('launchElementPicker', { zap: true });
        vAPI.closePopup();
    });
    on('astraLists', 'click', async () => {
        await send('gotoURL', { details: { url: 'dashboard.html#3p-filters.html', select: true, index: -1 } });
        vAPI.closePopup();
    });
    on('astraExpert', 'click', () => {
        document.body.classList.add('astraExpert');
        $('astra').hidden = true;
    });
    on('astraNotifications', 'click', async () => {
        await ask('notifications');
        vAPI.closePopup();
    });
    on('astraNews', 'click', async () => {
        await ask('whatsnew');
        vAPI.closePopup();
    });
    for ( const [ id, where, place ] of [
        [ 'astraSaveBookmarks', 'bookmarks', 'the bookmarks bar' ],
        [ 'astraSaveStart', 'start', 'the start page' ],
    ] ) {
        on(id, 'change', async box => {
            try {
                await ask('save', { where, on: box.checked });
            } catch (e) {
                box.checked = box.checked === false;
                throw e;
            }
            say(box.checked ? `Saved on ${place}.` : `Removed from ${place}.`);
        });
    }
    on('astraDark', 'change', async box => {
        await ask('dark', { on: box.checked });
    });
    on('astraDarkAll', 'change', async box => {
        await ask('dark', { all: box.checked });
        await showPage();
    });
    on('astraApp', 'change', async box => {
        const { name } = await ask('app', { on: box.checked });
        say(box.checked ? `${name} is in your app list now. It opens in its own window.` : 'The app is removed.');
    });
    on('astraNotify', 'change', async box => {
        await ask('notify', { on: box.checked });
        say(box.checked
            ? 'Now allow notifications on the page, and turn on background or push notifications in the website’s own settings.'
            : 'Notifications while Reefora is closed are off for this site.');
    });

    const tabId = parseInt(new URL(self.location.href).searchParams.get('tabId'), 10) || null;
    refresh(tabId).then(web => web && Promise.all([ showPage(), showSaved() ])).catch(e => say(e.message));
    const again = () => setTimeout(async () => {
        if ( $('astra').hidden === false && data ) {
            const changed = await send('hasPopupContentChanged', { contentLastModified: data.contentLastModified });
            if ( changed ) { await refresh(data.tabId); }
        }
        again();
    }, 1000);
    again();
}
