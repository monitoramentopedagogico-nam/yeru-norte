(() => {
  const caixa = document.querySelector('[data-camera-input]');
  if (!caixa) return;
  const input = document.getElementById(caixa.dataset.cameraInput);
  if (!input) return;
  const comprovante = caixa.dataset.cameraAlvo === 'comprovante';
  const patrimonio = caixa.dataset.cameraKind === 'patrimonio';
  const campo = comprovante ? 'Comprovante' : patrimonio ? 'Foto do bem' : 'Foto';
  const el = name => caixa.querySelector('#camera-' + name);
  const start = el('start'), capture = el('capture'), close = el('stop');
  const video = el('video'), preview = el('preview'), status = el('status');
  let stream = null, previewUrl = null, generation = 0;
  if (!comprovante) input.accept = 'image/jpeg,image/png,image/webp';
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
  function atualizarSelecao() {
    const file = input.files[0];
    const imagem = file && file.type.startsWith('image/');
    showPreview(imagem ? file : null);
    const mensagem = comprovante ? 'Comprovante selecionado.' : patrimonio ? 'Foto do bem selecionada.' : 'Foto selecionada.';
    status.textContent = file ? mensagem + ' Clique em “Salvar registro” para gravar.' : '';
  }
  function selectFile(file) {
    if (!file) return;
    if (file.size > 5 * 1024 * 1024) { status.textContent = 'Escolha uma imagem de até 5 MB.'; return; }
    try {
      const transfer = new DataTransfer(); transfer.items.add(file); input.files = transfer.files;
      const clear = document.getElementById('foto-clear_id'); if (clear) clear.checked = false;
      atualizarSelecao();
    } catch { status.textContent = 'Use o campo ' + campo + ' para selecionar uma imagem neste navegador.'; }
  }
  start.addEventListener('click', async () => {
    stop();
    if (!window.isSecureContext || !navigator.mediaDevices?.getUserMedia) {
      status.textContent = 'A câmera precisa de HTTPS ou localhost. Use a opção abaixo ou escolha um arquivo no campo ' + campo + '.';
      el('fallback').hidden = false; return;
    }
    const attempt = generation; start.disabled = true; close.hidden = false;
    status.textContent = 'Aguardando permissão para acessar a câmera…';
    try {
      const acquired = await navigator.mediaDevices.getUserMedia({
        video: {
          facingMode: comprovante || patrimonio ? 'environment' : 'user',
          width: {ideal: comprovante ? 1920 : 1280},
          height: {ideal: comprovante ? 1440 : 960},
        },
        audio: false,
      });
      if (attempt !== generation) { acquired.getTracks().forEach(t => t.stop()); return; }
      stream = acquired; video.srcObject = stream; video.hidden = false; await video.play();
      if (attempt !== generation) return;
      capture.hidden = false;
      status.textContent = comprovante ? 'Enquadre o comprovante e clique em “Capturar foto”.' : patrimonio ? 'Enquadre o bem e clique em “Capturar foto”.' : 'Enquadre o rosto e clique em “Capturar foto”.';
    } catch (error) {
      if (attempt !== generation) return;
      stop(); el('fallback').hidden = false;
      status.textContent = error.name === 'NotAllowedError' ? 'Acesso negado. Autorize a câmera no navegador ou selecione uma imagem.' : 'Não foi possível abrir a câmera. Verifique se está conectada e disponível ou selecione uma imagem.';
    }
  });
  capture.addEventListener('click', () => {
    if (!video.videoWidth || !video.videoHeight) { status.textContent = 'Aguarde a imagem da câmera e tente novamente.'; return; }
    const canvas = document.createElement('canvas');
    const escalaMaxima = comprovante ? 2000 : 1200;
    const scale = Math.min(1, escalaMaxima / Math.max(video.videoWidth, video.videoHeight));
    canvas.width = Math.round(video.videoWidth * scale); canvas.height = Math.round(video.videoHeight * scale);
    canvas.getContext('2d').drawImage(video, 0, 0, canvas.width, canvas.height);
    const attempt = generation; capture.disabled = true;
    canvas.toBlob(blob => {
      capture.disabled = false; if (attempt !== generation) return;
      if (!blob) { status.textContent = 'Não foi possível capturar. Tente novamente.'; return; }
      const nome = comprovante ? 'comprovante-camera.jpg' : patrimonio ? 'foto-patrimonio.jpg' : 'foto-membro.jpg';
      selectFile(new File([blob], nome, {type: 'image/jpeg'})); stop();
    }, 'image/jpeg', 0.9);
  });
  close.addEventListener('click', () => { stop(); status.textContent = 'Câmera fechada.'; });
  input.addEventListener('change', () => { stop(); atualizarSelecao(); });
  el('native').addEventListener('change', event => { stop(); selectFile(event.target.files[0]); });
  document.getElementById('foto-clear_id')?.addEventListener('change', event => {
    if (event.target.checked) { input.value = ''; showPreview(null); status.textContent = 'A foto será removida ao salvar.'; }
  });
  input.form.addEventListener('submit', stop);
  window.addEventListener('pagehide', () => { stop(); if (previewUrl) URL.revokeObjectURL(previewUrl); });
})();
