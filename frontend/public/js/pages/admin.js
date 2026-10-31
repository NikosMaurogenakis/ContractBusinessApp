
const ADMIN_PAGE_SIZE = 25;
let adminOffset = 0, adminSearchTimer, adminRequestId = 0, adminSyncing = false;
const adminEsc = value => String(value ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const adminDate = value => value && !Number.isNaN(Date.parse(value)) ? new Date(value).toLocaleDateString() : 'Unknown date';
const adminTable = document.getElementById('users-table-body');
const adminSearch = document.getElementById('search-input');
const adminSync = document.getElementById('sync-btn');

function adminAccessDenied(response) {
    if (response.status === 401 || response.status === 403) {
        document.getElementById('admin-content').classList.add('hidden');
        location.replace(response.status === 401 ? 'login.html?expired=true' : 'dashboard.html');
        return true;
    }
    return false;
}

async function adminLoadStats() {
    const response = await apiFetch('/api/admin/stats');
    if (adminAccessDenied(response)) return;
    if (!response.ok) throw new Error(`Admin stats: ${response.status}`);
    const stats = await response.json();
    for (const [id, key] of [
        ['stat-total-users','total_users'], ['stat-active-users','active_users'],
        ['stat-verified-users','verified_users'], ['stat-total-documents','total_documents']
    ]) document.getElementById(id).textContent = Number(stats[key]).toLocaleString();
}

async function adminLoadUsers() {
    const id = ++adminRequestId, query = adminSearch.value.trim();
    if (query.length === 1) {
        adminTable.innerHTML = '';
        document.getElementById('no-results').textContent = 'Type at least 2 characters to search.';
        document.getElementById('no-results').classList.remove('hidden');
        document.getElementById('admin-pagination').classList.add('hidden');
        return;
    }

    const params = new URLSearchParams({offset: adminOffset, limit: ADMIN_PAGE_SIZE, q: query});
    try {
        const response = await apiFetch(`/api/admin/data?${params}`);
        if (id !== adminRequestId || adminAccessDenied(response)) return;
        if (!response.ok) throw new Error(`Admin users: ${response.status}`);
        const data = await response.json();
        if (id !== adminRequestId) return;

        adminTable.innerHTML = data.users.map(u => `
            <tr class="hover:bg-gray-50 transition">
                <td class="px-6 py-4 font-bold text-gray-900">#${adminEsc(u.id)}</td>
                <td class="px-6 py-4 font-semibold text-gray-900">${adminEsc(u.full_name)}</td>
                <td class="px-6 py-4">${adminEsc(u.email)}</td>
                <td class="px-6 py-4">${u.is_verified ? 'Verified' : 'Pending'}</td>
                <td class="px-6 py-4 text-center">${u.documents_count} / ${u.templates_count}</td>
                <td class="px-6 py-4 text-right">
                    <button type="button" data-action="details" data-user="${adminEsc(u.id)}"
                        class="text-xs font-bold text-blue-600 hover:bg-blue-100 px-3 py-1.5 rounded-lg">View Docs</button>
                </td>
            </tr>`).join('');

        const none = document.getElementById('no-results');
        none.textContent = 'No users found matching your search.';
        none.classList.toggle('hidden', data.users.length !== 0);

        document.getElementById('admin-pagination').classList.remove('hidden');
        document.getElementById('admin-page-number').textContent = `Page ${Math.floor(adminOffset / ADMIN_PAGE_SIZE) + 1}`;
        document.getElementById('admin-prev').disabled = adminOffset === 0;
        document.getElementById('admin-next').disabled = !data.has_more || adminOffset >= 50000;
    } catch (error) {
        if (id !== adminRequestId) return;
        console.error(error);
        document.getElementById('no-results').textContent = 'Could not load users. Try Sync Database.';
        document.getElementById('no-results').classList.remove('hidden');
    }
}

function adminRenderItems(items, type) {
    return items.map(item => `<div class="border border-gray-100 bg-gray-50 rounded-lg p-3 mb-2">
        <p class="font-semibold text-gray-900">${adminEsc(item.title)}</p>
        <p class="text-xs text-gray-500">${adminEsc(type === 'docs'
            ? `${item.status || 'pending'} · ${item.signer_email || 'No recipient'} · ${adminDate(item.created_at)}`
            : adminDate(item.created_at))}</p>
    </div>`).join('');
}

async function adminLoadDetails(userId, row, offset = 0) {
    const cell = row.querySelector('td');
    if (offset === 0) cell.innerHTML = '<p class="text-sm">Loading agreements and templates...</p>';
    else row.querySelector('[data-action="more"]')?.setAttribute('disabled', '');

    try {
        const response = await apiFetch(`/api/admin/users/${encodeURIComponent(userId)}/details?offset=${offset}&limit=${ADMIN_PAGE_SIZE}`);
        if (adminAccessDenied(response)) return;
        if (!response.ok) throw new Error(`Admin details: ${response.status}`);
        const data = await response.json();

        if (offset === 0) cell.innerHTML = `
            <div class="grid grid-cols-1 md:grid-cols-2 gap-4">
                <section><h4 class="font-bold mb-2">Agreements</h4><div data-part="docs"></div></section>
                <section><h4 class="font-bold mb-2">Templates</h4><div data-part="templates"></div></section>
            </div>
            <div data-part="more" class="text-center"></div>`;

        for (const part of ['docs', 'templates']) {
            const element = row.querySelector(`[data-part="${part}"]`);
            const items = data[part === 'docs' ? 'documents' : 'templates'];
            element.insertAdjacentHTML('beforeend',
                adminRenderItems(items, part) || (offset === 0 ? '<p class="text-sm text-gray-400">None</p>' : ''));
        }

        row.querySelector('[data-part="more"]').innerHTML = data.has_more
            ? `<button type="button" data-action="more" data-user="${adminEsc(userId)}"
                 data-offset="${offset + ADMIN_PAGE_SIZE}" class="px-3 py-2 text-sm font-bold text-blue-600">Load more</button>` : '';
    } catch (error) {
        console.error(error);
        cell.innerHTML = '<p class="text-sm text-red-600">Could not load details. Close and reopen this row.</p>';
    }
}

adminTable.addEventListener('click', event => {
    const button = event.target.closest('button[data-action]');
    if (!button || button.disabled) return;

    if (button.dataset.action === 'more') {
        adminLoadDetails(button.dataset.user, button.closest('tr'), Number(button.dataset.offset));
        return;
    }

    const mainRow = button.closest('tr'), next = mainRow.nextElementSibling;
    if (next?.classList.contains('admin-detail-row')) { next.remove(); return; }

    const detailRow = document.createElement('tr');
    detailRow.className = 'admin-detail-row bg-[#F5F2EB]/30';
    detailRow.innerHTML = '<td colspan="6" class="px-6 py-4"></td>';
    mainRow.insertAdjacentElement('afterend', detailRow);
    adminLoadDetails(button.dataset.user, detailRow);
});

adminSearch.addEventListener('input', () => {
    clearTimeout(adminSearchTimer);
    adminSearchTimer = setTimeout(() => { adminOffset = 0; adminLoadUsers(); }, 450);
});

document.getElementById('admin-prev').addEventListener('click', () => {
    adminOffset = Math.max(0, adminOffset - ADMIN_PAGE_SIZE);
    adminLoadUsers();
});

document.getElementById('admin-next').addEventListener('click', () => {
    adminOffset += ADMIN_PAGE_SIZE;
    adminLoadUsers();
});

async function adminRefresh() {
    if (adminSyncing) return;
    adminSyncing = true;
    adminSync.disabled = true;
    document.getElementById('sync-icon').classList.add('animate-spin');

    try { await Promise.all([adminLoadStats(), adminLoadUsers()]); }
    catch (error) { console.error(error); }
    finally {
        adminSyncing = false;
        adminSync.disabled = false;
        document.getElementById('sync-icon').classList.remove('animate-spin');
    }
}

adminSync.addEventListener('click', adminRefresh);

document.addEventListener('DOMContentLoaded', async () => {
    await adminRefresh();
    document.getElementById('loading-screen').classList.add('hidden');
    document.getElementById('admin-content').classList.remove('hidden');
});
