// First launch (SPEC 2 Rules): ask for the server, trust the clinic CA, remember both.
const { invoke } = window.__TAURI__.core;
const $ = (id) => document.getElementById(id);

const MESSAGES = {
  server_required: 'أدخل عنوان الخادم · Enter the server address',
  server_invalid: 'العنوان غير صحيح · The address is not valid',
  server_unreachable: 'تعذر الوصول إلى الخادم · Cannot reach the server',
  ca_not_found: 'لم يتم العثور على شهادة العيادة على الخادم · The clinic certificate was not found on the server',
  ca_invalid: 'الشهادة غير صالحة · The certificate is not valid',
  ca_not_trusted: 'لم تتم إضافة الشهادة · The certificate was not added',
  unsupported_platform: 'هذا الإجراء غير متاح على هذا النظام · Not available on this system',
};

let server = '';
let pem = '';

function status(text, error = false) {
  $('status').textContent = text;
  $('status').className = error ? 'error' : '';
}

function busy(on) {
  for (const b of document.querySelectorAll('button')) b.disabled = on;
}

async function connect() {
  busy(true);
  status('جارٍ الاتصال… · Connecting…');
  try {
    server = $('server').value;
    if (await invoke('check_server', { server })) {
      await invoke('set_server', { server }); // already trusted: open the app
      return;
    }
    const ca = await invoke('fetch_ca', { server });
    pem = ca.pem;
    $('fingerprint').textContent = ca.fingerprint;
    $('step-server').hidden = true;
    $('step-ca').hidden = false;
    status('');
  } catch (e) {
    status(MESSAGES[e] ?? String(e), true);
  } finally {
    busy(false);
  }
}

async function trust() {
  busy(true);
  status('بانتظار تأكيد الجهاز… · Waiting for your computer to confirm…');
  try {
    await invoke('trust_ca', { pem });
    if (!(await invoke('check_server', { server }))) throw 'server_unreachable';
    await invoke('set_server', { server });
  } catch (e) {
    status(MESSAGES[e] ?? String(e), true);
    busy(false);
  }
}

$('connect').addEventListener('click', connect);
$('server').addEventListener('keydown', (e) => e.key === 'Enter' && connect());
$('trust').addEventListener('click', trust);
$('back').addEventListener('click', () => {
  $('step-ca').hidden = true;
  $('step-server').hidden = false;
  status('');
});
// A PC that is already set up opens the clinic system once its server answers. If the server is
// off or its address changed, stay here: keep trying, and let the address be corrected.
let retry = null;
async function reopen(saved) {
  try {
    if (await invoke('check_server', { server: saved })) {
      clearTimeout(retry);
      await invoke('set_server', { server: saved });
      return;
    }
  } catch {
    /* shown below */
  }
  status(
    `تعذر الوصول إلى الخادم ${saved.replace('https://', '')}. تأكد أن الخادم يعمل، أو صحّح العنوان. ستتم المحاولة مرة أخرى تلقائيًا. · ` +
      `Cannot reach the server ${saved.replace('https://', '')}. Check that it is on, or correct the address. Trying again automatically.`,
    true,
  );
  retry = setTimeout(() => reopen(saved), 10000);
}

invoke('get_config').then((c) => {
  if (!c.server) return;
  $('server').value = c.server.replace('https://', '');
  status('جارٍ الاتصال… · Connecting…');
  reopen(c.server);
});
$('server').addEventListener('input', () => clearTimeout(retry));
