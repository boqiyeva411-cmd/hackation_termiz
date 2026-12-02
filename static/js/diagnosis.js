(() => {
  const zone = document.querySelector('[data-image-dropzone]');
  const input = document.querySelector('[data-image-input]');
  const preview = document.querySelector('[data-upload-preview]');
  if (!zone || !input || !preview) return;

  const handleFile = (file) => {
    if (!file || !file.type.startsWith('image/')) return;
    const reader = new FileReader();
    reader.onload = () => {
      preview.src = reader.result;
      zone.classList.add('has-preview');
    };
    reader.readAsDataURL(file);
  };

  input.addEventListener('change', () => handleFile(input.files?.[0]));
  ['dragenter', 'dragover'].forEach((eventName) => zone.addEventListener(eventName, (event) => {
    event.preventDefault();
    zone.classList.add('is-dragover');
  }));
  ['dragleave', 'drop'].forEach((eventName) => zone.addEventListener(eventName, (event) => {
    event.preventDefault();
    zone.classList.remove('is-dragover');
  }));
  zone.addEventListener('drop', (event) => {
    const file = event.dataTransfer?.files?.[0];
    if (!file) return;
    const dt = new DataTransfer();
    dt.items.add(file);
    input.files = dt.files;
    handleFile(file);
  });
})();


// Prevent accidental double-submit while Vision analysis is running.
document.querySelector('.diagnosis-form')?.addEventListener('submit', (event) => {
  const form = event.currentTarget;
  if (form.dataset.submitting === '1') {
    event.preventDefault();
    return;
  }
  form.dataset.submitting = '1';
  const button = form.querySelector('button[type="submit"]');
  if (button) {
    button.disabled = true;
    button.classList.add('is-loading');
    const icon = button.querySelector('[data-lucide]');
    if (icon) icon.setAttribute('data-lucide', 'loader-circle');
    button.lastChild.textContent = ' Tahlil qilinmoqda…';
    window.lucide?.createIcons();
  }
});
