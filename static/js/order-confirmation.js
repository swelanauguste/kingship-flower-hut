document.addEventListener('submit', async (event) => {
  const form = event.target;
  if (form.id !== 'order-confirmation-form') return;

  event.preventDefault();
  const button = form.querySelector('button[type="submit"]');
  if (button.disabled) return;

  const error = form.querySelector('[data-confirmation-error]');
  const popup = window.open('about:blank', '_blank');
  if (popup) {
    popup.opener = null;
    const referrer = popup.document.createElement('meta');
    referrer.name = 'referrer';
    referrer.content = 'no-referrer';
    popup.document.head.append(referrer);
  }

  error.hidden = true;
  button.disabled = true;
  try {
    const response = await fetch(form.action, {
      method: 'POST',
      headers: { Accept: 'application/json' },
      body: new FormData(form),
    });

    if (response.ok && response.headers.get('Content-Type')?.startsWith('application/json')) {
      const { order_url, whatsapp_url } = await response.json();
      if (popup && !popup.closed && whatsapp_url) {
        popup.location.replace(whatsapp_url);
      } else {
        popup?.close();
      }
      window.location.assign(order_url);
      return;
    }

    popup?.close();
    if (response.redirected) {
      window.location.assign(response.url);
      return;
    }

    const page = new DOMParser().parseFromString(await response.text(), 'text/html');
    const updatedForm = page.getElementById(form.id);
    if (!updatedForm) throw new Error('Order confirmation form is missing');
    form.replaceWith(updatedForm);
    updatedForm.querySelector('[aria-invalid="true"]')?.focus();
  } catch {
    popup?.close();
    error.hidden = false;
  } finally {
    button.disabled = false;
  }
});
