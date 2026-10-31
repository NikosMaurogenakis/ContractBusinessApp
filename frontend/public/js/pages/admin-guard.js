
const adminContent = document.getElementById('admin-content');
let adminLockTimer;

function adminLock() {
    adminContent?.replaceChildren();
    location.replace('admin-unlock.html?locked=1');
}

function adminTouch() {
    clearTimeout(adminLockTimer);
    adminLockTimer = setTimeout(adminLock, 9 * 60 * 1000);
}

async function adminGuardFetch(path, options) {
    const response = await apiFetch(path, options);

    if (response.status === 401 || response.status === 503) adminLock();
    else if (response.status === 403) {
        adminContent?.replaceChildren();
        location.replace('dashboard.html');
    } else if (response.ok) adminTouch();

    return response;
}

document.addEventListener('visibilitychange', async () => {
    if (document.hidden) {
        adminContent?.classList.add('hidden');
        return;
    }

    try {
        const response = await apiFetch('/api/admin/access');
        if (response.status !== 204) { adminLock(); return; }
        adminTouch();
        adminContent?.classList.remove('hidden');
    } catch (_) { adminLock(); }
});

adminTouch();
