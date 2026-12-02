(() => {
  const input = document.getElementById('id_foto');
  if (!input) return;
  const el = name => document.getElementById('camera-' + name);
  const start = el('start'), capture = el('capture'), close = el('stop');
  const video = el('video'), preview = el('preview'), status = el('status');
  let stream = null, previewUrl = null, generation = 0;
  input.accept = 'image/jpeg,image/png,image/webp';
  function stop() {
    generation++;
    if (stream) stream.getTracks().forEach(t => t.stop());
    stream = null; video.srcObject = null; video.hidden = true;
    capture.hidden = close.hidden = true; start.disabled = false;
  }
  function showPreview(file) {
    if (previewUrl) URL.revokeObjectURL(previewUrl);
    previewUrl = file ? URL.createObjectURL(file) : null;
    preview.hidden = !file;
    if (file) preview.src = previewUrl; else preview.removeAttribute('src');
  }
  function selectFile(file) {
    if (!file) return;
    if (file.size > 5 * 1024 * 1024) { status.textContent = 'Escolha uma imagem de até 5 MB.'; return; }
    try {
      const transfer = new DataTransfer(); transfer.items.add(file); input.files = transfer.files;
      const clear = document.getElementById('foto-clear_id'); if (clear) clear.checked = false;
      showPreview(file); status.textContent = 'Foto selecionada. Clique em “Salvar registro” para gravar.';
    } catch { status.textContent = 'Use o campo Foto para selecionar uma imagem neste navegador.'; }
  }
  start.addEventListener('click', async () => {
    stop();
    if (!window.isSecureContext || !navigator.mediaDevices?.getUserMedia) {
      status.textContent = 'A câmera precisa de HTTPS ou localhost. Use a opção abaixo ou escolha uma imagem no campo Foto.';
      el('fallback').hidden = false; return;
    }
    const attempt = generation; start.disabled = true; close.hidden = false;
    status.textContent = 'Aguardando permissão para acessar a câmera…';
    try {
      const acquired = await navigator.mediaDevices.getUserMedia({video: {facingMode: 'user', width: {ideal: 1280}, height: {ideal: 960}}, audio: false});
      if (attempt !== generation) { acquired.getTracks().forEach(t => t.stop()); return; }
      stream = acquired; video.srcObject = stream; video.hidden = false; await video.play();
      if (attempt !== generation) return;
      capture.hidden = false; status.textContent = 'Enquadre o rosto e clique em “Capturar foto”.';
    } catch (error) {
      if (attempt !== generation) return;
      stop(); el('fallback').hidden = false;
      status.textContent = error.name === 'NotAllowedError' ? 'Acesso negado. Autorize a câmera no navegador ou selecione uma imagem.' : 'Não foi possível abrir a câmera. Verifique se está conectada e disponível ou selecione uma imagem.';
    }
  });
  capture.addEventListener('click', () => {
    if (!video.videoWidth || !video.videoHeight) { status.textContent = 'Aguarde a imagem da câmera e tente novamente.'; return; }
    const canvas = document.createElement('canvas');
    const scale = Math.min(1, 1200 / Math.max(video.videoWidth, video.videoHeight));
    canvas.width = Math.round(video.videoWidth * scale); canvas.height = Math.round(video.videoHeight * scale);
    canvas.getContext('2d').drawImage(video, 0, 0, canvas.width, canvas.height);
    const attempt = generation; capture.disabled = true;
    canvas.toBlob(blob => {
      capture.disabled = false; if (attempt !== generation) return;
      if (!blob) { status.textContent = 'Não foi possível capturar. Tente novamente.'; return; }
      selectFile(new File([blob], 'foto-membro.jpg', {type: 'image/jpeg'})); stop();
    }, 'image/jpeg', 0.9);
  });
  close.addEventListener('click', () => { stop(); status.textContent = 'Câmera fechada.'; });
  input.addEventListener('change', () => { stop(); showPreview(input.files[0]); status.textContent = input.files.length ? 'Imagem selecionada. Clique em “Salvar registro” para gravar.' : ''; });
  el('native').addEventListener('change', event => { stop(); selectFile(event.target.files[0]); });
  document.getElementById('foto-clear_id')?.addEventListener('change', event => {
    if (event.target.checked) { input.value = ''; showPreview(null); status.textContent = 'A foto será removida ao salvar.'; }
  });
  input.form.addEventListener('submit', stop);
  window.addEventListener('pagehide', () => { stop(); if (previewUrl) URL.revokeObjectURL(previewUrl); });
})();
