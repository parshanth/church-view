(() => {
  const button = document.getElementById('mobile-pair-button');
  if (!button) return;
  const dialog = document.createElement('dialog');
  dialog.className = 'mobile-pair-dialog';
  dialog.innerHTML = '<div class="mobile-pair-header"><h2>Connect your phone</h2><button type="button" aria-label="Close">×</button></div><p>Connect your phone and this computer to the same Wi-Fi, then scan this code.</p><div class="mobile-pair-code"></div><p class="mobile-pair-help" role="status"></p>';
  document.body.append(dialog);
  dialog.querySelector('button').onclick = () => dialog.close();
  button.onclick = async () => {
    const code = dialog.querySelector('.mobile-pair-code');
    const help = dialog.querySelector('.mobile-pair-help');
    code.replaceChildren();
    dialog.showModal();
    try {
      const url = await window.pywebview?.api?.mobile_pair_url();
      if (!url) throw Error('Phone connection is unavailable. Check that Wi-Fi is on, then restart Bethel View.');
      const qr = qrcode(0, 'M');
      qr.addData(url);
      qr.make();
      code.innerHTML = qr.createSvgTag(10, 40);
      help.textContent = 'If scanning fails, check the Windows Firewall prompt and allow Bethel View on private networks.';
    } catch (error) {
      help.textContent = error.message || 'Could not create the pairing code.';
    }
  };
})();
