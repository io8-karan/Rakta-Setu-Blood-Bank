(() => {
  document.head.insertAdjacentHTML('beforeend', `<style>
  #cbBtn{position:fixed;right:20px;bottom:20px;width:56px;height:56px;border-radius:50%;border:0;background:#b3121f;color:#fff;font-size:22px;cursor:pointer;z-index:900}
  #cbBox{position:fixed;right:20px;bottom:88px;width:min(360px,calc(100vw - 40px));height:min(480px,calc(100vh - 120px));display:flex;flex-direction:column;background:#fff;color:#222;border:1px solid #ddd;border-radius:12px;box-shadow:0 8px 30px #0003;z-index:900;overflow:hidden}
  #cbBox[hidden]{display:none}
  #cbHead{background:#b3121f;color:#fff;padding:12px 16px;font-weight:600}
  #cbLog{flex:1;overflow-y:auto;padding:12px;display:flex;flex-direction:column;gap:8px;font-size:14px}
  .cbMsg{padding:8px 12px;border-radius:10px;background:#f1f1f3;align-self:flex-start;max-width:85%;white-space:pre-wrap}
  .cbMsg.user{background:#fde3e5;align-self:flex-end}
  #cbRow{display:flex;gap:8px;padding:10px;border-top:1px solid #eee}
  #cbIn{flex:1;min-width:0;padding:8px;border:1px solid #ccc;border-radius:8px}
  #cbSend{border:0;border-radius:8px;background:#b3121f;color:#fff;padding:0 14px;cursor:pointer}</style>`);
  document.body.insertAdjacentHTML('beforeend', `
  <button id="cbBtn" aria-label="Open chatbot"><i class="fas fa-comments"></i></button>
  <div id="cbBox" hidden><div id="cbHead">Rakta Setu Sahayak</div><div id="cbLog" aria-live="polite"></div>
  <div id="cbRow"><input id="cbIn" maxlength="500" placeholder="Apna sawaal likhiye" aria-label="Your question"><button id="cbSend">Send</button></div></div>`);
  const $ = id => document.getElementById(id), history = [];
  let busy = false;
  function add(text, who) {
    const el = document.createElement('div');
    el.className = 'cbMsg ' + who;
    el.textContent = text;
    $('cbLog').appendChild(el);
    $('cbLog').scrollTop = $('cbLog').scrollHeight;
    return el;
  }
  add('Namaste! Website ya blood donation ke baare mein kisi bhi bhasha mein poochiye.', 'bot');
  async function send() {
    const text = $('cbIn').value.trim();
    if (!text || busy) return;
    busy = true;
    $('cbIn').value = '';
    add(text, 'user');
    history.push({ role: 'user', text });
    const wait = add('...', 'bot');
    try {
      const res = await fetch('/api/chat', { method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ messages: history.slice(-9) }) });
      const data = await res.json();
      wait.textContent = data.reply;
      if (data.ok) history.push({ role: 'bot', text: data.reply }); else history.pop();
    } catch (e) {
      wait.textContent = 'Server se connect nahi ho paya.';
      history.pop();
    }
    busy = false;
  }
  $('cbBtn').onclick = () => { $('cbBox').hidden = !$('cbBox').hidden; $('cbIn').focus(); };
  $('cbSend').onclick = send;
  $('cbIn').onkeydown = e => { if (e.key === 'Enter' && !e.isComposing) send(); };
})();
