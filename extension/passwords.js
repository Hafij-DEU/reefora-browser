// SPDX-License-Identifier: GPL-3.0-only
// Notices a sign-in and asks whether to save the password. The password goes to
// Reefora's background script only, which keeps it in memory until the answer.
{
  const send = message => chrome.runtime.sendMessage({ password: message }).catch(() => {});
  const seen = e => e.getClientRects().length > 0 && getComputedStyle(e).visibility !== "hidden";
  const isField = (e, types) => e instanceof HTMLInputElement && types.includes(e.type);
  const NAMES = ["text", "email", "tel"];
  let typed = null;

  function nameFor(field) {
    const all = [...(field.form ?? field.getRootNode()).querySelectorAll("input")];
    const names = all.filter(e => (NAMES.includes(e.type) || /username/.test(e.autocomplete)) && e.value && !/one-time-code/.test(e.autocomplete));
    const before = names.filter(e => e.compareDocumentPosition(field) & Node.DOCUMENT_POSITION_FOLLOWING);
    return (names.find(e => /username/.test(e.autocomplete)) ?? before.at(-1))?.value.trim() ?? "";
  }

  function report() {
    if (!typed?.value) return;
    const fields = [...(typed.form ?? typed.getRootNode()).querySelectorAll("input[type=password]")].filter(e => e.value);
    const fresh = fields.find(e => /new-password/.test(e.autocomplete));
    const twice = fields.length > 1 && fields.at(-1).value === fields.at(-2).value ? fields.at(-1) : null;
    const field = fresh ?? twice ?? typed;
    // Filled in by the browser, so it is saved already.
    if (field.matches(":autofill")) return;
    send({ do: "seen", username: nameFor(field), password: field.value });
  }

  addEventListener("input", e => {
    const field = e.composedPath()[0];
    if (e.isTrusted && isField(field, ["password"])) typed = field;
  }, true);
  addEventListener("change", e => {
    const field = e.composedPath()[0];
    // Some websites ask for the name on a page of its own.
    if (e.isTrusted && isField(field, NAMES) && (field.type === "email" || /username|email/.test(field.autocomplete)) && field.value) {
      send({ do: "name", username: field.value.trim() });
    }
  }, true);
  addEventListener("submit", report, true);
  addEventListener("keydown", e => e.isTrusted && e.key === "Enter" && report(), true);
  addEventListener("click", e => {
    if (e.isTrusted && e.composedPath().some(n => n instanceof Element && n.matches("button, input[type=submit], input[type=button], [role=button], a"))) report();
  }, true);

  function ask({ username, host }) {
    astraCard("Save password?", `${username ? `${username} on ` : ""}${host}. It stays on this computer.`, [
      ["Never here", "apart", card => (send({ do: "never" }), card.close())],
      ["Not now", "", card => (send({ do: "forget" }), card.close())],
      ["Save", "main", async card => {
        card.say("Save password?", "Saving…");
        const reply = await send({ do: "save" });
        if (reply?.ok) card.say("Password saved", "Reefora fills it in next time.", 2200);
        else card.say("Not saved", reply?.error ?? "Sign in again to try once more.", 6000);
      }],
    ]);
  }

  chrome.runtime.onMessage.addListener((message, _sender, reply) => {
    if (message?.passwordFieldVisible) reply([...document.querySelectorAll("input[type=password]")].some(seen));
    if (message?.askToSave) ask(message.askToSave);
  });
}
