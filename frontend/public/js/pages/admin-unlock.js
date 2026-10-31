
const unlockForm = document.getElementById('admin-unlock-form');
const unlockError = document.getElementById('unlock-error');
const unlockButton = document.getElementById('unlock-submit');

apiFetch('/api/admin/access').then(response => {
    if (response.status === 204) location.replace('admin.html');
    if (response.status === 403) unlockError.textContent = 'This account is not an administrator.';
}).catch(() => {
    unlockError.textContent = 'Could not check administrator access.';
});

unlockForm.addEventListener('submit', async event => {
    event.preventDefault();
    unlockButton.disabled = true;
    unlockError.textContent = '';

    try {
        const password = document.getElementById('admin-password').value;
        const code = document.getElementById('admin-code').value;
        const response = await apiFetch('/api/auth/admin-unlock', {method: 'POST', body: {password, code}});

        if (response.ok) {
            document.getElementById('admin-password').value = '';
            document.getElementById('admin-code').value = '';
            location.replace('admin.html');
            return;
        }

        unlockError.textContent = response.status === 429 ? 'Too many attempts. Try again later.'
            : response.status === 403 ? 'Administrator access denied.'
            : response.status === 503 ? 'Administrator verification is unavailable.'
            : 'Verification failed. Check your login, password and authenticator code.';
    } catch (_) {
        unlockError.textContent = 'Network error. Please retry.';
    } finally {
        unlockButton.disabled = false;
    }
});
