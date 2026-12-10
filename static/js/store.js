document.addEventListener('htmx:responseError', () => {
  const results = document.getElementById('catalogue-results');
  if (!results || document.getElementById('catalogue-error')) return;
  const error = document.createElement('p');
  error.id = 'catalogue-error';
  error.className = 'catalogue-error';
  error.setAttribute('role', 'alert');
  error.textContent = 'We couldn’t refresh the flowers. Please reload the page and try again.';
  results.prepend(error);
});
