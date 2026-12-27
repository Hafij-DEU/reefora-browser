// SPDX-License-Identifier: GPL-3.0-only
// What the start page begins with. For newtab.js and worker.js.

const DEFAULTS = {
  engine: "browser",
  picture: "ember",
  often: true,
  hidden: [],
  sites: [
    { name: "YouTube", url: "https://www.youtube.com/" },
    { name: "WhatsApp", url: "https://web.whatsapp.com/" },
    { name: "Gmail", url: "https://mail.google.com/" },
    { name: "GitHub", url: "https://github.com/" },
    { name: "Wikipedia", url: "https://www.wikipedia.org/" },
  ],
};

// Name, icon, address. Without an address, the engine of the address bar is used.
const ENGINES = {
  browser: ["Same as the address bar", "icons/48.png"],
  google: ["Google", "engines/google.png", "https://www.google.com/search?hl=en&q="],
  duckduckgo: ["DuckDuckGo", "engines/duckduckgo.png", "https://duckduckgo.com/?q=%s&kad=en_US"],
  brave: ["Brave Search", "engines/brave.png", "https://search.brave.com/search?q="],
  bing: ["Bing", "engines/bing.png", "https://www.bing.com/search?setlang=en&q="],
  startpage: ["Startpage", "engines/startpage.png", "https://www.startpage.com/do/search?language=english&q="],
  ecosia: ["Ecosia", "engines/ecosia.png", "https://www.ecosia.org/search?q="],
  youtube: ["YouTube", "engines/youtube.svg", "https://www.youtube.com/results?hl=en&search_query="],
  wikipedia: ["Wikipedia", "engines/wikipedia.svg", "https://en.wikipedia.org/w/index.php?search="],
};
const PICTURES = ["ember", "aurora", "dusk", "plain"];

/** The browser asks once whether private tabs may be taken out of the history.
 * Only right after a click. */
async function allowHistory(again = false) {
  const history = { permissions: ["history"] };
  if (localStorage.historyAsked && !again) return chrome.permissions.contains(history);
  localStorage.historyAsked = "1";
  return chrome.permissions.request(history).catch(() => false);
}
