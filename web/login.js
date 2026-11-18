
/* QG — login pela chave de acesso (plano B do Google). */
(function () {
  var BASE = document.currentScript.src.replace(/\/static\/login\.js.*$/, '');
  document.getElementById('keyForm').addEventListener('submit', async (ev) => {
    ev.preventDefault();
    const err = document.getElementById('err');
    err.hidden = true;
    const key = document.getElementById('key').value.trim();
    if (!key) return;
    const res = await fetch(BASE + '/auth/token', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ key })
    });
    const data = await res.json().catch(() => ({}));
    if (res.ok && data.ok) { location.href = BASE + '/'; return; }
    err.textContent = data.error || 'não deu — tenta de novo';
    err.hidden = false;
  });
})();
