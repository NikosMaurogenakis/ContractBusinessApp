let globalUsers = [];

function escapeAdminHtml(value) {
    return String(value ?? '')
        .replace(/&/g, '&amp;')
        .replace(/</g, '&lt;')
        .replace(/>/g, '&gt;')
        .replace(/"/g, '&quot;')
        .replace(/'/g, '&#039;');
}

if (!localStorage.getItem('fastsign_logged_in')) {
    window.location.replace('login.html');
}

window.addEventListener('storage', function (event) {
    if (event.key === 'fastsign_logged_in' && !event.newValue) {
        window.location.replace('login.html');
    }
});

window.addEventListener('pageshow', function (event) {
    if (event.persisted || (window.performance && window.performance.getEntriesByType("navigation")[0].type === "back_forward")) {
        if (!localStorage.getItem('fastsign_logged_in')) {
            window.location.replace('login.html');
        }
    }
});

function toggleDocs(userId) {
    const docsRow = document.getElementById(`docs-row-${userId}`);
    if (docsRow) {
        docsRow.classList.toggle('hidden');
    }
}

function renderTable(usersArray) {
    const tableBody = document.getElementById('users-table-body');
    const noResults = document.getElementById('no-results');
    tableBody.innerHTML = '';

    if (usersArray.length === 0) {
        noResults.classList.remove('hidden');
        return;
    }

    noResults.classList.add('hidden');

    usersArray.forEach(user => {
        const statusBadge = user.is_verified
            ? `<span class="px-2.5 py-1 rounded-full bg-green-100 text-green-700 font-semibold text-xs border border-green-200">Verified</span>`
            : `<span class="px-2.5 py-1 rounded-full bg-yellow-100 text-yellow-700 font-semibold text-xs border border-yellow-200">Pending</span>`;

        const userDocs = user.documents || [];
        const userTpls = user.templates || [];

        let docsHtml = '';
        if (userDocs.length === 0) {
            docsHtml = `<p class="text-sm text-gray-500 italic text-center py-4">No agreements uploaded yet.</p>`;
        } else {
            docsHtml = `<div class="grid grid-cols-1 gap-2">`;
            userDocs.forEach(doc => {
                let docStatus;

                if (doc.status === 'signed') {
                    docStatus = `
                        <span class="text-green-600 bg-green-50 px-2 py-1 rounded font-bold text-xs">
                            SIGNED
                        </span>
                    `;
                } else if (doc.status === 'cancelled') {
                    docStatus = `
                        <span class="text-gray-500 bg-gray-100 px-2 py-1 rounded font-bold text-xs">
                            CANCELLED
                        </span>
                    `;
                } else if (doc.status === 'declined') {
                    docStatus = `
                        <span class="text-gray-500 bg-gray-100 px-2 py-1 rounded font-bold text-xs">
                            DECLINED
                        </span>
                    `;
                } else {
                    docStatus = `
                        <span class="text-orange-500 bg-orange-50 px-2 py-1 rounded font-bold text-xs">
                            PENDING
                        </span>
                    `;
                }

                const dateObj = new Date(doc.created_at);
                const dateStr = !isNaN(dateObj) ? dateObj.toLocaleDateString('en-US') : 'Unknown date';
                docsHtml += `
                    <div class="flex justify-between items-center bg-gray-50 p-3 rounded-xl border border-gray-100 hover:border-gray-300 transition">
                        <div>
                            <p class="text-sm font-bold text-gray-900">${escapeAdminHtml(doc.title)}</p>
                            <p class="text-xs text-gray-500 mt-1 flex items-center gap-1">
                                ${escapeAdminHtml(doc.signer_email)
                                    ? `<svg class="w-3 h-3 text-gray-400" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M16 7a4 4 0 11-8 0 4 4 0 018 0zM12 14a7 7 0 00-7 7h14a7 7 0 00-7-7z"></path></svg> ${escapeAdminHtml(doc.signer_email)}`
                                    : `<svg class="w-3 h-3 text-gray-400" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M13.828 10.172a4 4 0 00-5.656 0l-4 4a4 4 0 105.656 5.656l1.102-1.101m-.758-4.899a4 4 0 005.656 0l4-4a4 4 0 00-5.656-5.656l-1.1 1.1"></path></svg> Open Link`}
                                <span class="mx-1">&bull;</span>
                                <svg class="w-3 h-3 text-gray-400" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M8 7V3m8 4V3m-9 8h10M5 21h14a2 2 0 002-2V7a2 2 0 00-2-2H5a2 2 0 00-2 2v12a2 2 0 002 2z"></path></svg> ${dateStr}
                            </p>
                        </div>
                        <div>${docStatus}</div>
                    </div>
                `;
            });
            docsHtml += `</div>`;
        }

        let tplsHtml = '';
        if (userTpls.length > 0) {
            tplsHtml = `
                <h4 class="text-xs font-bold text-gray-400 uppercase tracking-wider mb-3 mt-6 border-t border-gray-100 pt-4">Templates for ${escapeAdminHtml(user.full_name)}</h4>
                <div class="grid grid-cols-1 gap-2">
            `;
            userTpls.forEach(tpl => {
                const dateObj = new Date(tpl.created_at);
                const dateStr = !isNaN(dateObj) ? dateObj.toLocaleDateString() : 'Unknown date';
                tplsHtml += `
                    <div class="flex justify-between items-center bg-purple-50/30 p-3 rounded-xl border border-purple-100 hover:border-purple-200 transition">
                        <div>
                            <p class="text-sm font-bold text-gray-900 flex items-center gap-2">
                                <span class="text-[10px] bg-purple-100 text-purple-700 px-1.5 py-0.5 rounded font-bold uppercase tracking-wider">Template</span>
                                ${escapeAdminHtml(tpl.title)}
                            </p>
                            <p class="text-xs text-gray-500 mt-1 flex items-center gap-1">
                                <svg class="w-3 h-3 text-gray-400" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M8 7V3m8 4V3m-9 8h10M5 21h14a2 2 0 002-2V7a2 2 0 00-2-2H5a2 2 0 00-2 2v12a2 2 0 002 2z"></path></svg> ${dateStr}
                            </p>
                        </div>
                    </div>
                `;
            });
            tplsHtml += `</div>`;
        }

        const mainRow = `
            <tr class="hover:bg-gray-50 transition cursor-pointer" data-user-id="${escapeAdminHtml(user.id)}">
                <td class="px-6 py-4 font-bold text-[#1A1A1A]">#${escapeAdminHtml(user.id)}</td>
                <td class="px-6 py-4 font-semibold text-[#1A1A1A]">${escapeAdminHtml(user.full_name)}</td>
                <td class="px-6 py-4 text-gray-600">${escapeAdminHtml(user.email)}</td>
                <td class="px-6 py-4">${statusBadge}</td>
                <td class="px-6 py-4 text-center font-bold text-[#1A1A1A]">
                    ${userDocs.length} <span class="text-gray-400 font-normal text-xs ml-1" title="Templates">/ ${userTpls.length}</span>
                </td>
                <td class="px-6 py-4 text-right">
                    <button class="text-xs font-bold text-blue-600 hover:bg-blue-100 px-3 py-1.5 rounded-lg transition">View Docs</button>
                </td>
            </tr>
        `;

        const docsRow = `
            <tr id="docs-row-${escapeAdminHtml(user.id)}" class="hidden bg-[#F5F2EB]/30">
                <td colspan="6" class="px-6 py-4">
                    <div class="bg-white border border-gray-200 rounded-2xl p-4 shadow-sm max-w-4xl mx-auto">
                        <h4 class="text-xs font-bold text-gray-400 uppercase tracking-wider mb-3">Agreements for ${escapeAdminHtml(user.full_name)}</h4>
                        ${docsHtml}
                        ${tplsHtml}
                    </div>
                </td>
            </tr>
        `;

        tableBody.insertAdjacentHTML('beforeend', mainRow + docsRow);
    });
}

document.getElementById('search-input').addEventListener('input', (e) => {
    const searchTerm = e.target.value.toLowerCase();
    const filteredUsers = globalUsers.filter(user =>
        user.full_name.toLowerCase().includes(searchTerm) ||
        user.email.toLowerCase().includes(searchTerm) ||
        user.id.toString().includes(searchTerm)
    );
    renderTable(filteredUsers);
});

async function fetchAdminData(isManualSync = false) {
    const token = localStorage.getItem('fastsign_logged_in');
    const syncIcon = document.getElementById('sync-icon');

    if (!token) {
        window.location.replace('login.html?expired=true');
        return;
    }

    if (isManualSync) syncIcon.classList.add('animate-spin');

    try {
        const response = await apiFetch('/api/admin/data');

        if (response.ok) {
            const data = await response.json();

            document.getElementById('loading-screen').classList.add('hidden');
            document.getElementById('admin-content').classList.remove('hidden');

            document.getElementById('stat-total-users').textContent = data.stats.total_users;
            document.getElementById('stat-active-users').textContent = data.stats.active_users;
            document.getElementById('stat-verified-users').textContent = data.stats.verified_users;
            document.getElementById('stat-total-documents').textContent = data.stats.total_documents;

            globalUsers = data.users;

            const currentSearch = document.getElementById('search-input').value.toLowerCase();
            if (currentSearch) {
                const filteredUsers = globalUsers.filter(user =>
                    user.full_name.toLowerCase().includes(currentSearch) ||
                    user.email.toLowerCase().includes(currentSearch) ||
                    user.id.toString().includes(currentSearch)
                );
                renderTable(filteredUsers);
            } else {
                renderTable(globalUsers);
            }

        } else {
            window.location.replace('dashboard.html');
        }
    } catch (error) {
        console.error("Error fetching admin data:", error);
        if (!isManualSync) window.location.replace('dashboard.html');
    } finally {
        if (isManualSync) {
            setTimeout(() => syncIcon.classList.remove('animate-spin'), 500);
        }
    }
}

document.addEventListener('DOMContentLoaded', () => fetchAdminData(false));
// One delegated listener also covers rows inserted after an API refresh.
document.getElementById('sync-btn')?.addEventListener('click', () => fetchAdminData(true));
document.getElementById('users-table-body')?.addEventListener('click', event => {
    const row = event.target.closest('tr[data-user-id]');
    if (row && event.currentTarget.contains(row)) toggleDocs(row.dataset.userId);
});
