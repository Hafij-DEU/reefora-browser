// SPDX-License-Identifier: GPL-3.0-only
// The start script puts a link from another program behind the "#".
const url = location.href.slice(location.href.indexOf("#") + 1);
if (/^https?:\/\//i.test(url)) chrome.runtime.sendMessage({ openLink: url });
const pick = url.match(/^pick=([\w-]+)$/)?.[1];
if (pick) chrome.runtime.sendMessage({ pickSpace: pick });
