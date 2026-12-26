"use strict";

const $ = (id) => document.getElementById(id);
const ask = (type, data = {}) => chrome.runtime.sendMessage({ type, ...data });

function show(id) {
  for (const s of ["ask", "off", "done"]) $(s).hidden = s !== id;
}

async function connected() {
  const r = await ask("status");
  const ok = !!(r.ok && r.result.connected && !r.result.browser);
  $("ok").hidden = !ok;
  $("browser").hidden = ok;
  return ok;
}

async function done() {
  show("done");
  $("done-title").focus();
  if (await connected()) return;
  const timer = setInterval(async () => {
    if (!document.hidden && (await connected())) clearInterval(timer);
  }, 4000);
}

$("yes").addEventListener("click", async () => {
  const sites = Object.fromEntries([...document.querySelectorAll("[data-site]")].map((c) => [c.dataset.site, c.checked]));
  await ask("agree", { settings: { sites, saveReplies: $("saveReplies").checked } });
  await done();
});
$("no").addEventListener("click", () => show("off"));

for (const b of document.querySelectorAll("[data-copy]")) {
  b.addEventListener("click", async () => {
    try {
      await navigator.clipboard.writeText($(b.dataset.copy).textContent);
      b.textContent = "Copied";
    } catch {
      b.textContent = "Select the text above to copy";
    }
  });
}

ask("getSettings").then((r) => {
  if (!r.ok) return;
  for (const c of document.querySelectorAll("[data-site]")) c.checked = !!r.result.settings.sites[c.dataset.site];
  $("saveReplies").checked = r.result.settings.saveReplies;
  if (r.result.agreed) done();
});
$("open-memory").addEventListener("click", () => ask("openInbox"));
$("bring").addEventListener("click", () => ask("openInbox", { bring: true }));
