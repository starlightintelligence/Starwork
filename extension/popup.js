const statusBox = document.querySelector("pre"), actions = document.querySelector("section");
const port = chrome.runtime.connectNative("org.starlightapp.starwork");
let job, tab, approved, ended;
port.onDisconnect.addListener(() => {
  actions.hidden = true;
  if (!ended) statusBox.textContent = "Disconnected. Check Starwork and your extension ID.\n" + chrome.runtime.id;
});
port.onMessage.addListener(async msg => {
  if (msg.empty || msg.done) {
    ended = true;
    statusBox.textContent = msg.empty ? "No pending action." : "Result returned to Starwork.";
    return;
  }
  if (msg.ready) {
    try {
      if (!approved) return port.postMessage({status:"denied"});
      const [res] = await chrome.scripting.executeScript({target:{tabId:tab.id}, func:run, args:[job,tab.url]});
      port.postMessage(res.result || {status:"error"});
    } catch { port.postMessage({status:"error"}); }
    return;
  }
  job = msg;
  [tab] = await chrome.tabs.query({active:true,currentWindow:true});
  if (!/^https?:/.test(tab.url)) return;
  statusBox.textContent = new URL(tab.url).origin + "\n" + JSON.stringify([job.action,job.name,job.text]) +
    "\nAllow Starwork to interact with this page and return results to Starlight?";
  actions.hidden = false;
  actions.onclick = event => {
    if (!event.isTrusted || event.target.tagName !== "BUTTON") return;
    approved = event.target === actions.firstElementChild;
    actions.hidden = true;
    port.postMessage({key:job.key});
  };
});
port.postMessage({type:"next"});

async function run(job, url) {
  const label = e => (e.getAttribute("aria-label") || e.labels?.[0]?.innerText || e.placeholder || e.innerText || "").trim();
  const deadline = Date.now()+8000;
  do {
    if (location.href!==url || document.hidden || Date.now()>job.expires*1000) break;
    const nodes = [...document.querySelectorAll('button,a[href],input,textarea,select,[role=button]')]
      .filter(e=>e.getClientRects().length && !e.disabled && !["password","hidden","file"].includes(e.type)
        && !/password|one-time-code|cc-/.test(e.autocomplete||"") && label(e));
    if (job.action==="inspect") return {status:"ok",result:nodes.slice(0,100).map(e=>[e.tagName,label(e).slice(0,140)])};
    const hit = nodes.filter(e=>label(e)===job.name);
    if (hit.length===1) {
      const node = hit[0];
      if (job.action==="invoke") node.click();
      if (job.action==="fill") {
        if (!node.matches("input,textarea") || node.readOnly) break;
        node.value=job.text;
        node.dispatchEvent(new Event("input",{bubbles:true}));
        node.dispatchEvent(new Event("change",{bubbles:true}));
        if (node.value!==job.text) break;
      }
      return {status:"ok",result:[job.action,label(node),node.isConnected]};
    }
    if (job.action!=="wait") break;
    await new Promise(resolve=>setTimeout(resolve,250));
  } while (Date.now()<deadline);
  return {status:"error"};
}
