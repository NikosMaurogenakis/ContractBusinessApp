function checkTokenExp() {
    if (localStorage.getItem('fastsign_logged_in') !== 'true') {
        localStorage.removeItem('fastsign_logged_in');
        localStorage.removeItem('fastsign_user_name');
        window.location.replace('login.html?expired=true');
        return false;
    }
    return true;
}

if (!localStorage.getItem('fastsign_logged_in')) {
    window.location.replace('login.html');
    throw new Error("No token found. Stopping script execution.");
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
            return;
        }
        location.reload();
        loadAllAgreements();
    }
});

window.copyToClipboard = function (text, btnElement) {
    if (!checkTokenExp()) return;
    navigator.clipboard.writeText(text).then(() => {
        const originalHtml = btnElement.innerHTML;
        btnElement.innerHTML = `<svg class="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M5 13l4 4L19 7"></path></svg> Copied!`;
        btnElement.classList.remove("bg-black", "hover:bg-gray-800");
        btnElement.classList.add("bg-green-600", "hover:bg-green-700");

        setTimeout(() => {
            btnElement.innerHTML = originalHtml;
            btnElement.classList.remove("bg-green-600", "hover:bg-green-700");
            btnElement.classList.add("bg-black", "hover:bg-gray-800");
        }, 2000);
    }).catch(err => console.error('Αποτυχία: ', err));
};

window.openUpgradeModal = function () {
    document.getElementById('upgrade-modal').classList.remove('hidden');
};

window.closeUpgradeModal = function () {
    document.getElementById('upgrade-modal').classList.add('hidden');
};

function updateUI(userData) {
    document.getElementById('avatar-btn').textContent = getInitials(userData.full_name);
    document.getElementById('dropdown-name').textContent = userData.full_name;
    if (userData.email) document.getElementById('dropdown-email').textContent = userData.email;

    if (userData.subscription_plan !== 'pro' && (userData.documents_count || 0) >= 5) {
        document.getElementById('limit-banner').classList.remove('hidden');
    }
}

async function initAuth() {
    const cachedName = localStorage.getItem('fastsign_user_name');
    if (cachedName) updateUI({ full_name: cachedName });

    const data = await requireAuth();
    if (!data) return;

    updateUI(data);

    if (data.is_admin && !document.getElementById('admin-menu-added')) {
        const adminLinkHTML = `
            <div id="admin-menu-added">
                <div class="border-t border-[#E8E4D9]"></div>
                <div class="py-1">
                    <a href="admin.html" class="block px-4 py-2 text-sm font-bold text-blue-600 hover:bg-blue-50 transition">Admin Panel</a>
                </div>
            </div>
        `;
        const dropdownMenu = document.getElementById('avatar-dropdown');
        const settingsDiv = dropdownMenu.querySelector('.py-1');
        settingsDiv.insertAdjacentHTML('afterend', adminLinkHTML);
    }
}

document.addEventListener('DOMContentLoaded', initAuth);

document.getElementById('avatar-btn').addEventListener('click', (e) => {
    e.stopPropagation();
    document.getElementById('avatar-dropdown').classList.toggle('hidden');
});
document.addEventListener('click', (e) => {
    if (!document.getElementById('avatar-dropdown').contains(e.target) && !document.getElementById('avatar-btn').contains(e.target)) {
        document.getElementById('avatar-dropdown').classList.add('hidden');
    }
});

const logoutBtn = document.getElementById('logout-btn');

if (logoutBtn) {
    logoutBtn.addEventListener('click', () => logout('login.html'));
}

let currentTokenToRename = null;
let currentTemplateToRename = null;
let currentTokenToDelete = null;
let currentTemplateToDelete = null;

function renameDocument(token, currentTitle) {
    if (!checkTokenExp()) return;
    currentTokenToRename = token;
    currentTemplateToRename = null;
    document.getElementById('rename-input').value = currentTitle;
    document.getElementById('rename-modal').classList.remove('hidden');
}

function renameTemplate(id, currentTitle) {
    if (!checkTokenExp()) return;
    currentTemplateToRename = id;
    currentTokenToRename = null;
    document.getElementById('rename-input').value = currentTitle;
    document.getElementById('rename-modal').classList.remove('hidden');
}

function closeRenameModal() {
    if (!checkTokenExp()) return;
    currentTokenToRename = null;
    currentTemplateToRename = null;
    document.getElementById('rename-modal').classList.add('hidden');
}

document.getElementById('confirm-rename-btn').addEventListener('click', async function () {
    if (!checkTokenExp()) return;
    if (!currentTokenToRename && !currentTemplateToRename) return;

    const newTitle = document.getElementById('rename-input').value.trim();
    if (!newTitle) return;

    const btn = this;
    const originalText = btn.innerHTML;
    btn.innerHTML = "Saving...";

    try {
        const path = currentTokenToRename
            ? `/documents/${currentTokenToRename}/rename`
            : `/documents/templates/${currentTemplateToRename}/rename`;

        const res = await apiFetch(path, {
            method: 'PUT',
            body: { new_title: newTitle }
        });

        if (res.status === 401) {
            await redirectToExpiredLogin(res);
            return;
        }

        if (res.ok) {
            closeRenameModal();
            refreshCurrentList();
        } else {
            alert("Failed to rename document.");
        }
    } catch (err) {
        console.error(err);
    } finally {
        btn.innerHTML = originalText;
    }
});

function closeDeleteModal() {
    if (!checkTokenExp()) return;
    currentTokenToDelete = null;
    currentTemplateToDelete = null;
    isBulkDelete = false;
    document.getElementById('delete-modal').classList.add('hidden');
}

document.getElementById('confirm-delete-btn').addEventListener('click', async function () {
    if (!checkTokenExp()) return;

    const btn = this;
    const originalText = btn.innerHTML;
    btn.innerHTML = "Deleting...";
    btn.disabled = true;

    try {
        if (isBulkDelete) {
            const promises = [];
            for (let id of selectedItems) {
                const path = currentTab === 'agreements'
                    ? `/documents/${id}`
                    : `/documents/templates/${id}`;
                promises.push(apiFetch(path, { method: 'DELETE' }));
            }

            const results = await Promise.all(promises);
            const unauthorized = results.find(r => r.status === 401);
            if (unauthorized) {
                await redirectToExpiredLogin(unauthorized);
                return;
            }

            closeDeleteModal();
            toggleSelectionMode();
            refreshCurrentList();

        } else {
            const path = currentTokenToDelete
                ? `/documents/${currentTokenToDelete}`
                : `/documents/templates/${currentTemplateToDelete}`;

            const res = await apiFetch(path, { method: 'DELETE' });
            if (res.status === 401) { await redirectToExpiredLogin(res); return; }

            if (res.ok) {
                closeDeleteModal();
                refreshCurrentList();
            }
        }
    } catch (err) {
        console.error(err);
    } finally {
        btn.innerHTML = originalText;
        btn.disabled = false;
    }
});

function openBulkDeleteModal() {
    if (!checkTokenExp() || selectedItems.size === 0) return;
    isBulkDelete = true;
    document.querySelector('#delete-modal p').textContent = `Are you sure you want to delete ${selectedItems.size} selected item(s)? This action cannot be undone.`;
    document.getElementById('delete-modal').classList.remove('hidden');
}

function deleteDocument(token) {
    if (!checkTokenExp()) return;
    isBulkDelete = false;
    currentTokenToDelete = token;
    currentTemplateToDelete = null;
    document.querySelector('#delete-modal p').textContent = "Are you sure you want to delete this agreement? This action cannot be undone.";
    document.getElementById('delete-modal').classList.remove('hidden');
}

function deleteTemplate(id) {
    if (!checkTokenExp()) return;
    isBulkDelete = false;
    currentTemplateToDelete = id;
    currentTokenToDelete = null;
    document.querySelector('#delete-modal p').textContent = "Are you sure you want to delete this template? This action cannot be undone.";
    document.getElementById('delete-modal').classList.remove('hidden');
}

let currentDocumentUrl = "";

function openShareModal(token) {
    if (!checkTokenExp()) return;
    currentDocumentUrl = `http://localhost:8080/sign.html?token=${token}`;
    document.getElementById('share-modal').classList.remove('hidden');

    document.getElementById('client-email-input').value = "";
    document.getElementById('email-error-msg').classList.add('hidden');
    document.getElementById('email-success-msg').classList.add('hidden');
}

function closeShareModal() {
    if (!checkTokenExp()) return;
    document.getElementById('share-modal').classList.add('hidden');
}

const modalCopyBtn = document.getElementById('modal-copy-btn');
if (modalCopyBtn) {
    modalCopyBtn.addEventListener('click', function () {
        copyToClipboard(currentDocumentUrl, this);
    });
}

const sendEmailBtn = document.getElementById('send-email-btn');
if (sendEmailBtn) {
    sendEmailBtn.addEventListener('click', async function () {
        if (!checkTokenExp()) return;
        const emailInput = document.getElementById('client-email-input').value.trim();
        const errorMsg = document.getElementById('email-error-msg');
        const successMsg = document.getElementById('email-success-msg');
        const btnOriginalText = sendEmailBtn.innerHTML;

        const emailRegex = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;
        const nonAsciiRegex = /[^\x00-\x7F]/;

        if (nonAsciiRegex.test(emailInput)) {
            errorMsg.textContent = "The email address must contain only standard English characters.";
            errorMsg.classList.remove('hidden');
            successMsg.classList.add('hidden');
            return;
        }

        if (!emailRegex.test(emailInput)) {
            errorMsg.textContent = "Please enter a valid email address (e.g., name@company.com).";
            errorMsg.classList.remove('hidden');
            successMsg.classList.add('hidden');
            return;
        } else {
            errorMsg.classList.add('hidden');
        }

        const secureToken = currentDocumentUrl.split('token=')[1];

        try {
            sendEmailBtn.innerHTML = "Sending...";
            sendEmailBtn.disabled = true;
            sendEmailBtn.classList.add('opacity-80', 'cursor-not-allowed');

            const response = await apiFetch(`/documents/set-signer/${secureToken}`, {
                method: 'POST',
                body: { signer_email: emailInput }
            });

            if (response.status === 401) {
                await redirectToExpiredLogin(response);
                return;
            }

            if (response.status === 429) {
                sendEmailBtn.innerHTML = btnOriginalText;
                sendEmailBtn.disabled = false;
                sendEmailBtn.classList.remove('opacity-80', 'cursor-not-allowed');
                errorMsg.textContent = "Security limit triggered (500/day) to prevent account abuse. Please try again tomorrow or contact support.";
                errorMsg.classList.remove('hidden');
                return;
            }

            if (!response.ok) throw new Error("Failed to send");

            sendEmailBtn.innerHTML = "Sent! ✓";
            sendEmailBtn.classList.remove('bg-black');
            sendEmailBtn.classList.add('bg-green-600', 'border-green-600', 'text-white');
            successMsg.classList.remove('hidden');

            setTimeout(() => {
                closeShareModal();

                setTimeout(() => {
                    sendEmailBtn.innerHTML = btnOriginalText;
                    sendEmailBtn.disabled = false;
                    sendEmailBtn.className = "w-full bg-black text-white font-bold py-3 rounded-xl hover:bg-gray-800 transition-colors flex justify-center items-center gap-2";
                    successMsg.classList.add('hidden');
                    document.getElementById('client-email-input').value = "";

                    refreshCurrentList();
                }, 300);

            }, 1500);

        } catch (e) {
            console.error(e);
            sendEmailBtn.innerHTML = btnOriginalText;
            sendEmailBtn.disabled = false;
            sendEmailBtn.classList.remove('opacity-80', 'cursor-not-allowed');
            errorMsg.textContent = "Failed to send document. Please try again.";
            errorMsg.classList.remove('hidden');
        }
    });
}

window.openPreviewModal = function (pdfUrl, docTitle) {
    if (!checkTokenExp()) return;
    document.getElementById('preview-iframe').src = pdfUrl;

    const titleElement = document.getElementById('preview-modal-title');
    if (titleElement && docTitle) {
        titleElement.innerHTML = `
            <svg class="w-5 h-5 text-gray-500" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M9 12h6m-6 4h6m2 5H7a2 2 0 01-2-2V5a2 2 0 012-2h5.586a1 1 0 01.707.293l5.414 5.414a1 1 0 01.293.707V19a2 2 0 01-2 2z"></path></svg>
            Document Preview <span class="text-gray-400 font-normal ml-2 text-sm truncate max-w-[200px] sm:max-w-md">| ${docTitle}</span>
        `;
    }

    const modal = document.getElementById('preview-modal');
    const content = document.getElementById('preview-modal-content');
    modal.classList.remove('pointer-events-none', 'opacity-0');
    content.classList.remove('scale-95');
    content.classList.add('scale-100');
};

window.closePreviewModal = function () {
    if (!checkTokenExp()) return;
    const modal = document.getElementById('preview-modal');
    const content = document.getElementById('preview-modal-content');
    modal.classList.add('pointer-events-none', 'opacity-0');
    content.classList.remove('scale-100');
    content.classList.add('scale-95');

    setTimeout(() => {
        document.getElementById('preview-iframe').src = "";
    }, 300);
};

let currentPage = 1;
const limitPerPage = 6;
let searchQuery = "";
let searchTimeout = null;

const listContainer = document.getElementById("all-agreements-list");
const paginationControls = document.getElementById("pagination-controls");
const prevBtn = document.getElementById("prev-page");
const nextBtn = document.getElementById("next-page");
const pageInfo = document.getElementById("page-info");
const searchInput = document.getElementById("search-input");

let currentTab = 'agreements';

let isSelectionMode = false;
let selectedItems = new Set();
let isBulkDelete = false;

function toggleSelectionMode() {
    isSelectionMode = !isSelectionMode;
    const btn = document.getElementById('toggle-selection-btn');
    const bulkBar = document.getElementById('bulk-actions-bar');

    if (isSelectionMode) {
        btn.innerHTML = "Cancel Selection";
        btn.classList.add("bg-gray-100", "text-red-600");
        bulkBar.classList.remove('hidden');
    } else {
        btn.innerHTML = "Select";
        btn.classList.remove("bg-gray-100", "text-red-600");
        bulkBar.classList.add('hidden');
        selectedItems.clear();
    }
    refreshCurrentList();
}

function handleItemSelection(checkbox, itemId) {
    if (checkbox.checked) {
        selectedItems.add(String(itemId));
    } else {
        selectedItems.delete(String(itemId));
    }
    updateBulkActionsUI();
}

function toggleSelectAll(masterCheckbox) {
    const checkboxes = document.querySelectorAll('.item-checkbox');
    checkboxes.forEach(cb => {
        cb.checked = masterCheckbox.checked;
        if (masterCheckbox.checked) {
            selectedItems.add(String(cb.value));
        } else {
            selectedItems.delete(String(cb.value));
        }
    });
    updateBulkActionsUI();
}

function updateBulkActionsUI() {
    const countSpan = document.getElementById('selected-count');
    const deleteBtn = document.getElementById('bulk-delete-btn');
    const masterCheckbox = document.getElementById('select-all-checkbox');

    const count = selectedItems.size;
    countSpan.textContent = `${count} selected`;
    deleteBtn.disabled = count === 0;

    const pageCheckboxes = document.querySelectorAll('.item-checkbox');
    if (pageCheckboxes.length > 0) {
        masterCheckbox.checked = Array.from(pageCheckboxes).every(cb => cb.checked);
    } else {
        masterCheckbox.checked = false;
    }
}

function refreshCurrentList() {
    if (currentTab === 'agreements') {
        loadAllAgreements();
    } else {
        loadAllTemplates();
    }
}

searchInput.addEventListener('input', (e) => {
    searchQuery = e.target.value.trim();
    currentPage = 1;

    clearTimeout(searchTimeout);
    searchTimeout = setTimeout(() => {
        refreshCurrentList();
    }, 300);
});

prevBtn.addEventListener('click', () => {
    if (currentPage > 1) {
        currentPage--;
        refreshCurrentList();
    }
});

nextBtn.addEventListener('click', () => {
    currentPage++;
    refreshCurrentList();
});

async function loadAllTemplates() {
    const currentReqPage = currentPage;
    const skip = (currentPage - 1) * limitPerPage;
    listContainer.innerHTML = `<div class="p-12 text-center flex-grow flex items-center justify-center text-gray-500 font-medium">Loading templates...</div>`;

    try {
        const response = await apiFetch('/documents/templates/all');

        if (response.status === 401) {
            await redirectToExpiredLogin(response);
            return;
        }

        if (!response.ok) return;
        let templates = await response.json();

        if (currentReqPage !== currentPage) return;

        if (searchQuery) {
            const normalizeText = (text) =>
                text.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase();

            const q = normalizeText(searchQuery);
            templates = templates.filter(t => normalizeText(t.title).includes(q));
        }

        const totalDocs = templates.length;
        const totalPages = Math.ceil(totalDocs / limitPerPage) || 1;

        if (currentPage > totalPages) {
            currentPage = totalPages;
            loadAllTemplates();
            return;
        }

        const paginatedTemplates = templates.slice(skip, skip + limitPerPage);

        if (paginatedTemplates.length === 0) {
            if (currentPage > 1) {
                currentPage--;
                loadAllTemplates();
                return;
            }

            listContainer.classList.add("items-center", "justify-center");
            listContainer.innerHTML = `
                <div class="p-12 text-center flex-grow flex flex-col justify-center text-gray-500 font-medium">
                    <svg class="w-12 h-12 text-gray-300 mx-auto mb-4" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M21 21l-6-6m2-5a7 7 0 11-14 0 7 7 0 0114 0z"></path></svg>
                    ${searchQuery ? 'No results found for "' + searchQuery + '"' : 'No templates saved yet.'}
                </div>`;
            paginationControls.classList.add("hidden");
            return;
        }

        listContainer.classList.remove("items-center", "justify-center");

        listContainer.innerHTML = paginatedTemplates.map(tpl => {
            const safeTitle = tpl.title.replace(/'/g, "\\'");
            const previewUrl = `${API_URL}/documents/templates/${tpl.id}/view`;

            let dateString = "Unknown date";
            if (tpl.created_at) {
                let dateStr = tpl.created_at;
                if (!dateStr.endsWith('Z') && !dateStr.includes('+')) dateStr += 'Z';
                const dateObj = new Date(dateStr);
                if (!isNaN(dateObj)) {
                    dateString = dateObj.toLocaleDateString() + ' ' + dateObj.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
                }
            }

            const isChecked = selectedItems.has(String(tpl.id)) ? 'checked' : '';
            const checkboxHtml = isSelectionMode ? `
                <div class="pr-4 flex items-center h-full">
                    <input type="checkbox" value="${tpl.id}" onchange="handleItemSelection(this, '${tpl.id}')" ${isChecked} class="item-checkbox w-5 h-5 text-black rounded border-gray-300 focus:ring-black cursor-pointer">
                </div>
            ` : '';

            return `
                <div id="template-row-${tpl.id}" class="border-b border-gray-100 last:border-0 p-5 flex flex-col sm:flex-row sm:items-center justify-between gap-4 hover:bg-gray-50 transition-all duration-300">
                    ${checkboxHtml}
                    <div class="flex-grow min-w-0">
                        <div class="flex items-center gap-2 mb-1">
                            <span class="text-xs font-bold text-blue-600 tracking-wider uppercase">TEMPLATE</span>
                        </div>
                        <h4 class="text-lg font-bold text-[#1A1A1A] line-clamp-2 break-words" title="${tpl.title}">${tpl.title}</h4>
                        <p class="text-sm text-[#8A857A]">${dateString}</p>
                    </div>
                    <div class="flex items-center gap-2 sm:gap-3 flex-shrink-0">
                        <button onclick="openPreviewModal('${previewUrl}', '${safeTitle}')" class="px-4 py-2 border border-gray-200 rounded-xl text-sm font-bold text-black hover:bg-gray-50 transition-colors hidden sm:inline-block">
                            Preview
                        </button>
                        <button onclick="useTemplate('${tpl.id}', '${safeTitle}')" class="px-4 py-2 bg-black text-white rounded-xl text-sm font-bold flex items-center gap-2 hover:bg-gray-800 transition-colors">
                            Use Template
                        </button>
                        <div class="flex items-center gap-1 border-l border-gray-200 pl-2">
                            <button onclick="renameTemplate('${tpl.id}', '${safeTitle}')" title="Rename" class="p-2 text-gray-400 hover:text-black hover:bg-gray-100 rounded-xl transition-colors">
                                <svg class="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M15.232 5.232l3.536 3.536m-2.036-5.036a2.5 2.5 0 113.536 3.536L6.5 21.036H3v-3.572L16.732 3.732z"></path></svg>
                            </button>
                            <button onclick="deleteTemplate('${tpl.id}')" title="Delete" class="p-2 text-gray-400 hover:text-red-600 hover:bg-red-50 rounded-xl transition-colors">
                                <svg class="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M19 7l-.867 12.142A2 2 0 0116.138 21H7.862a2 2 0 01-1.995-1.858L5 7m5 4v6m4-6v6m1-10V4a1 1 0 00-1-1h-4a1 1 0 00-1 1v3M4 7h16"></path></svg>
                            </button>
                        </div>
                    </div>
                </div>
            `;
        }).join('');

        paginationControls.classList.remove("hidden");
        pageInfo.textContent = `Page ${currentPage} of ${totalPages}`;
        prevBtn.disabled = currentPage === 1;
        nextBtn.disabled = currentPage === totalPages;

        if (isSelectionMode) updateBulkActionsUI();

    } catch (err) {
        console.error(err);
        listContainer.innerHTML = `<div class="p-12 text-center text-red-500 font-medium">Σφάλμα κατά τη φόρτωση.</div>`;
        paginationControls.classList.add("hidden");
    }
}

let currentUseTemplateId = null;
let currentUseTemplateOriginalTitle = "";

function useTemplate(templateId, title) {
    if (!checkTokenExp()) return;
    currentUseTemplateId = templateId;
    currentUseTemplateOriginalTitle = title;

    document.getElementById('use-template-name-input').value = title;
    document.getElementById('use-template-email-input').value = "";
    document.getElementById('use-template-error-msg').classList.add('hidden');
    document.getElementById('use-template-modal').classList.remove('hidden');
}

function closeUseTemplateModal() {
    currentUseTemplateId = null;
    document.getElementById('use-template-modal').classList.add('hidden');
}

async function processTemplateUse(action) {
    if (!checkTokenExp() || !currentUseTemplateId) return;

    const nameInput = document.getElementById('use-template-name-input').value.trim();
    const emailInput = document.getElementById('use-template-email-input').value.trim();
    const errorMsg = document.getElementById('use-template-error-msg');

    if (action === 'email') {
        const emailRegex = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;
        if (!emailInput || !emailRegex.test(emailInput) || /[^\x00-\x7F]/.test(emailInput)) {
            errorMsg.classList.remove('hidden');
            return;
        }
    }
    errorMsg.classList.add('hidden');

    const sendBtn = document.getElementById('use-template-send-btn');
    const copyBtn = document.getElementById('use-template-copy-btn');
    const originalSendHtml = sendBtn.innerHTML;
    const originalCopyHtml = copyBtn.innerHTML;

    if (action === 'email') {
        sendBtn.innerHTML = "Processing...";
    } else {
        copyBtn.innerHTML = "Creating...";
    }
    sendBtn.disabled = true; copyBtn.disabled = true;

    try {
        const res = await apiFetch(`/documents/templates/${currentUseTemplateId}/use`, {
            method: 'POST',
            body: {}
        });

        if (!res.ok) throw new Error("Failed to create document.");
        const data = await res.json();
        const secureToken = data.secure_token;
        const signUrl = `http://localhost:8080/sign.html?token=${secureToken}`;

        if (nameInput && nameInput !== currentUseTemplateOriginalTitle) {
            await apiFetch(`/documents/${secureToken}/rename`, {
                method: 'PUT',
                body: { new_title: nameInput }
            });
        }

        if (action === 'email') {
            await apiFetch(`/documents/set-signer/${secureToken}`, {
                method: 'POST',
                body: { signer_email: emailInput }
            });
            closeUseTemplateModal();
            showInteractiveToast("Agreement created & sent! <u class='font-bold ml-1 text-blue-300'>View in Agreements &rarr;</u>");
        } else {
            await navigator.clipboard.writeText(signUrl);
            closeUseTemplateModal();
            showInteractiveToast("Agreement created & signing link copied! <u class='font-bold ml-1 text-blue-300'>View in Agreements &rarr;</u>");
        }

        refreshCurrentList();

    } catch (e) {
        console.error(e);
        alert("Error processing template.");
    } finally {
        sendBtn.innerHTML = originalSendHtml;
        copyBtn.innerHTML = originalCopyHtml;
        sendBtn.disabled = false; copyBtn.disabled = false;
    }
}

function showInteractiveToast(htmlContent) {
    const toast = document.createElement("div");

    toast.className = `fixed top-5 right-5 bg-gray-900 text-white px-6 py-4 rounded-xl shadow-2xl transform transition-all duration-300 translate-y-[-100%] opacity-0 z-50 flex items-center gap-3 cursor-pointer hover:bg-black border border-gray-800`;

    toast.innerHTML = `<svg class="w-6 h-6 text-green-400" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M9 12l2 2 4-4m6 2a9 9 0 11-18 0 9 9 0 0118 0z"></path></svg> <span class="text-sm">${htmlContent}</span>`;

    toast.addEventListener('click', () => {
        switchTab('agreements');
        toast.remove();
    });

    document.body.appendChild(toast);

    setTimeout(() => toast.classList.remove("translate-y-[-100%]", "opacity-0"), 10);

    setTimeout(() => {
        if (document.body.contains(toast)) {
            toast.classList.add("translate-y-[-100%]", "opacity-0");
            setTimeout(() => toast.remove(), 400);
        }
    }, 5000);
}

function generateAgreementRow(docData) {
    const isSigned = docData.status === 'signed';

    const localToken = localStorage.getItem('fastsign_logged_in');
    const previewUrl = isSigned
        ? `${API_URL}/documents/view-signed/${docData.secure_token}?auth=${localToken}`
        : `${API_URL}/documents/view/${docData.secure_token}?auth=${localToken}`;

    const signUrl = `http://localhost:8080/sign.html?token=${docData.secure_token}`;

    const statusColor = isSigned ? 'bg-green-500' : 'bg-orange-400';
    const statusTextColor = isSigned ? 'text-green-600' : 'text-orange-500';

    let dateString = "Unknown date";
    if (docData.created_at) {
        let dateStr = docData.created_at;
        if (!dateStr.endsWith('Z') && !dateStr.includes('+')) dateStr += 'Z';
        const dateObj = new Date(dateStr);
        if (!isNaN(dateObj)) {
            dateString = dateObj.toLocaleDateString() + ' ' + dateObj.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
        }
    }

    const safeTitle = docData.title.replace(/'/g, "\\'");

    const mainActionButtons = isSigned ? `
        <button onclick="openPreviewModal('${previewUrl}', '${safeTitle}')" class="px-4 py-2 border border-gray-200 rounded-xl text-sm font-bold text-black hover:bg-gray-50 transition-colors hidden sm:inline-block">Preview Signed</button>
        <a href="${previewUrl}" target="_blank" class="px-4 py-2 bg-green-600 text-white rounded-xl text-sm font-bold flex items-center gap-2 hover:bg-green-700 transition-colors">
            <svg class="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M4 16v1a3 3 0 003 3h10a3 3 0 003-3v-1m-4-4l-4 4m0 0l-4-4m4 4V4"></path></svg>
            Download PDF
        </a>
    ` : `
        <button onclick="openPreviewModal('${previewUrl}', '${safeTitle}')" class="px-4 py-2 border border-gray-200 rounded-xl text-sm font-bold text-black hover:bg-gray-50 transition-colors hidden sm:inline-block">Preview</button>
        <button onclick="copyToClipboard('${signUrl}', this)" class="px-4 py-2 bg-black text-white rounded-xl text-sm font-bold flex items-center gap-2 hover:bg-gray-800 transition-colors">
            <svg class="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M13.828 10.172a4 4 0 00-5.656 0l-4 4a4 4 0 105.656 5.656l1.102-1.101m-.758-4.899a4 4 0 005.656 0l4-4a4 4 0 00-5.656-5.656l-1.1 1.1"></path></svg>
            Copy Link
        </button>
    `;

    const secondaryActions = `
    ${!isSigned && !docData.signer_email ? `<button onclick="openShareModal('${docData.secure_token}')" title="Send via Email" class="p-2 text-gray-400 hover:text-blue-600 hover:bg-blue-50 rounded-xl transition-colors"><svg class="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M3 8l7.89 5.26a2 2 0 002.22 0L21 8M5 19h14a2 2 0 002-2V7a2 2 0 00-2-2H5a2 2 0 00-2 2v10a2 2 0 002 2z"></path></svg></button>` : ''}
    <button onclick="renameDocument('${docData.secure_token}', '${safeTitle}')" title="Rename" class="p-2 text-gray-400 hover:text-black hover:bg-gray-100 rounded-xl transition-colors"><svg class="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M15.232 5.232l3.536 3.536m-2.036-5.036a2.5 2.5 0 113.536 3.536L6.5 21.036H3v-3.572L16.732 3.732z"></path></svg></button>
    <button onclick="deleteDocument('${docData.secure_token}')" title="Delete" class="p-2 text-gray-400 hover:text-red-600 hover:bg-red-50 rounded-xl transition-colors"><svg class="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M19 7l-.867 12.142A2 2 0 0116.138 21H7.862a2 2 0 01-1.995-1.858L5 7m5 4v6m4-6v6m1-10V4a1 1 0 00-1-1h-4a1 1 0 00-1 1v3M4 7h16"></path></svg></button>
    `;

    const isChecked = selectedItems.has(String(docData.secure_token)) ? 'checked' : '';
    const checkboxHtml = isSelectionMode ? `
        <div class="pr-4 flex items-center h-full">
            <input type="checkbox" value="${docData.secure_token}" onchange="handleItemSelection(this, '${docData.secure_token}')" ${isChecked} class="item-checkbox w-5 h-5 text-black rounded border-gray-300 focus:ring-black cursor-pointer">
        </div>
    ` : '';

    return `
        <div id="doc-row-${docData.secure_token}" class="border-b border-gray-100 last:border-0 p-5 flex flex-col sm:flex-row sm:items-center justify-between gap-4 hover:bg-gray-50 transition-all duration-300">
            ${checkboxHtml}
            <div class="flex-grow min-w-0">
                <div class="flex items-center gap-2 mb-1">
                    <span class="w-2 h-2 rounded-full ${statusColor}"></span>
                    <span class="text-xs font-bold ${statusTextColor} tracking-wider uppercase">${docData.status}</span>
                    ${docData.signer_email ? `<span class="text-xs text-gray-400">(${docData.signer_email})</span>` : ''}

                    ${!isSigned && docData.reminder_sent ? `<span class="inline-flex items-center gap-1 text-[10px] font-bold text-blue-700 bg-blue-50 px-2 py-0.5 rounded border border-blue-200 select-none uppercase tracking-wider">🔔 Reminder Sent</span>` : ''}
                </div>
                <h4 id="doc-title-${docData.secure_token}" class="text-lg font-bold text-[#1A1A1A] truncate">${docData.title}</h4>
                <p class="text-sm text-[#8A857A]">${dateString}</p>
            </div>
            <div class="flex items-center gap-2 sm:gap-3 flex-shrink-0">
                ${mainActionButtons}
                <div class="flex items-center gap-1 border-l border-gray-200 pl-2">
                    ${secondaryActions}
                </div>
            </div>
        </div>
    `;
}

async function loadAllAgreements() {
    const currentReqPage = currentPage;
    const skip = (currentPage - 1) * limitPerPage;

    listContainer.innerHTML = `<div class="p-12 text-center flex-grow flex items-center justify-center text-gray-500 font-medium">Loading agreements...</div>`;

    try {
        const path = `/documents/all?skip=${skip}&limit=${limitPerPage}&search=${encodeURIComponent(searchQuery)}`;
        const response = await apiFetch(path);

        if (response.status === 401) {
            await redirectToExpiredLogin(response);
            return;
        }

        if (!response.ok) throw new Error("Failed to fetch documents");

        const data = await response.json();

        if (currentReqPage !== currentPage) return;

        const documents = data.items;
        const totalDocs = data.total;
        const totalPages = Math.ceil(totalDocs / limitPerPage) || 1;

        if (currentPage > totalPages) {
            currentPage = totalPages;
            loadAllAgreements();
            return;
        }

        listContainer.innerHTML = "";

        if (documents.length === 0) {
            if (currentPage > 1) {
                currentPage--;
                loadAllAgreements();
                return;
            }

            listContainer.classList.add("items-center", "justify-center");
            listContainer.innerHTML = `
                <div class="p-12 text-center flex-grow flex flex-col justify-center text-gray-500 font-medium">
                    <svg class="w-12 h-12 text-gray-300 mx-auto mb-4" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M21 21l-6-6m2-5a7 7 0 11-14 0 7 7 0 0114 0z"></path></svg>
                    ${searchQuery ? 'No results found for "' + searchQuery + '"' : 'No agreements uploaded yet.'}
                </div>`;
            paginationControls.classList.add("hidden");
            return;
        }

        listContainer.classList.remove("items-center", "justify-center");

        let finalHtml = "";
        documents.forEach(doc => {
            finalHtml += generateAgreementRow(doc);
        });
        listContainer.innerHTML = finalHtml;

        paginationControls.classList.remove("hidden");
        pageInfo.textContent = `Page ${currentPage} of ${totalPages}`;

        prevBtn.disabled = currentPage === 1;
        nextBtn.disabled = currentPage === totalPages;

        if (isSelectionMode) updateBulkActionsUI();

    } catch (error) {
        console.error(error);
        listContainer.innerHTML = `<div class="p-12 text-center text-red-500 font-medium">Σφάλμα κατά τη φόρτωση δεδομένων.</div>`;
        paginationControls.classList.add("hidden");
    }
}

function switchTab(tab) {
    if (!checkTokenExp()) return;
    if (isSelectionMode) toggleSelectionMode();
    currentTab = tab;
    currentPage = 1;
    searchQuery = "";
    searchInput.value = "";

    const newUrl = new URL(window.location);
    newUrl.searchParams.set('tab', tab);
    window.history.replaceState({}, '', newUrl);

    const agreementsTab = document.getElementById('tab-agreements');
    const templatesTab = document.getElementById('tab-templates');

    if (tab === 'agreements') {
        agreementsTab.className = "text-xl font-bold text-[#1A1A1A] border-b-2 border-[#1A1A1A] pb-1 transition";
        templatesTab.className = "text-xl font-bold text-gray-400 hover:text-[#1A1A1A] border-b-2 border-transparent pb-1 transition";
        searchInput.placeholder = "Search by agreement name...";
        loadAllAgreements();
    } else {
        templatesTab.className = "text-xl font-bold text-[#1A1A1A] border-b-2 border-[#1A1A1A] pb-1 transition";
        agreementsTab.className = "text-xl font-bold text-gray-400 hover:text-[#1A1A1A] border-b-2 border-transparent pb-1 transition";
        searchInput.placeholder = "Search by template name...";
        loadAllTemplates();
    }
}

const urlParams = new URLSearchParams(window.location.search);
const initialTab = urlParams.get('tab') || 'agreements';
switchTab(initialTab);

let sseSource = null;

function startSSE() {
    if (localStorage.getItem('fastsign_logged_in') === 'true' && !sseSource) {
        sseSource = new EventSource(`${API_URL}/documents/stream`, { withCredentials: true });
        sseSource.onmessage = () => {
            refreshCurrentList();
        };
    }
}

function stopSSE() {
    if (sseSource) {
        sseSource.close();
        sseSource = null;
    }
}

startSSE();

document.addEventListener("visibilitychange", () => {
    if (document.hidden) {
        stopSSE();
    } else {
        startSSE();
        refreshCurrentList();
    }
});

window.addEventListener("beforeunload", () => {
    stopSSE();
});