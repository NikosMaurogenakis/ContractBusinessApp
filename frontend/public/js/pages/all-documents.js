function escapeSecurityHtml(value) {
    return String(value ?? '')
        .replace(/&/g, '&amp;')
        .replace(/</g, '&lt;')
        .replace(/>/g, '&gt;')
        .replace(/"/g, '&quot;')
        .replace(/'/g, '&#039;');
}

function checkTokenExp() {
    if (localStorage.getItem('fastsign_logged_in') !== 'true') {
        localStorage.removeItem('fastsign_logged_in');
        localStorage.removeItem('fastsign_user_name');
        window.location.replace('login.html?expired=true');
        return false;
    }
    return true;
}

let userPlan = null;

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

function showUploadLimitBanner() {
    const banner = document.getElementById('limit-banner');
    if (!banner || !banner.classList.contains('hidden')) return;

    banner.classList.remove('hidden');

    if (window.matchMedia('(prefers-reduced-motion: reduce)').matches) return;

    banner.animate(
        [
            { opacity: 0, transform: 'translateY(-4px)' },
            { opacity: 1, transform: 'translateY(0)' }
        ],
        {
            duration: 160,
            easing: 'ease-out'
        }
    );
}

function paymentCurrencyFactor(currency) {
    const zeroDecimal = new Set([
        'bif', 'clp', 'djf', 'gnf', 'jpy', 'kmf', 'krw', 'mga',
        'pyg', 'rwf', 'vnd', 'vuv', 'xaf', 'xof', 'xpf'
    ]);
    return zeroDecimal.has(String(currency || '').toLowerCase()) ? 1 : 100;
}

function updateUI(userData) {
    const avatar = document.getElementById('avatar-btn');

    avatar.textContent = getInitials(userData.full_name);
    document.getElementById('dropdown-name').textContent = userData.full_name;

    if (userData.email) {
        document.getElementById('dropdown-email').textContent = userData.email;
    }

    avatar.style.opacity = '1';
    avatar.style.pointerEvents = '';

    if (userData.subscription_plan !== 'pro' && (userData.documents_count || 0) >= 5) {
        showUploadLimitBanner();
    }
}

async function initAuth() {
    const cachedName = localStorage.getItem('fastsign_user_name');
    if (cachedName) updateUI({ full_name: cachedName });

    const data = await requireAuth();
    if (!data) return;

    userPlan = data.subscription_plan;

    updateUI(data);

    if (
        typeof currentTab !== 'undefined' &&
        currentTab === 'agreements'
    ) {
        loadAllAgreements();
    }

    if (data.is_admin && !document.getElementById('admin-menu-added')) {
        const adminLinkHTML = `
            <div id="admin-menu-added">
                <div class="border-t border-[#E8E4D9]"></div>
                <div class="py-1">
                    <a href="admin-unlock.html" class="block px-4 py-2 text-sm font-bold text-blue-600 hover:bg-blue-50 transition">Admin Panel</a>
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
    if (!e.target.closest('[id^="more-menu-"]') && !e.target.closest('[id^="more-tpl-"]') && !e.target.closest('button[data-fs-action="toggleMoreMenu"]')) {
        document.querySelectorAll('[id^="more-menu-"], [id^="more-tpl-"]').forEach(m => m.classList.add('hidden'));
    }
});

const logoutBtn = document.getElementById('logout-btn');

if (logoutBtn) {
    logoutBtn.addEventListener('click', () => logout('login.html'));
}

let currentTokenToRename = null;
let currentTemplateToRename = null;
let currentTokenToExpiration = null;
let initialExpirationDate = null;
let initialExpirationMode = 'edit';
let currentTokenToDelete = null;
let currentTokenToCancel = null;
let currentTemplateToDelete = null;
let currentPermanentDeleteToken = null;
let currentSignerToRemove = null;

function openCancelAgreementModal(token) {
    if (!checkTokenExp()) return;

    currentTokenToCancel = token;

    document
        .getElementById('cancel-agreement-modal')
        .classList.remove('hidden');
}

function closeCancelAgreementModal() {
    currentTokenToCancel = null;

    document
        .getElementById('cancel-agreement-modal')
        .classList.add('hidden');
}

function getExpirationDateFromDays(days) {
    const date = new Date();

    date.setUTCDate(
        date.getUTCDate() + Number(days)
    );

    return date
        .toISOString()
        .slice(0, 10);
}

function updateExpirationInputState() {
    const dateRadio = document.getElementById('expiration-date');
    const dateInput = document.getElementById('expiration-date-input');

    dateInput.disabled = !dateRadio.checked;
}

function openExpirationModal(token, expiresOn = null, mode = 'edit') {
    if (!checkTokenExp()) return;

    currentTokenToExpiration = token;
    initialExpirationDate = expiresOn || null;
    initialExpirationMode = mode;
    
    const modal = document.getElementById('expiration-modal');
    const noneRadio = document.getElementById('expiration-none');
    const dateRadio = document.getElementById('expiration-date');
    const dateInput = document.getElementById('expiration-date-input');
    const presetRadios = document.querySelectorAll('.expiration-preset');
    const today = new Date();
    const localToday =`${today.getFullYear()}-` + `${String(today.getMonth() + 1).padStart(2, '0')}-` + `${String(today.getDate()).padStart(2, '0')}`;
    dateInput.min = new Date().toISOString().slice(0, 10);
    const error = document.getElementById('expiration-error');

    error.classList.add('hidden');
    error.textContent = '';

    presetRadios.forEach(radio => {
        radio.checked = false;
    });

    if (expiresOn) {
        let matchedPreset = false;

        presetRadios.forEach(radio => {
            const presetDate =
                getExpirationDateFromDays(
                    radio.value
                );

            if (presetDate === expiresOn) {
                radio.checked = true;
                matchedPreset = true;
            }
        });

        if (matchedPreset) {
            dateRadio.checked = false;
            noneRadio.checked = false;
            dateInput.value = '';
        } else {
            dateRadio.checked = true;
            noneRadio.checked = false;
            dateInput.value = expiresOn;
        }

    } else {
        noneRadio.checked = true;
        dateRadio.checked = false;
        dateInput.value = '';
    }

    const modeNote = document.getElementById('expiration-mode-note');
    const extending = mode === 'extend';
    const afterSending = mode === 'set' || extending;

    modal.querySelector('h3').textContent = extending
        ? 'Extend expiration'
        : 'Set expiration';

    const noExpiryLabel = noneRadio.closest('label');

    noneRadio.disabled = afterSending;
    noExpiryLabel?.classList.toggle('hidden', afterSending);

    presetRadios.forEach(radio => {
        const tooSoon = extending && getExpirationDateFromDays(radio.value) <= expiresOn;
        const label = radio.closest('label');

        radio.disabled = tooSoon;
        label?.classList.remove('hidden');
        label?.classList.toggle('opacity-50', tooSoon);
        label?.classList.toggle('cursor-not-allowed', tooSoon);
        label?.classList.toggle('cursor-pointer', !tooSoon);
        label?.classList.toggle('hover:bg-gray-50', !tooSoon);
    });

    const modeHelp = document.getElementById('expiration-mode-help');
    if (modeHelp) {
        modeHelp.classList.toggle('hidden', !afterSending);
        modeHelp.open = false;
    }

    if (extending) {
        const next = new Date(`${expiresOn}T00:00:00Z`);
        next.setUTCDate(next.getUTCDate() + 1);

        dateInput.min = next.toISOString().slice(0, 10);

        dateRadio.checked = true;
        noneRadio.checked = false;

        presetRadios.forEach(radio => {
            radio.checked = false;
        });

        dateInput.value = '';

        if (modeNote) {
            modeNote.textContent = 'Each option sets the expiration date from today. As time passes, shorter options may become available again.';
        }
    }

    if (mode === 'set') {
        dateRadio.checked = true;
        noneRadio.checked = false;

        dateInput.min = getExpirationDateFromDays(1);
        dateInput.value = '';

        if (modeNote) {
            modeNote.textContent =
                'Pending recipients will be notified of the new deadline.';
        }
    }

    updateExpirationInputState();
    modal.classList.remove('hidden');
}

function closeExpirationModal() {
    currentTokenToExpiration = null;

    document
        .getElementById('expiration-modal')
        .classList.add('hidden');
}

document
    .getElementById('confirm-cancel-agreement-btn')
    .addEventListener('click', async function () {

        if (!checkTokenExp()) return;
        if (!currentTokenToCancel) return;

        const token = currentTokenToCancel;
        const btn = this;
        const originalText = btn.textContent;

        btn.textContent = 'Cancelling...';
        btn.disabled = true;

        try {
            const response = await apiFetch(
                `/documents/${token}/cancel`,
                {
                    method: 'PUT'
                }
            );

            if (response.status === 401) {
                await redirectToExpiredLogin(response);
                return;
            }

            const data =
                await response.json().catch(() => ({}));

            if (!response.ok) {
                showToast(
                    data.detail ||
                    'Failed to cancel agreement.',
                    'error'
                );

                return;
            }

            closeCancelAgreementModal();

            showToast(
                'Agreement cancelled successfully.',
                'success'
            );

            refreshCurrentList();

        } catch (error) {
            console.error(error);

            showToast(
                'Failed to cancel agreement.',
                'error'
            );

        } finally {
            btn.textContent = originalText;
            btn.disabled = false;
        }
    });

document
    .getElementById('expiration-none')
    .addEventListener('change', updateExpirationInputState);

document
    .getElementById('expiration-date')
    .addEventListener('change', updateExpirationInputState);

document
    .querySelectorAll('.expiration-preset')
    .forEach(radio => {
        radio.addEventListener(
            'change',
            updateExpirationInputState
        );
    });

document
    .getElementById('save-expiration-btn')
    .addEventListener('click', async function () {

        if (!checkTokenExp()) return;
        if (!currentTokenToExpiration) return;

        const dateRadio =
            document.getElementById('expiration-date');

        const dateInput =
            document.getElementById('expiration-date-input');

        const error =
            document.getElementById('expiration-error');

        error.classList.add('hidden');
        error.textContent = '';

        let expiresOn = null;

        const selectedOption =
            document.querySelector(
                'input[name="document-expiration"]:checked'
            );

        if (!selectedOption) {
            return;
        }

        if (selectedOption.value === 'date') {
            expiresOn = dateInput.value;

            if (!expiresOn) {
                error.textContent =
                    'Please choose an expiration date.';

                error.classList.remove('hidden');
                return;
            }

        } else if (selectedOption.value !== 'none') {
            expiresOn =
                getExpirationDateFromDays(
                    selectedOption.value
                );
        }

        if (
            initialExpirationMode === 'extend' &&
            (!expiresOn || expiresOn <= initialExpirationDate)
        ) {
            error.textContent =
                'Choose a date later than the current expiration.';

            error.classList.remove('hidden');
            return;
        }

        if (
            initialExpirationMode === 'set' &&
            (!expiresOn || expiresOn <= getExpirationDateFromDays(0))
        ) {
            error.textContent = 'Choose a future expiration date.';
            error.classList.remove('hidden');
            return;
        }

        if (expiresOn === initialExpirationDate) {
            showToast('No changes to save.', 'info');
            return;
        }

        const btn = this;
        const originalText = btn.textContent;

        btn.textContent = 'Saving...';
        btn.disabled = true;

        try {
            const response = await apiFetch(
                `/documents/${currentTokenToExpiration}/expiration`,
                {
                    method: 'PUT',
                    body: {
                        expires_on: expiresOn
                    }
                }
            );

            if (response.status === 401) {
                await redirectToExpiredLogin(response);
                return;
            }

            if (!response.ok) {
                const data =
                    await response.json().catch(() => ({}));

                error.textContent =
                    data.detail ||
                    'Failed to update expiration.';

                error.classList.remove('hidden');
                return;
            }

            closeExpirationModal();

            showToast(
                expiresOn
                    ? 'Expiration date updated.'
                    : 'Expiration removed.',
                'success'
            );

            refreshCurrentList();

        } catch (err) {
            console.error(err);

            error.textContent =
                'Failed to update expiration. Please try again.';

            error.classList.remove('hidden');

        } finally {
            btn.textContent = originalText;
            btn.disabled = false;
        }
    });

function renameDocument(token, currentTitle) {
    if (!checkTokenExp()) return;
    currentTokenToRename = token;
    currentTemplateToRename = null;
    document.getElementById('rename-input').value = currentTitle;
    document.getElementById('rename-input').dataset.originalTitle = (currentTitle || '').trim();
    document.getElementById('rename-modal').classList.remove('hidden');
}

function renameTemplate(id, currentTitle) {
    if (!checkTokenExp()) return;
    currentTemplateToRename = id;
    currentTokenToRename = null;
    document.getElementById('rename-input').value = currentTitle;
    document.getElementById('rename-input').dataset.originalTitle = (currentTitle || '').trim();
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

    const renameInput = document.getElementById('rename-input');
    const newTitle = renameInput.value.trim();
    if (!newTitle) return;

    if (newTitle === renameInput.dataset.originalTitle) {
        showToast('No changes to save.', 'info');
        return;
    }

    const btn = this;
    const originalText = btn.innerHTML;
    btn.innerHTML = "Saving...";
    btn.disabled = true;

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
            const data = await res.json().catch(() => ({}));
            showToast(getApiErrorMessage(data.detail, "Failed to rename document."), "error");
        }
    } catch (err) {
        console.error(err);
        showToast("Network error.", "error");
    } finally {
        btn.innerHTML = originalText;
        btn.disabled = false;
    }
});

function closeDeleteModal() {
    if (!checkTokenExp()) return;
    currentTokenToDelete = null;
    currentTemplateToDelete = null;
    currentPermanentDeleteToken = null;
    currentSignerToRemove = null;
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
        if (currentSignerToRemove) {
            const res = await apiFetch(`/documents/${currentSignersDocToken}/signers/${currentSignerToRemove}`, { method: 'DELETE' });

            if (res.status === 401) { await redirectToExpiredLogin(res); return; }

            if (res.ok) {
                closeDeleteModal();
                await loadSignersList();
                document.getElementById('manage-signers-modal').classList.remove('hidden');
            } else {
                const err = await res.json().catch(() => ({}));
                showToast(err.detail || "Failed to remove signer.", "error");
            }
            
        } else if (currentPermanentDeleteToken) {
            const res = await apiFetch(`/documents/${currentPermanentDeleteToken}/permanent`, { method: 'DELETE' });

            if (res.status === 401) { await redirectToExpiredLogin(res); return; }

            if (res.ok) {
                showToast("Document permanently deleted.", "success");
                closeDeleteModal();
                loadTrash();
            } else {
                showToast("Failed to delete document.", "error");
            }
        }else if (isBulkDelete) {
            const promises = [];
            for (let id of selectedItems) {
                let path;
                if (currentTab === 'agreements') {
                    path = `/documents/${id}`;
                } else if (currentTab === 'templates') {
                    path = `/documents/templates/${id}`;
                } else {
                    path = `/documents/${id}/permanent`;
                }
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

    const modalText = currentTab === 'trash'
        ? `This will permanently delete ${selectedItems.size} item(s) forever. This action cannot be undone.`
        : `Are you sure you want to delete ${selectedItems.size} selected item(s)? This action cannot be undone.`;

    document.querySelector('#delete-modal p').textContent = modalText;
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

async function sendReminderNow(token) {
    if (!checkTokenExp()) return;
    try {
        const res = await apiFetch(`/documents/${token}/send-reminder`, { method: 'POST' });
        if (res.status === 401) { await redirectToExpiredLogin(res); return; }
        const data = await res.json();
        if (res.ok) {
            showToast(data.message || "Reminder sent!", "success");
        } else {
            showToast(data.detail || "Failed to send reminder.", "error");
        }
    } catch (e) {
        showToast("Network error.", "error");
    }
}

async function resendInvitationEmail(token) {
    if (!checkTokenExp()) return;

    try {
        const res = await apiFetch(
            `/documents/${token}/resend-invitation`,
            {
                method: 'POST'
            }
        );

        if (res.status === 401) {
            await redirectToExpiredLogin(res);
            return;
        }

        const data = await res.json().catch(() => ({}));

        if (res.ok) {
            showToast(
                data.message || 'Invitation resent!',
                'success'
            );
        } else {
            showToast(
                data.detail || 'Failed to resend invitation.',
                'error'
            );
        }
    } catch (error) {
        console.error(error);

        showToast(
            'Network error.',
            'error'
        );
    }
}

function permanentlyDeleteDocument(token) {
    if (!checkTokenExp()) return;
    isBulkDelete = false;
    currentPermanentDeleteToken = token;
    document.querySelector('#delete-modal p').textContent = "This will permanently delete the document forever. This action cannot be undone.";
    document.getElementById('delete-modal').classList.remove('hidden');
}

function deleteTemplate(id, hasSignaturePosition) {
    if (!checkTokenExp()) return;
    isBulkDelete = false;
    currentTemplateToDelete = id;
    currentTokenToDelete = null;

    const modalText = hasSignaturePosition
        ? "This template has a saved signature position. Deleting it will also remove that setting permanently. Are you sure?"
        : "Are you sure you want to delete this template? This action cannot be undone.";

    document.querySelector('#delete-modal p').textContent = modalText;
    document.getElementById('delete-modal').classList.remove('hidden');
}

let currentDocumentUrl = "";

function openShareModal(token, paymentAmount = null) {
    if (!checkTokenExp()) return;
    currentDocumentUrl = `${window.location.origin}/sign.html?token=${token}`;
    document.getElementById('share-modal').classList.remove('hidden');

    document.getElementById('client-email-input').value = "";
    document.getElementById('email-error-msg').classList.add('hidden');
    document.getElementById('email-success-msg').classList.add('hidden');

    const paymentNote = document.getElementById('share-payment-note');
    const paymentNoteText = document.getElementById('share-payment-note-text');

    if (paymentAmount !== null) {
        paymentNoteText.textContent =
            `The payment amount (${paymentAmount}) and description cannot be changed after sending this agreement.`;
    } else {
        paymentNoteText.textContent =
            'Payment requests cannot be added after sending this agreement.';
    }

    paymentNote.classList.toggle(
        'hidden',
        paymentAmount === null && userPlan !== 'pro'
    );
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

            refreshCurrentList();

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

let currentPreviewToken = null;
let currentPreviewActivityLoaded = false;

function formatActivityDate(value) {
    if (!value) {
        return '';
    }

    let dateValue = value;

    if (
        !dateValue.endsWith('Z') &&
        !dateValue.includes('+')
    ) {
        dateValue += 'Z';
    }

    const date = new Date(dateValue);

    if (isNaN(date.getTime())) {
        return '';
    }

    return date.toLocaleString(
        'en-US',
        {
            month: 'short',
            day: 'numeric',
            year: 'numeric',
            hour: '2-digit',
            minute: '2-digit',
            hour12: true
        }
    );
}

function escapeActivityText(value) {
    return String(value ?? '')
        .replace(/&/g, '&amp;')
        .replace(/</g, '&lt;')
        .replace(/>/g, '&gt;')
        .replace(/"/g, '&quot;')
        .replace(/'/g, '&#039;');
}

function getActivityLabel(eventType) {
    const labels = {
        sent: 'Sent to',
        invitation_resent: 'Invitation resent to',
        opened: 'Opened by',
        declined: 'Declined by',
        reminder_sent: 'Reminder sent to',
        signed: 'Signed by',
        electronic_signature_consent: 'Electronic signature agreed by',
        expiration_updated: 'Expiration updated by',
        expiration_notice_sent: 'Expiration notice sent to',
    };

    return labels[eventType] || 'Activity';
}

function renderActivityTimeline(activities) {
    const list =
        document.getElementById(
            'preview-activity-list'
        );

    const empty =
        document.getElementById(
            'preview-activity-empty'
        );

    list.innerHTML = '';

    if (
        !Array.isArray(activities) ||
        activities.length === 0
    ) {
        empty.classList.remove('hidden');
        return;
    }

    empty.classList.add('hidden');

    list.innerHTML = activities
        .map((activity, index) => {

            const isLast =
                index === activities.length - 1;

            const label =
                getActivityLabel(
                    activity.event_type
                );

            const date =
                formatActivityDate(
                    activity.created_at
                );

            const actor = activity.actor_email?.trim() || (activity.event_type === 'opened' ? 'Unknown visitor' : '');
            const actorHtml = actor ? `<p class="text-sm text-gray-500 mt-1">${escapeSecurityHtml(actor)}</p>` : '';
            
            const detailsHtml =
                (activity.event_type === 'declined' ||
                activity.event_type === 'expiration_updated') &&
                activity.details
                    ? `
                        <div class="mt-2 px-3 py-2 bg-gray-50 border border-gray-100 rounded-lg">
                            <p class="text-xs text-gray-600 whitespace-pre-wrap break-words">
                                ${activity.event_type === 'declined'
                                    ? '<span class="font-bold text-gray-700">Reason:</span>'
                                    : ''}
                                ${escapeActivityText(activity.details)}
                            </p>
                        </div>
                    `
                    : '';
            
            return `
                <div class="relative pl-9 ${
                    isLast ? '' : 'pb-7'
                }">

                    ${
                        !isLast
                            ? `
                                <div
                                    class="absolute left-[9px] top-5 bottom-0 w-px bg-gray-200">
                                </div>
                            `
                            : ''
                    }

                    <div
                        class="absolute left-0 top-1 w-5 h-5 rounded-full bg-black border-4 border-white ring-1 ring-gray-200">
                    </div>

                    <div>
                        <p class="text-sm font-bold text-[#1A1A1A]">
                            ${label}
                        </p>

                        ${actorHtml}
                        ${detailsHtml}

                        <p class="text-xs text-gray-400 mt-2">
                            ${date}
                        </p>
                    </div>

                </div>
            `;
        })
        .join('');
}

async function loadPreviewActivity(silent = false) {
    if (
        !currentPreviewToken ||
        currentPreviewActivityLoaded
    ) {
        return;
    }

    const loading =
        document.getElementById(
            'preview-activity-loading'
        );

    const error =
        document.getElementById(
            'preview-activity-error'
        );

    const empty =
        document.getElementById(
            'preview-activity-empty'
        );

    const list =
        document.getElementById(
            'preview-activity-list'
        );

    if (!silent) {
        loading.classList.remove('hidden');
        error.classList.add('hidden');
        empty.classList.add('hidden');
        list.innerHTML = '';
    }

    const requestedToken =
        currentPreviewToken;

    try {
        const response = await apiFetch(
            `/documents/${encodeURIComponent(requestedToken)}/activity`
        );

        if (response.status === 401) {
            await redirectToExpiredLogin(
                response
            );
            return;
        }

        if (!response.ok) {
            throw new Error(
                'Failed to load activity'
            );
        }

        const data =
            await response.json();

        // Modal may have been closed or another
        // document may have been opened meanwhile.
        if (
            currentPreviewToken !== requestedToken
        ) {
            return;
        }

        currentPreviewActivityLoaded = true;

        renderActivityTimeline(
            data.activities || []
        );

    } catch (err) {
        console.error(err);

        if (
            currentPreviewToken === requestedToken
        ) {
            error.classList.remove('hidden');
        }

    } finally {
        if (
            !silent &&
            currentPreviewToken === requestedToken
        ) {
            loading.classList.add('hidden');
        }
    }
}


window.setPreviewTab = async function (tab) {
    const documentTab =
        document.getElementById(
            'preview-document-tab'
        );

    const activityTab =
        document.getElementById(
            'preview-activity-tab'
        );

    const documentPanel =
        document.getElementById(
            'preview-document-panel'
        );

    const activityPanel =
        document.getElementById(
            'preview-activity-panel'
        );

    const activityActive =
        tab === 'activity';

    documentPanel.classList.toggle(
        'hidden',
        activityActive
    );

    activityPanel.classList.toggle(
        'hidden',
        !activityActive
    );

    if (activityActive) {
        activityTab.className =
            'px-4 py-2 rounded-lg text-sm font-bold bg-black text-white shadow-sm transition';

        documentTab.className =
            'px-4 py-2 rounded-lg text-sm font-bold text-gray-500 hover:text-black transition';

        await loadPreviewActivity();

    } else {
        documentTab.className =
            'px-4 py-2 rounded-lg text-sm font-bold bg-black text-white shadow-sm transition';

        activityTab.className =
            'px-4 py-2 rounded-lg text-sm font-bold text-gray-500 hover:text-black transition';
    }
};


window.openPreviewModal = function (
    pdfUrl,
    docTitle,
    secureToken = null
) {
    if (!checkTokenExp()) return;

    currentPreviewToken =
        secureToken || null;

    currentPreviewActivityLoaded = false;

    const iframe =
        document.getElementById(
            'preview-iframe'
        );

    const heading =
        document.getElementById(
            'preview-modal-heading'
        );

    const title =
        document.getElementById(
            'preview-modal-document-title'
        );

    const tabs =
        document.getElementById(
            'preview-tabs'
        );

    iframe.src = pdfUrl;

    heading.textContent =
        secureToken
            ? 'Agreement Details'
            : 'Document Preview';

    title.textContent =
        docTitle
            ? `| ${docTitle}`
            : '';

    // Agreements have Activity.
    // Templates remain simple document previews.
    tabs.classList.toggle(
        'hidden',
        !secureToken
    );

    setPreviewTab('document');

    const modal =
        document.getElementById(
            'preview-modal'
        );

    const content =
        document.getElementById(
            'preview-modal-content'
        );

    modal.classList.remove(
        'pointer-events-none',
        'opacity-0'
    );

    content.classList.remove(
        'scale-95'
    );

    content.classList.add(
        'scale-100'
    );
};


window.closePreviewModal = function () {
    if (!checkTokenExp()) return;

    const modal =
        document.getElementById(
            'preview-modal'
        );

    const content =
        document.getElementById(
            'preview-modal-content'
        );

    modal.classList.add(
        'pointer-events-none',
        'opacity-0'
    );

    content.classList.remove(
        'scale-100'
    );

    content.classList.add(
        'scale-95'
    );

    currentPreviewToken = null;
    currentPreviewActivityLoaded = false;

    setTimeout(() => {
        document.getElementById(
            'preview-iframe'
        ).src = '';

        document.getElementById(
            'preview-activity-list'
        ).innerHTML = '';

        document.getElementById(
            'preview-activity-empty'
        ).classList.add('hidden');

        document.getElementById(
            'preview-activity-error'
        ).classList.add('hidden');

        document.getElementById(
            'preview-activity-loading'
        ).classList.add('hidden');

    }, 300);
};

let sigPositionEntityType = null;
let sigPositionEntityId = null;
let sigPositionLinkedTemplateId = null;
let sigPositionSavedSnapshot = "";
let sigPositionCurrentPage = 1;
let sigPositionTotalPages = 1;
let sigPositionFields = [];

let pdfPositionFields = [];
let pdfPositionSavedSnapshot = "";

let recipientFields = [];
let recipientFieldsSavedSnapshot = "";
let editingRecipientFieldIndex = null;
let sigPositionOnDoneCallback = null;
let pendingSignerInvitationsToken = null;

let draggingFieldIndex = null;
let draggingFieldCollection = null;
let sigPositionSigners = [];
let sigPositionActiveSignerId = null;

const sigPositionModal = document.getElementById('signature-position-modal');
const sigPositionImage = document.getElementById('sig-position-page-image');
const prepareDocumentFieldsTab = document.getElementById('prepare-document-fields-tab');
const prepareRecipientDetailsTab = document.getElementById('prepare-recipient-details-tab');
const prepareDocumentFieldsPanel = document.getElementById('prepare-document-fields-panel');
const prepareRecipientDetailsPanel = document.getElementById('prepare-recipient-details-panel');
const recipientCustomFieldsList = document.getElementById('recipient-custom-fields-list');
const addRecipientFieldBtn = document.getElementById('add-recipient-field-btn');
const recipientFieldForm = document.getElementById('recipient-field-form');
const recipientFieldLabelInput = document.getElementById('recipient-field-label');
const recipientFieldTypeInput = document.getElementById('recipient-field-type');
const recipientFieldRequiredInput = document.getElementById('recipient-field-required');
const recipientFieldLabelTitle = document.getElementById('recipient-field-label-title');
const recipientFieldRequiredText = document.getElementById('recipient-field-required-text');
const recipientFieldCheckboxHelp = document.getElementById('recipient-field-checkbox-help');
const sigPositionHint = document.getElementById('sig-position-hint');
const recipientFieldError = document.getElementById('recipient-field-error');
const confirmRecipientFieldBtn = document.getElementById('confirm-recipient-field-btn');
const cancelRecipientFieldBtn = document.getElementById('cancel-recipient-field-btn');
const preparePageNavigation = document.getElementById('prepare-page-navigation');
const prepareFieldSelect = document.getElementById('prepare-field-select');
const prepareFieldDropdownBtn = document.getElementById('prepare-field-dropdown-btn');
const prepareFieldDropdownLabel = document.getElementById('prepare-field-dropdown-label');
const prepareFieldDropdownMenu = document.getElementById('prepare-field-dropdown-menu');

function renderPrepareFieldDropdown() {

    if (
        !prepareFieldSelect ||
        !prepareFieldDropdownMenu
    ) {
        return;
    }

    const selectedOption =
    prepareFieldSelect.options[
        prepareFieldSelect.selectedIndex
    ];

    if (prepareFieldDropdownLabel) {
        prepareFieldDropdownLabel.textContent =
            selectedOption
                ? selectedOption.textContent
                : 'Select field';
    }

    prepareFieldDropdownMenu.innerHTML = '';

    Array.from(
        prepareFieldSelect.children
    ).forEach(child => {

        // -----------------------------------
        // NORMAL OPTION
        // -----------------------------------

        if (child.tagName === 'OPTION') {

            const button =
                document.createElement('button');

            button.type = 'button';

            button.className =
                'w-full text-left px-4 py-2.5 text-xs font-semibold text-gray-700 hover:bg-gray-50 transition-colors';

            button.textContent =
                child.textContent;

            button.disabled =
                child.disabled;

            if (child.disabled) {
                button.classList.add(
                    'opacity-40',
                    'cursor-not-allowed'
                );
            }

            button.addEventListener(
                'click',
                () => {

                    if (child.disabled) {
                        return;
                    }

                    prepareFieldSelect.value =
                        child.value;

                    prepareFieldDropdownLabel.textContent =
                        child.textContent;

                    prepareFieldDropdownMenu.classList.add(
                        'hidden'
                    );

                    prepareFieldDropdownBtn.setAttribute(
                        'aria-expanded',
                        'false'
                    );

                    prepareFieldSelect.dispatchEvent(
                        new Event(
                            'change',
                            { bubbles: true }
                        )
                    );
                }
            );

            prepareFieldDropdownMenu.appendChild(
                button
            );

            return;
        }


        // -----------------------------------
        // OPTGROUP
        // -----------------------------------

        if (child.tagName === 'OPTGROUP') {

            const separator =
                document.createElement('div');

            separator.className =
                'border-t border-gray-100';

            prepareFieldDropdownMenu.appendChild(
                separator
            );


            const label =
                document.createElement('div');

            label.className =
                'px-4 pt-3 pb-1 text-[10px] font-bold uppercase tracking-wider text-gray-400';

            label.textContent =
                child.label;

            prepareFieldDropdownMenu.appendChild(
                label
            );

            Array.from(
                child.children
            ).forEach(option => {

                const button =
                    document.createElement('button');

                button.title = option.textContent;
                button.type = 'button';

                button.className =
                    'w-full px-4 py-2.5 text-xs font-semibold text-gray-700 hover:bg-gray-50 transition-colors flex items-center justify-between gap-4 text-left';

                const optionLabel =
                    document.createElement('span');

                optionLabel.className =
                    'truncate';

                optionLabel.textContent =
                    option.textContent;

                button.appendChild(
                    optionLabel
                );


                const fieldType =
                    option.dataset.fieldType;

                if (fieldType) {

                    const typeBadge =
                        document.createElement('span');

                    typeBadge.className =
                        'text-[10px] font-semibold text-gray-400 flex-shrink-0';

                    typeBadge.textContent =
                        fieldType.charAt(0).toUpperCase() +
                        fieldType.slice(1);

                    button.appendChild(
                        typeBadge
                    );
                }

                button.disabled =
                    option.disabled;

                if (option.disabled) {
                    button.classList.add(
                        'opacity-40',
                        'cursor-not-allowed'
                    );
                }

                button.addEventListener(
                    'click',
                    () => {

                        if (option.disabled) {
                            return;
                        }

                        prepareFieldSelect.value =
                            option.value;

                        prepareFieldDropdownLabel.textContent =
                            option.textContent;

                        prepareFieldDropdownMenu.classList.add(
                            'hidden'
                        );

                        prepareFieldDropdownBtn.setAttribute(
                            'aria-expanded',
                            'false'
                        );

                        prepareFieldSelect.dispatchEvent(
                            new Event(
                                'change',
                                { bubbles: true }
                            )
                        );
                    }
                );

                prepareFieldDropdownMenu.appendChild(
                    button
                );
            });
        }
    });
}

prepareFieldDropdownBtn?.addEventListener(
    'click',
    () => {

        const isHidden =
            prepareFieldDropdownMenu.classList.contains(
                'hidden'
            );

        prepareFieldDropdownMenu.classList.toggle(
            'hidden'
        );

        prepareFieldDropdownBtn.setAttribute(
            'aria-expanded',
            String(isHidden)
        );
    }
);

document.addEventListener(
    'click',
    (event) => {

        if (
            !prepareFieldDropdownBtn?.contains(event.target) &&
            !prepareFieldDropdownMenu?.contains(event.target)
        ) {
            prepareFieldDropdownMenu?.classList.add(
                'hidden'
            );

            prepareFieldDropdownBtn?.setAttribute(
                'aria-expanded',
                'false'
            );
        }
    }
);

function setPrepareDocumentTab(tab) {
    const documentFieldsActive = tab === 'document';
    
    preparePageNavigation?.classList.toggle(
        'hidden',
        !documentFieldsActive
    );

    prepareDocumentFieldsPanel.classList.toggle(
        'hidden',
        !documentFieldsActive
    );

    prepareRecipientDetailsPanel.classList.toggle(
        'hidden',
        documentFieldsActive
    );

    if (documentFieldsActive) {
        prepareDocumentFieldsTab.className =
            'px-4 py-2 rounded-lg text-sm font-bold bg-black text-white shadow-sm transition';

        prepareRecipientDetailsTab.className =
            'px-4 py-2 rounded-lg text-sm font-bold text-gray-500 hover:text-black transition';
    } else {
        prepareRecipientDetailsTab.className =
            'px-4 py-2 rounded-lg text-sm font-bold bg-black text-white shadow-sm transition';

        prepareDocumentFieldsTab.className =
            'px-4 py-2 rounded-lg text-sm font-bold text-gray-500 hover:text-black transition';
    }
    
    if (documentFieldsActive) {

        requestAnimationFrame(() => {

            if (
                sigPositionImage &&
                sigPositionImage.complete &&
                sigPositionImage.naturalWidth > 0
            ) {
                renderSigPositionMarkers();
            }
        });
    }
}

function getRecipientFieldsSnapshot(fields) {
    return JSON.stringify(
        fields.map(field => ({
            label: field.label.trim(),
            field_type: field.field_type,
            required: !!field.required,
            signer_id: field.signer_id || null
        }))
    );
}

async function saveRecipientFieldsNow(
    {
        editedFieldId = null,
        previousLabel = null
    } = {}
) {

    const basePath =
        sigPositionEntityType === 'template'
            ? `/documents/templates/${sigPositionEntityId}`
            : `/documents/${sigPositionEntityId}`;


    const payload = {
        fields: recipientFields.map(
            field => ({
                id: field.id || null,
                label: field.label,
                field_type: field.field_type,
                required: field.required,
                signer_id:
                    field.signer_id || null
            })
        )
    };


    const response =
        await apiFetch(
            `${basePath}/recipient-fields`,
            {
                method: 'PUT',
                body: payload
            }
        );


    if (response.status === 401) {
        await redirectToExpiredLogin(
            response
        );

        throw new Error(
            'Session expired.'
        );
    }


    if (!response.ok) {

        let message =
            'Failed to save recipient field.';

        try {
            const errorData =
                await response.json();

            if (errorData?.detail) {
                message =
                    errorData.detail;
            }
        } catch (_) {}

        throw new Error(message);
    }


    const savedData =
        await response.json();


    if (
        Array.isArray(
            savedData.fields
        )
    ) {
        recipientFields =
            savedData.fields;
    }


    // -----------------------------------
    // Keep linked template in sync
    // -----------------------------------

    if (
        sigPositionEntityType ===
            'document' &&
        sigPositionLinkedTemplateId
    ) {

        let templateFields = [];

        try {

            const templateResponse =
                await apiFetch(
                    `/documents/templates/${sigPositionLinkedTemplateId}/recipient-fields`
                );

            if (templateResponse.ok) {
                templateFields =
                    await templateResponse.json();
            }

        } catch (_) {}


        const templatePayload = {
            fields:
                recipientFields.map(
                    field => {

                        let templateMatch =
                            null;


                        // If this was a rename,
                        // match the template field
                        // using its OLD label.
                        if (
                            editedFieldId &&
                            field.id ===
                                editedFieldId &&
                            previousLabel
                        ) {

                            templateMatch =
                                templateFields.find(
                                    templateField =>
                                        templateField
                                            .label
                                            .trim()
                                            .toLowerCase() ===
                                        previousLabel
                                            .trim()
                                            .toLowerCase()
                                );
                        }


                        // Normal fields:
                        // match by current label.
                        if (!templateMatch) {

                            templateMatch =
                                templateFields.find(
                                    templateField =>
                                        templateField
                                            .label
                                            .trim()
                                            .toLowerCase() ===
                                        field.label
                                            .trim()
                                            .toLowerCase()
                                );
                        }


                        return {
                            id:
                                templateMatch?.id ||
                                null,

                            label:
                                field.label,

                            field_type:
                                field.field_type,

                            required:
                                field.required,

                            signer_id:
                                null
                        };
                    }
                )
        };


        const templateSaveResponse =
            await apiFetch(
                `/documents/templates/${sigPositionLinkedTemplateId}/recipient-fields`,
                {
                    method: 'PUT',
                    body:
                        templatePayload
                }
            );


        if (!templateSaveResponse.ok) {
            console.error(
                'Failed to sync recipient fields to linked template.'
            );
        }
    }


    recipientFieldsSavedSnapshot =
        getRecipientFieldsSnapshot(
            recipientFields
        );


    // Recipient-field deletion may also delete
    // its PDF placement on the backend.
    pdfPositionSavedSnapshot =
        getPdfFieldsSnapshot(
            pdfPositionFields
        );


    renderRecipientFields();
    renderDocumentFieldOptions();
}

function renderRecipientFields() {
    if (!recipientCustomFieldsList) return;

    recipientCustomFieldsList.innerHTML = '';

    if (recipientFields.length === 0) {
        const empty = document.createElement('p');

        empty.className =
            'text-xs text-gray-400 py-2';

        empty.textContent =
            'No custom recipient fields added.';

        recipientCustomFieldsList.appendChild(empty);
        return;
    }

    recipientFields.forEach((field, index) => {

        const row = document.createElement('div');

        row.className =
            'border border-gray-200 rounded-xl px-4 py-3 flex items-center justify-between gap-4 bg-white';

        const left = document.createElement('div');

        const label = document.createElement('p');
        label.className =
            'text-sm font-semibold text-[#1A1A1A]';

        label.textContent = field.label;

        const meta = document.createElement('p');
        meta.className =
            'text-xs text-gray-400 mt-0.5';

        const typeName =
            field.field_type.charAt(0).toUpperCase() +
            field.field_type.slice(1);

        if (field.field_type === 'checkbox') {

            meta.textContent =
                field.required
                    ? 'Checkbox · Must be checked before signing'
                    : 'Checkbox · Optional confirmation';
        } else {

            meta.textContent =
                `${typeName} field · ${field.required ? 'Required' : 'Optional'}`;
        }

        left.appendChild(label);
        left.appendChild(meta);

        const actions =
            document.createElement('div');

        actions.className =
            'flex items-center gap-3 flex-shrink-0';


        const editBtn =
            document.createElement('button');

        editBtn.type = 'button';

        editBtn.className =
            'text-sm font-bold text-gray-500 hover:text-black transition';

        editBtn.textContent = 'Edit';


        editBtn.addEventListener(
            'click',
            () => {
                openRecipientFieldForm(index);
            }
        );
        const removeBtn = document.createElement('button');

        removeBtn.type = 'button';
        removeBtn.className =
            'text-sm font-bold text-red-500 hover:text-red-700 transition';

        removeBtn.textContent = 'Remove';

        removeBtn.addEventListener(
            'click',
            async () => {

                const previousFields =
                    recipientFields.map(
                        field => ({
                            ...field
                        })
                    );


                const previousPdfFields =
                    pdfPositionFields.map(
                        field => ({
                            ...field
                        })
                    );


                const removedField =
                    recipientFields[index];


                recipientFields.splice(
                    index,
                    1
                );


                if (removedField?.id) {

                    pdfPositionFields =
                        pdfPositionFields.filter(
                            placement =>
                                placement
                                    .recipient_field_id !==
                                removedField.id
                        );
                }


                removeBtn.disabled = true;

                const originalText =
                    removeBtn.textContent;

                removeBtn.textContent =
                    'Removing...';


                try {

                    await saveRecipientFieldsNow();


                    // Do NOT call renderSigPositionMarkers()
                    // here because Recipient Details
                    // currently has the PDF panel hidden.


                } catch (error) {

                    recipientFields =
                        previousFields;

                    pdfPositionFields =
                        previousPdfFields;


                    renderRecipientFields();
                    renderDocumentFieldOptions();


                    showToast(
                        error.message ||
                        'Failed to remove recipient field.',
                        'error'
                    );

                } finally {

                    removeBtn.disabled =
                        false;

                    removeBtn.textContent =
                        originalText;
                }
            }
        );

        actions.appendChild(editBtn);
        actions.appendChild(removeBtn);

        row.appendChild(left);
        row.appendChild(actions);

        recipientCustomFieldsList.appendChild(row);
    });
}

function updateRecipientFieldFormForType() {

    const isCheckbox =
        recipientFieldTypeInput?.value === 'checkbox';

    if (recipientFieldLabelTitle) {
        recipientFieldLabelTitle.textContent =
            isCheckbox
                ? 'Confirmation statement'
                : 'Field label';
    }

    if (recipientFieldLabelInput) {
        recipientFieldLabelInput.placeholder =
            isCheckbox
                ? 'e.g. I confirm that the information above is correct'
                : 'e.g. Company Name';
    }

    if (recipientFieldRequiredText) {
        recipientFieldRequiredText.textContent =
            isCheckbox
                ? 'Must be checked'
                : 'Required';
    }

    recipientFieldCheckboxHelp?.classList.toggle(
        'hidden',
        !isCheckbox
    );
}

recipientFieldTypeInput?.addEventListener(
    'change',
    updateRecipientFieldFormForType
);

function openRecipientFieldForm(
    editIndex = null
) {
    editingRecipientFieldIndex =
        editIndex;

    recipientFieldForm?.classList.remove(
        'hidden'
    );

    recipientFieldError?.classList.add(
        'hidden'
    );


    // -------------------------
    // EDIT EXISTING FIELD
    // -------------------------

    if (
        editIndex !== null &&
        recipientFields[editIndex]
    ) {
        const field =
            recipientFields[editIndex];

        recipientFieldLabelInput.value =
            field.label || '';

        recipientFieldTypeInput.value =
            field.field_type || 'text';

        recipientFieldRequiredInput.checked =
            Boolean(field.required);

        if (confirmRecipientFieldBtn) {
            confirmRecipientFieldBtn.textContent =
                'Save Changes';
        }

    // -------------------------
    // ADD NEW FIELD
    // -------------------------

    } else {

        editingRecipientFieldIndex = null;

        recipientFieldLabelInput.value = '';

        recipientFieldTypeInput.value =
            'text';

        recipientFieldRequiredInput.checked =
            true;

        if (confirmRecipientFieldBtn) {
            confirmRecipientFieldBtn.textContent =
                'Add Field';
        }
    }


    // Keep your existing checkbox-specific
    // label / help / required text behaviour.
    if (typeof updateRecipientFieldFormForType === 'function') {
        recipientFieldTypeInput.dispatchEvent(new Event('change', { bubbles: true }));
    }


    recipientFieldLabelInput?.focus();
}

function closeRecipientFieldForm() {

    recipientFieldForm?.classList.add(
        'hidden'
    );

    editingRecipientFieldIndex = null;


    if (confirmRecipientFieldBtn) {
        confirmRecipientFieldBtn.textContent =
            'Add Field';
    }


    if (recipientFieldError) {

        recipientFieldError.classList.add(
            'hidden'
        );

        recipientFieldError.textContent =
            '';
    }
}

addRecipientFieldBtn?.addEventListener('click', () => {
    openRecipientFieldForm();
});

cancelRecipientFieldBtn?.addEventListener('click', () => {
    closeRecipientFieldForm();
});

confirmRecipientFieldBtn?.addEventListener(
    'click',
    async () => {

        const label =
            recipientFieldLabelInput
                .value
                .trim();


        if (!label) {

            recipientFieldError.textContent =
                recipientFieldTypeInput.value ===
                'checkbox'
                    ? 'Please enter a confirmation statement.'
                    : 'Please enter a field label.';

            recipientFieldError.classList.remove(
                'hidden'
            );

            return;
        }


        const duplicate =
            recipientFields.some(
                (field, index) =>
                    index !==
                    editingRecipientFieldIndex &&
                    field.label
                        .toLowerCase() ===
                    label.toLowerCase()
            );


        if (duplicate) {

            recipientFieldError.textContent =
                'A field with this label already exists.';

            recipientFieldError.classList.remove(
                'hidden'
            );

            return;
        }

        if (editingRecipientFieldIndex !== null) {
            const existing = recipientFields[editingRecipientFieldIndex];

            if (
                existing &&
                label === existing.label.trim() &&
                recipientFieldTypeInput.value === existing.field_type &&
                recipientFieldRequiredInput.checked === Boolean(existing.required)
            ) {
                showToast('No changes to save.', 'info');
                closeRecipientFieldForm();
                return;
            }
        }

        const previousFields =
            recipientFields.map(
                field => ({
                    ...field
                })
            );


        const previousPdfFields =
            pdfPositionFields.map(
                field => ({
                    ...field
                })
            );


        let editedFieldId = null;
        let previousLabel = null;


        // -------------------------
        // EDIT
        // -------------------------

        if (
            editingRecipientFieldIndex !==
            null
        ) {

            const existingField =
                recipientFields[
                    editingRecipientFieldIndex
                ];


            editedFieldId =
                existingField.id || null;

            previousLabel =
                existingField.label;


            existingField.label =
                label;

            existingField.field_type =
                recipientFieldTypeInput.value;

            existingField.required =
                recipientFieldRequiredInput.checked;


            // Update visible PDF placement label
            // without replacing the field ID.
            if (existingField.id) {

                pdfPositionFields.forEach(
                    placement => {

                        if (
                            placement
                                .recipient_field_id ===
                            existingField.id
                        ) {

                            placement
                                .recipient_field_label =
                                label;
                        }
                    }
                );
            }


        // -------------------------
        // ADD
        // -------------------------

        } else {

            recipientFields.push({
                label,
                field_type:
                    recipientFieldTypeInput.value,

                required:
                    recipientFieldRequiredInput.checked,

                signer_id: null
            });
        }


        const originalText =
            confirmRecipientFieldBtn.textContent;


        confirmRecipientFieldBtn.disabled =
            true;

        confirmRecipientFieldBtn.textContent =
            'Saving...';


        try {

            await saveRecipientFieldsNow({
                editedFieldId,
                previousLabel
            });


            closeRecipientFieldForm();


        } catch (error) {

            // Roll back local state
            recipientFields =
                previousFields;

            pdfPositionFields =
                previousPdfFields;


            renderRecipientFields();
            renderDocumentFieldOptions();


            recipientFieldError.textContent =
                error.message ||
                'Failed to save recipient field.';

            recipientFieldError.classList.remove(
                'hidden'
            );

        } finally {

            confirmRecipientFieldBtn.disabled =
                false;


            if (
                !recipientFieldForm
                    .classList
                    .contains('hidden')
            ) {

                confirmRecipientFieldBtn.textContent =
                    originalText;

            }
        }
    }
);

prepareDocumentFieldsTab?.addEventListener('click', () => {
    setPrepareDocumentTab('document');
});

prepareRecipientDetailsTab?.addEventListener('click', () => {
    setPrepareDocumentTab('recipient');
});

const sigPositionImageWrapper = document.getElementById('sig-position-image-wrapper');
const sigPositionPageInfo = document.getElementById('sig-position-page-info');
const sigPositionPrevBtn = document.getElementById('sig-position-prev-page');
const sigPositionNextBtn = document.getElementById('sig-position-next-page');
const saveSigPositionBtn = document.getElementById('save-sig-position-btn');
const skipSigPositionBtn = document.getElementById('skip-sig-position-btn');
const closeSigPositionBtn = document.getElementById('close-sig-position-modal-btn');

const BOX_WIDTH_PT = 160;
const SIGNATURE_HEIGHT_PT = 40;
const NAME_LABEL_HEIGHT_PT = 16;
const TOTAL_HEIGHT_PT = SIGNATURE_HEIGHT_PT + NAME_LABEL_HEIGHT_PT;
const PREVIEW_DPI = 150;

function getMarkerSizePx() {
    const rect = sigPositionImage.getBoundingClientRect();
    const scaleX = rect.width / sigPositionImage.naturalWidth;
    const scaleY = rect.height / sigPositionImage.naturalHeight;
    const ptToPx = PREVIEW_DPI / 72;
    return {
        w: BOX_WIDTH_PT * ptToPx * scaleX,
        h: TOTAL_HEIGHT_PT * ptToPx * scaleY,
        sigH: SIGNATURE_HEIGHT_PT * ptToPx * scaleY
    };
}

function getDocumentFieldMarkerSizePx(fieldType) {

    if (fieldType === 'signature') {
        return getMarkerSizePx();
    }

    const rect =
        sigPositionImage.getBoundingClientRect();

    const scaleX =
        rect.width /
        sigPositionImage.naturalWidth;

    const scaleY =
        rect.height /
        sigPositionImage.naturalHeight;

    const ptToPx =
        PREVIEW_DPI / 72;


    // Initials is intentionally smaller.
    const widthPt =
        fieldType === 'initials'
            ? 80
            : 140;

    const heightPt = 28;

    return {
        w:
            widthPt *
            ptToPx *
            scaleX,

        h:
            heightPt *
            ptToPx *
            scaleY
    };
}

function getFieldsSnapshot(fields) {
    return JSON.stringify(
        fields
            .map(f => ({
                page: f.page,
                x: Math.round(f.x * 10000) / 10000,
                y: Math.round(f.y * 10000) / 10000,
                signer_id: f.signer_id || null
            }))
            .sort((a, b) => a.page - b.page || a.x - b.x || a.y - b.y || String(a.signer_id).localeCompare(String(b.signer_id)))
    );
}

function getPdfFieldsSnapshot(fields) {
    return JSON.stringify(
        fields
            .map(field => ({
                page: field.page,

                x:
                    Math.round(field.x * 10000) /
                    10000,

                y:
                    Math.round(field.y * 10000) /
                    10000,

                field_type:
                    field.field_type,

                recipient_field_id:
                    field.recipient_field_id || null,

                recipient_field_label:
                    field.recipient_field_label || null,

                signer_id:
                    field.signer_id || null
            }))
            .sort((a, b) =>
                a.page - b.page ||
                a.x - b.x ||
                a.y - b.y ||
                String(a.field_type).localeCompare(
                    String(b.field_type)
                ) ||
                String(
                    a.recipient_field_id
                ).localeCompare(
                    String(b.recipient_field_id)
                ) ||
                String(a.signer_id).localeCompare(
                    String(b.signer_id)
                )
            )
    );
}

function updateDocumentFieldHint() {

    if (!sigPositionHint || !prepareFieldSelect) {
        return;
    }

    const selectedValue =
        prepareFieldSelect.value;

    if (!selectedValue) {

        sigPositionHint.textContent =
            'Select a field above before placing it on the document.';

        return;
    }

    if (
        selectedValue &&
        selectedValue.startsWith('recipient:')
    ) {

        const recipientFieldId =
            Number(
                selectedValue.split(':')[1]
            );

        const recipientField =
            recipientFields.find(
                field =>
                    Number(field.id) ===
                    recipientFieldId
            );

        if (
            recipientField?.field_type ===
            'checkbox'
        ) {
            sigPositionHint.textContent = 'Place this confirmation field where the checkbox and statement should appear in the PDF.';
            return;
        }
    }

    sigPositionHint.textContent =
        'Select a field, then click on the document to place it. Drag to move it. Click × to remove.';
}

prepareFieldSelect?.addEventListener(
    'change',
    updateDocumentFieldHint
);

function renderDocumentFieldOptions() {
    if (!prepareFieldSelect) return;

    const currentValue =
        prepareFieldSelect.value || 'signature';

    prepareFieldSelect.innerHTML = '';

    // -------------------------
    // System fields
    // -------------------------

    const signatureOption =
        document.createElement('option');

    signatureOption.value = 'signature';
    signatureOption.textContent = 'Signature';

    prepareFieldSelect.appendChild(
        signatureOption
    );


    const initialsOption =
        document.createElement('option');

    initialsOption.value = 'initials';
    initialsOption.textContent = 'Initials';

    prepareFieldSelect.appendChild(
        initialsOption
    );


    // -------------------------
    // Recipient Details
    // -------------------------

    const savedRecipientFields =
        recipientFields.filter(
            field => field.id
        );

    if (savedRecipientFields.length > 0) {

        const group =
            document.createElement('optgroup');

        group.label = 'Recipient details';

        savedRecipientFields.forEach(field => {

            const option =
                document.createElement('option');

            option.value =
                `recipient:${field.id}`;

            option.textContent =
                field.label;

            option.dataset.fieldType =
                field.field_type;

            group.appendChild(option);
        });

        prepareFieldSelect.appendChild(
            group
        );
    }


    // New Recipient Detail exists locally
    // but hasn't been saved yet.
    const hasUnsavedRecipientFields =
        recipientFields.some(
            field => !field.id
        );

    if (hasUnsavedRecipientFields) {

        const unsavedOption =
            document.createElement('option');

        unsavedOption.disabled = true;

        unsavedOption.textContent =
            'Save new Recipient Details to place them';

        prepareFieldSelect.appendChild(
            unsavedOption
        );
    }


    // Keep previous selection if it still exists.
    const availableValues =
        Array.from(
            prepareFieldSelect.options
        ).map(
            option => option.value
        );

    if (
        availableValues.includes(currentValue)
    ) {

        prepareFieldSelect.value =
            currentValue;

    } else if (
        currentValue === '' ||
        currentValue?.startsWith('recipient:')
    ) {

        // The previously selected Recipient Detail
        // was removed. Do not silently switch
        // to Signature.
        prepareFieldSelect.value = '';

    } else {

        prepareFieldSelect.value =
            'signature';
    }

    renderPrepareFieldDropdown();
    updateDocumentFieldHint();
}

async function openSignaturePositionModal(entityType, entityId, onDone) {
    sigPositionEntityType = entityType;
    sigPositionEntityId = entityId;
    sigPositionCurrentPage = 1;

    sigPositionFields = [];
    pdfPositionFields = [];

    sigPositionSigners = [];
    sigPositionActiveSignerId = null;
    sigPositionOnDoneCallback = onDone;
    saveSigPositionBtn.disabled = false;

    const basePath = entityType === 'template' ? `/documents/templates/${entityId}` : `/documents/${entityId}`;

    try {
        const res = await apiFetch(`${basePath}/page-count`);
        sigPositionTotalPages = res.ok ? (await res.json()).page_count : 1;
    } catch (e) {
        sigPositionTotalPages = 1;
    }

    try {
        const posRes = await apiFetch(`${basePath}/signature-positions`);
        if (posRes.ok) sigPositionFields = await posRes.json();
    } catch (e) {}

    try {

        const fieldsRes = await apiFetch(`${basePath}/document-fields`);

        if (fieldsRes.ok) {
            pdfPositionFields =
                await fieldsRes.json();
        }

    } catch (e) {

        console.error(
            'Failed to load document fields:',
            e
        );
    }

    sigPositionSavedSnapshot = getFieldsSnapshot(sigPositionFields);
    pdfPositionSavedSnapshot = getPdfFieldsSnapshot(pdfPositionFields);

    if (entityType === 'document') {
        try {
            const signersRes = await apiFetch(`/documents/${entityId}/signers`);
            if (signersRes.ok) sigPositionSigners = await signersRes.json();
        } catch (e) {}
    }

    renderSignerSelector();

    setPrepareDocumentTab('document');

    sigPositionModal.classList.remove('hidden');
    loadSigPositionPage(1);

    recipientFields = [];

    try {
        const fieldsRes =
            await apiFetch(`${basePath}/recipient-fields`);

        if (fieldsRes.ok) {
            recipientFields =
                await fieldsRes.json();
        }
    } catch (e) {
        console.error(
            'Failed to load recipient fields:',
            e
        );
    }

    recipientFieldsSavedSnapshot =
        getRecipientFieldsSnapshot(recipientFields);

    renderRecipientFields();
    renderDocumentFieldOptions();

    closeRecipientFieldForm();
}

function renderSignerSelector() {
    const selectorEl = document.getElementById('sig-position-signer-selector');

    if (sigPositionSigners.length < 2) {
        selectorEl.classList.add('hidden');
        sigPositionActiveSignerId = sigPositionSigners.length === 1 ? sigPositionSigners[0].id : null;
        return;
    }

    if (!sigPositionActiveSignerId || !sigPositionSigners.find(s => s.id === sigPositionActiveSignerId)) {
        sigPositionActiveSignerId = sigPositionSigners[0].id;
    }

    selectorEl.classList.remove('hidden');
    selectorEl.innerHTML = `<span class="text-xs font-semibold text-gray-500">Placing for:</span>` +
        sigPositionSigners.map((signer, index) => {
            const color = getSignerColor(index);
            const isActive = signer.id === sigPositionActiveSignerId;
            return `
                <button ${fsAction('setActiveSigner', signer.id)} class="flex items-center gap-1.5 px-2.5 py-1 rounded-lg text-xs font-semibold transition" style="background-color: ${color}1A; color: ${color}; border: 2px solid ${isActive ? color : 'transparent'}; opacity: ${isActive ? '1' : '0.55'};">
                    <span class="w-2 h-2 rounded-full" style="background-color: ${color};"></span>
                    ${escapeSecurityHtml(signer.name || signer.email)}
                </button>
            `;
        }).join('');
}

function setActiveSigner(signerId) {
    sigPositionActiveSignerId = signerId;
    renderSignerSelector();
}

function closeSignaturePositionModal(saved = false) {
    sigPositionModal.classList.add('hidden');

    if (sigPositionOnDoneCallback) {
        const cb = sigPositionOnDoneCallback;
        sigPositionOnDoneCallback = null;
        cb(saved);
    }
}

function updateSigPositionPager() {
    sigPositionPageInfo.textContent = `Page ${sigPositionCurrentPage} of ${sigPositionTotalPages}`;
    sigPositionPrevBtn.disabled = sigPositionCurrentPage <= 1;
    sigPositionNextBtn.disabled = sigPositionCurrentPage >= sigPositionTotalPages;
}

function updateSigPositionSaveState() {
    const signatureSnapshot =
        getFieldsSnapshot(sigPositionFields);

    const pdfSnapshot =
        getPdfFieldsSnapshot(pdfPositionFields);

    const hasChanges =
        signatureSnapshot !== sigPositionSavedSnapshot ||
        pdfSnapshot !== pdfPositionSavedSnapshot;

    const preparingInvitations = Boolean(
        pendingSignerInvitationsToken &&
        sigPositionEntityType === 'document' &&
        String(sigPositionEntityId) ===
            String(pendingSignerInvitationsToken)
    );

    const note =
        document.getElementById('multi-signer-spots-hint');

    if (preparingInvitations) {
        const missing = sigPositionSigners.filter(signer =>
            !sigPositionFields.some(field =>
                String(field.signer_id) === String(signer.id)
            )
        );

        if (note) {
            const missingSpots =
                sigPositionSigners.length < 2 || missing.length > 0;

            note.textContent =
                sigPositionSigners.length < 2
                    ? 'Could not load signers. Please try again.'
                    : missing.length > 0
                        ? 'Each signer needs a signature spot.'
                        : '';

            note.classList.toggle('hidden', !missingSpots);
        }

        saveSigPositionBtn.disabled =
            sigPositionSigners.length < 2 ||
            missing.length > 0;

        saveSigPositionBtn.textContent =
            'Save & Send Invitations';

        return;
    }

    if (note) {
        note.classList.add('hidden');
        note.textContent = '';
    }

    saveSigPositionBtn.disabled = !hasChanges;

    const totalFields =
        sigPositionFields.length +
        pdfPositionFields.length;

    saveSigPositionBtn.textContent =
        totalFields > 0
            ? `Save Fields (${totalFields})`
            : 'Save Fields';
}

function loadSigPositionPage(pageNum) {
    sigPositionCurrentPage = pageNum;
    sigPositionImage.onload = () => renderSigPositionMarkers();
    const basePath = sigPositionEntityType === 'template' ? `/documents/templates/${sigPositionEntityId}` : `/documents/${sigPositionEntityId}`;
    sigPositionImage.src = `${API_URL}${basePath}/preview-image?page=${pageNum}`;
    updateSigPositionPager();
    updateSigPositionSaveState();
}

function updateOrphanWarning() {
    const warningEl =
        document.getElementById(
            'sig-position-orphan-warning'
        );

    if (!warningEl) return;

    if (sigPositionSigners.length === 0) {
        warningEl.classList.add('hidden');
        return;
    }

    const allFields = [
        ...sigPositionFields,
        ...pdfPositionFields
    ];

    const orphanCount =
        allFields.filter(
            field =>
                !sigPositionSigners.some(
                    signer =>
                        signer.id === field.signer_id
                )
        ).length;

    if (orphanCount > 0) {
        warningEl.textContent =
            `⚠️ ${orphanCount} document field(s) aren't assigned to any signer and won't be used.`;

        warningEl.classList.remove('hidden');
    } else {
        warningEl.classList.add('hidden');
    }
}

function renderSigPositionMarkers() {

    sigPositionImageWrapper
        .querySelectorAll('.sig-field-marker')
        .forEach(el => el.remove());


    const rect =
        sigPositionImage.getBoundingClientRect();

    const wrapperRect =
        sigPositionImageWrapper.getBoundingClientRect();

    const offsetLeft =
        rect.left - wrapperRect.left;

    const offsetTop =
        rect.top - wrapperRect.top;


    function createMarker(
        field,
        index,
        collection,
        displayLabel
    ) {

        if (
            field.page !==
            sigPositionCurrentPage
        ) {
            return;
        }


        const signerIndex =
            sigPositionSigners.findIndex(
                signer =>
                    signer.id ===
                    field.signer_id
            );


        const isOrphan =
            sigPositionSigners.length > 0 &&
            signerIndex < 0;


        const color =
            isOrphan
                ? '#9ca3af'
                : signerIndex >= 0
                    ? getSignerColor(
                        signerIndex
                    )
                    : '#2563eb';


        const fieldType =
            collection === 'signature'
                ? 'signature'
                : field.field_type;


        const {
            w: markerW,
            h: markerH
        } =
            getDocumentFieldMarkerSizePx(
                fieldType
            );


        const marker =
            document.createElement('div');


        marker.className =
            'sig-field-marker absolute rounded flex flex-col items-center justify-center';


        marker.style.width =
            `${markerW}px`;

        marker.style.height =
            `${markerH}px`;

        marker.style.left =
            `${
                offsetLeft +
                field.x * rect.width
            }px`;

        marker.style.top =
            `${
                offsetTop +
                field.y * rect.height
            }px`;

        marker.style.cursor =
            'grab';

        marker.style.border =
            `2px ${
                isOrphan
                    ? 'dashed'
                    : 'solid'
            } ${color}`;

        marker.style.backgroundColor =
            `${color}1A`;


        marker.dataset.index =
            index;

        marker.dataset.collection =
            collection;


        // -------------------------
        // Signature marker
        // -------------------------

        if (collection === 'signature') {

            const signatureHeight =
                getMarkerSizePx().sigH;


            const signatureArea =
                document.createElement('div');

            signatureArea.className =
                'flex-grow w-full flex items-center justify-center border-b pointer-events-none';

            signatureArea.style.borderColor =
                `${color}66`;


            const signatureText =
                document.createElement('span');

            signatureText.className =
                'text-[9px] font-bold uppercase tracking-wider';

            signatureText.style.color =
                color;


            if (isOrphan) {
                signatureText.textContent =
                    '⚠ Unassigned';
            } else if (signerIndex >= 0) {

                const signer =
                    sigPositionSigners[
                        signerIndex
                    ];

                signatureText.textContent =
                    signer.name ||
                    signer.email.split('@')[0];

            } else {
                signatureText.textContent =
                    'Signature';
            }


            signatureArea.appendChild(
                signatureText
            );


            const nameArea =
                document.createElement('div');

            nameArea.className =
                'flex items-center justify-center w-full pointer-events-none';

            nameArea.style.height =
                `${
                    markerH -
                    signatureHeight
                }px`;


            const nameText =
                document.createElement('span');

            nameText.className =
                'text-[7px] font-semibold';

            nameText.style.color =
                `${color}B3`;

            nameText.textContent =
                'Name';


            nameArea.appendChild(
                nameText
            );

            marker.appendChild(
                signatureArea
            );

            marker.appendChild(
                nameArea
            );

        } else {

            // -------------------------
            // Initials / Recipient
            // -------------------------

            const recipient =
                field.field_type === 'recipient'
                    ? recipientFields.find(
                        item =>
                            item.id ===
                            field.recipient_field_id
                    )
                    : null;

            const isCheckboxRecipient =
                recipient?.field_type ===
                'checkbox';


            if (isCheckboxRecipient) {

                const checkboxRow =
                    document.createElement('div');

                checkboxRow.className =
                    'w-full px-2 flex items-center justify-center gap-1.5 min-w-0 pointer-events-none';


                const checkboxPreview =
                    document.createElement('span');

                checkboxPreview.className =
                    'w-3 h-3 border flex-shrink-0';

                checkboxPreview.style.borderColor =
                    color;


                const label =
                    document.createElement('span');

                label.className =
                    'text-[9px] font-bold truncate min-w-0 pointer-events-none';

                label.style.color =
                    color;

                label.textContent =
                    isOrphan
                        ? `⚠ ${displayLabel}`
                        : displayLabel;


                checkboxRow.appendChild(
                    checkboxPreview
                );

                checkboxRow.appendChild(
                    label
                );

                marker.appendChild(
                    checkboxRow
                );

            } else {

                const label =
                    document.createElement('span');

                label.className =
                    'text-[9px] font-bold px-2 truncate max-w-full pointer-events-none';

                label.style.color =
                    color;

                label.textContent =
                    isOrphan
                        ? `⚠ ${displayLabel}`
                        : displayLabel;

                marker.appendChild(
                    label
                );
            }

            // Show signer below the field
            // only when multiple signers exist.
            if (
                sigPositionSigners.length > 1 &&
                signerIndex >= 0
            ) {

                const signer =
                    sigPositionSigners[
                        signerIndex
                    ];

                const signerText =
                    document.createElement(
                        'span'
                    );

                signerText.className =
                    'text-[7px] font-semibold opacity-70 pointer-events-none';

                signerText.style.color =
                    color;

                signerText.textContent =
                    signer.name ||
                    signer.email;

                marker.appendChild(
                    signerText
                );
            }
        }


        // -------------------------
        // Remove button
        // -------------------------

        const removeBtn =
            document.createElement(
                'button'
            );

        removeBtn.type =
            'button';

        removeBtn.className =
            'sig-field-remove absolute -top-2 -right-2 w-4 h-4 bg-red-600 text-white rounded-full flex items-center justify-center text-[10px] leading-none hover:bg-red-700';

        removeBtn.textContent =
            '×';


        removeBtn.addEventListener(
            'click',
            e => {

                e.stopPropagation();


                if (
                    collection ===
                    'signature'
                ) {
                    sigPositionFields.splice(
                        index,
                        1
                    );
                } else {
                    pdfPositionFields.splice(
                        index,
                        1
                    );
                }


                renderSigPositionMarkers();
                updateSigPositionSaveState();
            }
        );


        marker.appendChild(
            removeBtn
        );


        marker.addEventListener(
            'mousedown',
            startDragMarker
        );

        marker.addEventListener(
            'touchstart',
            startDragMarker,
            {
                passive: false
            }
        );


        sigPositionImageWrapper
            .appendChild(marker);
    }


    // -------------------------
    // Signatures
    // -------------------------

    sigPositionFields.forEach(
        (field, index) => {

            createMarker(
                field,
                index,
                'signature',
                'Signature'
            );
        }
    );


    // -------------------------
    // Initials / Recipient fields
    // -------------------------

    pdfPositionFields.forEach(
        (field, index) => {

            let label =
                'Document Field';


            if (
                field.field_type ===
                'initials'
            ) {

                label =
                    'Initials';

            } else if (
                field.field_type ===
                'recipient'
            ) {

                const recipient =
                    recipientFields.find(
                        item =>
                            item.id ===
                            field.recipient_field_id
                    );

                label =
                    field.recipient_field_label ||
                    recipient?.label ||
                    'Recipient Field';
            }


            createMarker(
                field,
                index,
                'pdf',
                label
            );
        }
    );


    updateOrphanWarning();
}

function getEventXY(e) {
    if (e.type.includes('touch')) return { x: e.touches[0].clientX, y: e.touches[0].clientY };
    return { x: e.clientX, y: e.clientY };
}

function startDragMarker(e) {

    e.preventDefault();
    e.stopPropagation();

    draggingFieldIndex =
        parseInt(
            e.currentTarget.dataset.index,
            10
        );

    draggingFieldCollection =
        e.currentTarget.dataset.collection;

    e.currentTarget.style.cursor =
        'grabbing';


    document.addEventListener(
        'mousemove',
        onDragMarker
    );

    document.addEventListener(
        'mouseup',
        stopDragMarker
    );

    document.addEventListener(
        'touchmove',
        onDragMarker,
        {
            passive: false
        }
    );

    document.addEventListener(
        'touchend',
        stopDragMarker
    );
}

function onDragMarker(e) {

    if (
        draggingFieldIndex === null ||
        !draggingFieldCollection
    ) {
        return;
    }


    e.preventDefault();


    const marker =
        sigPositionImageWrapper
            .querySelector(
                `.sig-field-marker[data-collection="${draggingFieldCollection}"][data-index="${draggingFieldIndex}"]`
            );


    if (!marker) return;


    const rect =
        sigPositionImage
            .getBoundingClientRect();

    const wrapperRect =
        sigPositionImageWrapper
            .getBoundingClientRect();


    const {
        x: clientX,
        y: clientY
    } =
        getEventXY(e);


    const markerW =
        marker.offsetWidth;

    const markerH =
        marker.offsetHeight;


    const offsetLeft =
        rect.left - wrapperRect.left;

    const offsetTop =
        rect.top - wrapperRect.top;


    let leftPx =
        clientX -
        wrapperRect.left -
        markerW / 2;


    let topPx =
        clientY -
        wrapperRect.top -
        markerH / 2;


    leftPx =
        Math.max(
            offsetLeft,
            Math.min(
                leftPx,
                offsetLeft +
                rect.width -
                markerW
            )
        );


    topPx =
        Math.max(
            offsetTop,
            Math.min(
                topPx,
                offsetTop +
                rect.height -
                markerH
            )
        );


    marker.style.left =
        `${leftPx}px`;

    marker.style.top =
        `${topPx}px`;


    marker.dataset.pendingX =
        (
            (leftPx - offsetLeft) /
            rect.width
        );

    marker.dataset.pendingY =
        (
            (topPx - offsetTop) /
            rect.height
        );
}

function stopDragMarker() {

    if (
        draggingFieldIndex === null ||
        !draggingFieldCollection
    ) {
        return;
    }


    const marker =
        sigPositionImageWrapper
            .querySelector(
                `.sig-field-marker[data-collection="${draggingFieldCollection}"][data-index="${draggingFieldIndex}"]`
            );


    if (
        marker &&
        marker.dataset.pendingX !==
            undefined
    ) {

        const collection =
            draggingFieldCollection ===
            'signature'
                ? sigPositionFields
                : pdfPositionFields;


        const field =
            collection[
                draggingFieldIndex
            ];


        if (field) {

            field.x =
                parseFloat(
                    marker.dataset.pendingX
                );

            field.y =
                parseFloat(
                    marker.dataset.pendingY
                );
        }


        marker.style.cursor =
            'grab';
    }


    draggingFieldIndex =
        null;

    draggingFieldCollection =
        null;


    document.removeEventListener(
        'mousemove',
        onDragMarker
    );

    document.removeEventListener(
        'mouseup',
        stopDragMarker
    );

    document.removeEventListener(
        'touchmove',
        onDragMarker
    );

    document.removeEventListener(
        'touchend',
        stopDragMarker
    );


    updateSigPositionSaveState();
}

sigPositionPrevBtn.addEventListener('click', () => {
    if (sigPositionCurrentPage > 1) loadSigPositionPage(sigPositionCurrentPage - 1);
});
sigPositionNextBtn.addEventListener('click', () => {
    if (sigPositionCurrentPage < sigPositionTotalPages) loadSigPositionPage(sigPositionCurrentPage + 1);
});

sigPositionImageWrapper.addEventListener(
    'click',
    e => {

        if (
            e.target.closest(
                '.sig-field-marker'
            )
        ) {
            return;
        }


        const rect =
            sigPositionImage
                .getBoundingClientRect();


        const clickX =
            e.clientX - rect.left;

        const clickY =
            e.clientY - rect.top;


        if (
            clickX < 0 ||
            clickY < 0 ||
            clickX > rect.width ||
            clickY > rect.height
        ) {
            return;
        }

        const selectedValue =
            prepareFieldSelect?.value;

        if (!selectedValue) {

            showToast(
                'Select a field before placing it on the document.',
                'error'
            );

            return;
        }

        let selectedType =
            'signature';

        let recipientField =
            null;


        // -------------------------
        // Initials
        // -------------------------

        if (
            selectedValue ===
            'initials'
        ) {

            selectedType =
                'initials';
        }


        // -------------------------
        // Recipient Detail
        // -------------------------

        if (
            selectedValue.startsWith(
                'recipient:'
            )
        ) {

            selectedType =
                'recipient';


            const recipientId =
                Number(
                    selectedValue.split(
                        ':'
                    )[1]
                );


            recipientField =
                recipientFields.find(
                    field =>
                        field.id ===
                        recipientId
                );


            if (!recipientField) {

                showToast(
                    'Recipient field not found. Save Recipient Details first.',
                    'error'
                );

                return;
            }


            // If this Recipient Detail is
            // specifically assigned to another
            // signer, don't allow placement.
            if (
                recipientField.signer_id &&
                sigPositionActiveSignerId &&
                recipientField.signer_id !==
                    sigPositionActiveSignerId
            ) {

                showToast(
                    'This Recipient Detail belongs to a different signer.',
                    'error'
                );

                return;
            }
        }


        const {
            w: markerW,
            h: markerH
        } =
            getDocumentFieldMarkerSizePx(
                selectedType
            );


        let relX =
            (
                clickX -
                markerW / 2
            ) /
            rect.width;


        let relY =
            (
                clickY -
                markerH / 2
            ) /
            rect.height;


        relX =
            Math.max(
                0,
                Math.min(
                    relX,
                    1 -
                    markerW /
                    rect.width
                )
            );


        relY =
            Math.max(
                0,
                Math.min(
                    relY,
                    1 -
                    markerH /
                    rect.height
                )
            );


        // -------------------------
        // Signature
        // -------------------------

        if (
            selectedType ===
            'signature'
        ) {

            sigPositionFields.push({
                page:
                    sigPositionCurrentPage,

                x: relX,
                y: relY,

                signer_id:
                    sigPositionActiveSignerId
            });

        } else {

            // -------------------------
            // Initials / Recipient
            // -------------------------

            pdfPositionFields.push({

                page:
                    sigPositionCurrentPage,

                x: relX,
                y: relY,

                signer_id:
                    sigPositionActiveSignerId,

                field_type:
                    selectedType,

                recipient_field_id:
                    recipientField
                        ? recipientField.id
                        : null,

                recipient_field_label:
                    recipientField
                        ? recipientField.label
                        : null
            });
        }


        renderSigPositionMarkers();
        updateSigPositionSaveState();
    }
);

window.addEventListener('resize', () => {
    if (!sigPositionModal.classList.contains('hidden')) renderSigPositionMarkers();
});

saveSigPositionBtn.addEventListener(
    'click',
    async () => {

        const originalText =
            saveSigPositionBtn.textContent;


        saveSigPositionBtn.textContent =
            'Saving...';

        saveSigPositionBtn.disabled =
            true;


        const basePath =
            sigPositionEntityType ===
            'template'
                ? `/documents/templates/${sigPositionEntityId}`
                : `/documents/${sigPositionEntityId}`;


        const signaturePayload = {
            positions:
                sigPositionFields.map(
                    field => ({
                        page:
                            field.page,

                        x:
                            field.x,

                        y:
                            field.y,

                        signer_id:
                            field.signer_id ||
                            null
                    })
                )
        };


        const pdfFieldsPayload = {
            fields:
                pdfPositionFields.map(
                    field => ({

                        page:
                            field.page,

                        x:
                            field.x,

                        y:
                            field.y,

                        field_type:
                            field.field_type,

                        recipient_field_id:
                            field.recipient_field_id ||
                            null,

                        recipient_field_label:
                            field.recipient_field_label ||
                            null,

                        signer_id:
                            field.signer_id ||
                            null
                    })
                )
        };


        try {

            // -------------------------
            // Save signatures
            // -------------------------

            const signatureResponse =
                await apiFetch(
                    `${basePath}/signature-positions`,
                    {
                        method: 'PUT',
                        body:
                            signaturePayload
                    }
                );


            if (
                signatureResponse.status ===
                401
            ) {
                await redirectToExpiredLogin(
                    signatureResponse
                );
                return;
            }


            if (
                !signatureResponse.ok
            ) {
                throw new Error(
                    'Failed to save signature positions'
                );
            }


            // -------------------------
            // Save Initials +
            // Recipient placements
            // -------------------------

            const fieldsResponse =
                await apiFetch(
                    `${basePath}/document-fields`,
                    {
                        method: 'PUT',
                        body:
                            pdfFieldsPayload
                    }
                );


            if (
                fieldsResponse.status ===
                401
            ) {
                await redirectToExpiredLogin(
                    fieldsResponse
                );
                return;
            }


            if (!fieldsResponse.ok) {

                let errorMessage =
                    'Failed to save document fields';

                try {
                    const errorData =
                        await fieldsResponse.json();

                    if (errorData.detail) {
                        errorMessage =
                            errorData.detail;
                    }
                } catch (_) {}

                throw new Error(
                    errorMessage
                );
            }


            // -------------------------
            // Sync back to linked
            // template when necessary
            // -------------------------

            if (
                sigPositionLinkedTemplateId
            ) {

                try {

                    await apiFetch(
                        `/documents/templates/${sigPositionLinkedTemplateId}/signature-positions`,
                        {
                            method:
                                'PUT',

                            body: {
                                positions:
                                    sigPositionFields.map(
                                        field => ({
                                            page:
                                                field.page,

                                            x:
                                                field.x,

                                            y:
                                                field.y
                                        })
                                    )
                            }
                        }
                    );


                    await apiFetch(
                        `/documents/templates/${sigPositionLinkedTemplateId}/document-fields`,
                        {
                            method:
                                'PUT',

                            body: {
                                fields:
                                    pdfPositionFields.map(
                                        field => ({

                                            page:
                                                field.page,

                                            x:
                                                field.x,

                                            y:
                                                field.y,

                                            field_type:
                                                field.field_type,

                                            // Document IDs cannot
                                            // be used for Template
                                            // Recipient Fields.
                                            recipient_field_id:
                                                null,

                                            recipient_field_label:
                                                field.recipient_field_label ||
                                                null,

                                            signer_id:
                                                null
                                        })
                                    )
                            }
                        }
                    );

                } catch (e) {

                    console.error(
                        'Failed to sync document fields to template:',
                        e
                    );
                }
            }


            // -------------------------
            // Success
            // -------------------------

            const totalFields =
                sigPositionFields.length +
                pdfPositionFields.length;


            if (totalFields > 0) {

                showToast(
                    `${totalFields} document field(s) saved!`,
                    'success'
                );

            } else {

                showToast(
                    'All document fields removed.',
                    'success'
                );
            }


            sigPositionSavedSnapshot =
                getFieldsSnapshot(
                    sigPositionFields
                );


            pdfPositionSavedSnapshot =
                getPdfFieldsSnapshot(
                    pdfPositionFields
                );


            closeSignaturePositionModal(true);


        } catch (e) {

            console.error(
                'Failed to save document fields:',
                e
            );


            showToast(
                e.message ||
                'Failed to save document fields.',
                'error'
            );


            saveSigPositionBtn.textContent =
                originalText;

            updateSigPositionSaveState();
        }
    }
);

skipSigPositionBtn.addEventListener('click', closeSignaturePositionModal);
closeSigPositionBtn.addEventListener('click', closeSignaturePositionModal);

let currentPage = 1;
const limitPerPage = 6;
let searchQuery = "";
let searchTimeout = null;

const listContainer = document.getElementById("all-agreements-list");
const paginationControls = document.getElementById("pagination-controls");
const prevBtn = document.getElementById("prev-page");
const nextBtn = document.getElementById("next-page");

// List: rounded only at the top
listContainer.style.borderTopLeftRadius = "1rem";
listContainer.style.borderTopRightRadius = "1rem";
listContainer.style.borderBottomLeftRadius = "0";
listContainer.style.borderBottomRightRadius = "0";

// Pagination: rounded only at the bottom
paginationControls.style.borderTopLeftRadius = "0";
paginationControls.style.borderTopRightRadius = "0";
paginationControls.style.borderBottomLeftRadius = "1rem";
paginationControls.style.borderBottomRightRadius = "1rem";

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
    } else if (currentTab === 'templates') {
        loadAllTemplates();
    } else {
        loadTrash();
    }
}

let currentPaymentToken = null;
let currentPaymentData = null;
let currentPaymentCurrency = null;

function setPaymentCurrency(currency, minimumAmount = null) {
    const code = String(currency || '').toUpperCase();

    if (!/^[A-Z]{3}$/.test(code)) {
        throw new Error('Could not determine your Stripe payment currency.');
    }

    currentPaymentCurrency = code;

    const input = document.getElementById('payment-amount-input');
    const label = document.getElementById('payment-currency-label');
    const factor = paymentCurrencyFactor(code);
    const wholeOnly = factor === 1 || code === 'ISK' || code === 'UGX';

    if (!input || !label) {
        throw new Error('Payment amount controls are unavailable.');
    }

    label.textContent = code;
    input.step = wholeOnly ? '1' : '0.01';
    input.min = minimumAmount != null ? String(minimumAmount) : (wholeOnly ? '1' : '0.01');
    input.max = factor === 1 ? '1000000' : wholeOnly ? '999999' : '999999.99';
    input.placeholder = wholeOnly ? '250' : '250.00';
}

function showPaymentState(stateId) {
    [
        'payment-loading-state',
        'payment-pro-state',
        'payment-connect-state',
        'payment-form-state'
    ].forEach(id => {
        document
            .getElementById(id)
            ?.classList.add('hidden');
    });

    document
        .getElementById(stateId)
        ?.classList.remove('hidden');
}

function resetPaymentRemoveConfirmation() {
    document.getElementById('payment-remove-confirm')
        ?.classList.add('hidden');

    document.getElementById('payment-form-actions')
        ?.classList.remove('hidden');
}

function closePaymentModal() {
    resetPaymentRemoveConfirmation();
    currentPaymentToken = null;
    currentPaymentData = null;

    document
        .getElementById('payment-request-modal')
        .classList.add('hidden');
}

function populatePaymentForm(payment, canEdit = false) {
    const amountInput =
        document.getElementById(
            'payment-amount-input'
        );

    const descriptionInput =
        document.getElementById(
            'payment-description-input'
        );

    const count =
        document.getElementById(
            'payment-description-count'
        );

    const removeBtn =
        document.getElementById(
            'remove-payment-btn'
        );

    const saveBtn =
        document.getElementById(
            'save-payment-btn'
        );

    const statusRow =
        document.getElementById(
            'payment-status-row'
        );

    const statusValue =
        document.getElementById(
            'payment-status-value'
        );

    const notice =
        document.getElementById(
            'payment-form-notice'
        );

    const modalTitle =
        document.getElementById(
            'payment-modal-title'
        );

    notice.classList.add('hidden');
    notice.textContent = '';

    if (!payment) {
        modalTitle.textContent =
            'Collect Payment';

        amountInput.value = '';
        descriptionInput.value = '';
        count.textContent = '0';

        amountInput.disabled = false;
        descriptionInput.disabled = false;

        removeBtn.classList.add('hidden');
        statusRow.classList.add('hidden');

        saveBtn.classList.remove('hidden');
        saveBtn.textContent =
            'Add Payment Request';

        return;
    }

    currentPaymentData = payment;
    setPaymentCurrency(payment.currency, payment.minimum_amount);

    modalTitle.textContent =
        payment.status === 'paid'
            ? 'Payment Details'
            : 'Payment Request';

    amountInput.value = (
        Number(payment.amount_cents) / paymentCurrencyFactor(payment.currency)
    ).toFixed(paymentCurrencyFactor(payment.currency) === 1 ? 0 : 2);

    descriptionInput.value =
        payment.description || '';

    count.textContent =
        String(
            descriptionInput.value.length
        );

    statusValue.textContent =
        String(payment.status)
            .charAt(0)
            .toUpperCase()
        + String(payment.status).slice(1);

    statusRow.classList.remove('hidden');

    const locked =
        !canEdit
        || payment.status === 'paid'
        || payment.status === 'processing'
        || userPlan !== 'pro';

    amountInput.disabled = locked;
    descriptionInput.disabled = locked;

    if (
        canEdit
        && payment.status !== 'paid'
        && payment.status !== 'processing'
    ) {
        removeBtn.classList.remove(
            'hidden'
        );
    } else {
        removeBtn.classList.add(
            'hidden'
        );
    }

    if (locked) {
        saveBtn.classList.add('hidden');
    } else {
        saveBtn.classList.remove(
            'hidden'
        );

        saveBtn.textContent =
            'Save Changes';
    }

    if (
        userPlan !== 'pro'
        && payment.status !== 'paid'
    ) {
        notice.textContent =
            'This existing payment request remains active. Upgrade to Pro to edit it.';

        notice.classList.remove(
            'hidden'
        );
    }
}

async function openPaymentModal(token) {
    if (!checkTokenExp()) return;
    resetPaymentRemoveConfirmation();
    currentPaymentToken = token;
    currentPaymentData = null;

    document
        .getElementById(
            'payment-request-modal'
        )
        .classList.remove('hidden');

    showPaymentState(
        'payment-loading-state'
    );

    const errorEl =
        document.getElementById(
            'payment-form-error'
        );

    errorEl.classList.add('hidden');
    errorEl.textContent = '';

    try {
        const paymentResponse =
            await apiFetch(
                `/api/payments/documents/${token}`
            );

        if (paymentResponse.status === 401) {
            await redirectToExpiredLogin(
                paymentResponse
            );
            return;
        }

        if (!paymentResponse.ok) {
            const error =
                await paymentResponse
                    .json()
                    .catch(() => ({}));

            throw new Error(
                error.detail
                || 'Could not load payment details.'
            );
        }

        const paymentResult =
            await paymentResponse.json();

        const payment =
            paymentResult.payment;

        if (!payment && userPlan !== 'pro') {
            showPaymentState(
                'payment-pro-state'
            );
            return;
        }

        if (!payment) {
            const connectResponse =
                await apiFetch(
                    '/api/payments/connect/status'
                );

            if (connectResponse.status === 401) {
                await redirectToExpiredLogin(
                    connectResponse
                );
                return;
            }

            if (!connectResponse.ok) {
                throw new Error(
                    'Could not check Stripe connection.'
                );
            }

            const connectStatus =
                await connectResponse.json();

            if (
                !connectStatus
                    .ready_for_payments
            ) {
                showPaymentState(
                    'payment-connect-state'
                );
                return;
            }
            setPaymentCurrency(connectStatus.currency, connectStatus.minimum_amount);
        }

        populatePaymentForm(payment, paymentResult.can_edit === true);

        showPaymentState(
            'payment-form-state'
        );

    } catch (error) {
        console.error(error);

        showPaymentState(
            'payment-form-state'
        );

        errorEl.textContent =
            error.message
            || 'Could not load payment details.';

        errorEl.classList.remove(
            'hidden'
        );
    }
}

function startStripeConnect() {
    window.location.href = 'settings.html#payment-collection';
}

async function savePaymentRequest() {
    if (
        !currentPaymentToken
        || userPlan !== 'pro'
    ) {
        return;
    }

    const amountInput =
        document.getElementById(
            'payment-amount-input'
        );

    const descriptionInput =
        document.getElementById(
            'payment-description-input'
        );

    const errorEl =
        document.getElementById(
            'payment-form-error'
        );

    const btn =
        document.getElementById(
            'save-payment-btn'
        );

    const amount =
        amountInput.value.trim();

    const amountNumber =
        Number(amount);

    const factor = paymentCurrencyFactor(currentPaymentCurrency);
    const wholeOnly = factor === 1 || ['ISK', 'UGX'].includes(currentPaymentCurrency);
    const validAmount = wholeOnly ? /^\d+$/ : /^\d+(\.\d{1,2})?$/;

    if (!currentPaymentCurrency || !validAmount.test(amount)) {
        errorEl.textContent = wholeOnly
            ? 'Enter a whole-number amount.'
            : 'Enter a valid amount with no more than 2 decimal places.';
        errorEl.classList.remove('hidden');
        return;
    }

    if (
        !Number.isFinite(amountNumber) ||
        amountNumber < Number(amountInput.min) ||
        amountNumber > Number(amountInput.max) ||
        Math.round(amountNumber * factor) > 99999999
    ) {
        errorEl.textContent = `Enter an amount between ${amountInput.min} and ${amountInput.max} ${currentPaymentCurrency}.`;
        errorEl.classList.remove('hidden');
        return;
    }

    errorEl.classList.add('hidden');

    const description = descriptionInput.value.trim() || null;

    if (
        currentPaymentData?.status === 'unpaid' &&
        Math.round(amountNumber * factor) === Number(currentPaymentData.amount_cents) &&
        description === (currentPaymentData.description || null)
    ) {
        showToast('No changes to save.', 'info');
        return;
    }

    const originalText =
        btn.textContent;

    btn.textContent = 'Saving...';
    btn.disabled = true;

    try {
        const response =
            await apiFetch(
                `/api/payments/documents/${currentPaymentToken}`,
                {
                    method: 'PUT',
                    body: {
                        amount: amount,
                        description:
                            descriptionInput
                                .value
                                .trim()
                                || null
                    }
                }
            );

        if (response.status === 401) {
            await redirectToExpiredLogin(
                response
            );
            return;
        }

        const data =
            await response
                .json()
                .catch(() => ({}));

        if (!response.ok) {
            throw new Error(
                data.detail
                || 'Could not save payment request.'
            );
        }

        closePaymentModal();

        showToast(
            'Payment request saved.',
            'success'
        );

        refreshCurrentList();

    } catch (error) {
        errorEl.textContent =
            error.message
            || 'Could not save payment request.';

        errorEl.classList.remove(
            'hidden'
        );

    } finally {
        btn.textContent =
            originalText;

        btn.disabled = false;
    }
}

function removePaymentRequest() {
    if (!currentPaymentToken) return;

    document.getElementById('payment-form-actions')
        .classList.add('hidden');

    document.getElementById('payment-remove-confirm')
        .classList.remove('hidden');

    document.getElementById('confirm-remove-payment-btn')
        .focus();
}

function cancelRemovePaymentRequest() {
    resetPaymentRemoveConfirmation();

    document.getElementById('remove-payment-btn')
        ?.focus();
}

async function confirmRemovePaymentRequest() {
    if (!currentPaymentToken) return;

    const token = currentPaymentToken;
    const btn = document.getElementById(
        'confirm-remove-payment-btn'
    );

    if (btn.disabled) return;

    const errorEl = document.getElementById(
        'payment-form-error'
    );

    const originalText = btn.textContent;

    errorEl.textContent = '';
    errorEl.classList.add('hidden');

    btn.textContent = 'Removing...';
    btn.disabled = true;

    try {
        const response = await apiFetch(
            `/api/payments/documents/${token}`,
            { method: 'DELETE' }
        );

        if (response.status === 401) {
            await redirectToExpiredLogin(response);
            return;
        }

        const data = await response.json()
            .catch(() => ({}));

        if (!response.ok) {
            throw new Error(
                data.detail || 'Could not remove payment request.'
            );
        }

        if (currentPaymentToken === token) {
            closePaymentModal();
        }

        showToast(
            'Payment request removed.',
            'success'
        );

        refreshCurrentList();

    } catch (error) {
        if (currentPaymentToken === token) {
            errorEl.textContent =
                error.message || 'Could not remove payment request.';

            errorEl.classList.remove('hidden');
        }
    } finally {
        btn.textContent = originalText;
        btn.disabled = false;
    }
}

const paymentDescriptionInput =
    document.getElementById(
        'payment-description-input'
    );

if (paymentDescriptionInput) {
    paymentDescriptionInput
        .addEventListener(
            'input',
            () => {
                document
                    .getElementById(
                        'payment-description-count'
                    )
                    .textContent =
                        String(
                            paymentDescriptionInput
                                .value
                                .length
                        );
            }
        );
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

let allDocumentsLoadId = 0;
let allDocumentsListAbortController = null;
let allDocumentsFirstLoad = true;

function beginAllDocumentsLoad(container, loadingText) {
    // Each new list load supersedes the last in-flight list request.
    allDocumentsListAbortController?.abort();
    allDocumentsListAbortController = new AbortController();
    const id = ++allDocumentsLoadId;

    const isInitial = allDocumentsFirstLoad;
    allDocumentsFirstLoad = false;
    container.style.transition = 'opacity 120ms ease';
    container.style.pointerEvents = 'none';

    const timer = setTimeout(() => {
        if (id !== allDocumentsLoadId) return;

        container.classList.remove("items-center", "justify-center");
        container.style.opacity = '0.65';
        container.innerHTML = `<div class="p-12 text-center text-gray-400 font-medium">${loadingText}</div>`;
    }, 180);

    return { id, timer, isInitial, signal: allDocumentsListAbortController.signal };
}

function finishAllDocumentsLoad(container, state, html, centered = false) {
    clearTimeout(state.timer);
    if (state.id !== allDocumentsLoadId) return;

    if (state.isInitial) {
        container.classList.toggle("items-center", centered);
        container.classList.toggle("justify-center", centered);

        container.style.transition = 'opacity 150ms ease';
        container.style.opacity = '0';
        container.innerHTML = html;

        requestAnimationFrame(() => {
            requestAnimationFrame(() => {
                if (state.id !== allDocumentsLoadId) return;
                container.style.opacity = '1';
                container.style.pointerEvents = '';
            });
        });

        return;
    }

    container.style.opacity = '0';

    setTimeout(() => {
        if (state.id !== allDocumentsLoadId) return;

        container.classList.toggle("items-center", centered);
        container.classList.toggle("justify-center", centered);
        container.innerHTML = html;

        requestAnimationFrame(() => {
            if (state.id !== allDocumentsLoadId) return;
            container.style.opacity = '1';
            container.style.pointerEvents = '';
        });
    }, 120);
}

async function loadAllTemplates() {
    const currentReqPage = currentPage;
    const skip = (currentPage - 1) * limitPerPage;
    const loadState = beginAllDocumentsLoad(listContainer, 'Loading templates...');

    try {
        const response = await apiFetch('/documents/templates/all', { signal: loadState.signal });

        if (response.status === 401) {
            clearTimeout(loadState.timer);
            await redirectToExpiredLogin(response);
            return;
        }

        if (!response.ok) throw new Error("Failed to fetch templates");
        let templates = await response.json();

        if (loadState.id !== allDocumentsLoadId) return;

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

            const emptyHtml = `
                <div class="p-12 text-center flex-grow flex flex-col justify-center text-gray-500 font-medium">
                    <svg class="w-12 h-12 text-gray-300 mx-auto mb-4" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M21 21l-6-6m2-5a7 7 0 11-14 0 7 7 0 0114 0z"></path></svg>
                    ${searchQuery ? 'No results found for "' + searchQuery + '"' : 'No templates saved yet.'}
                </div>`;

            paginationControls.classList.add("hidden");
            finishAllDocumentsLoad(listContainer, loadState, emptyHtml, true);
            return;
        }

        listContainer.classList.remove("items-center", "justify-center");

        const templatesHtml = paginatedTemplates.map((tpl, index) => {
            const safeTitle = escapeSecurityHtml(JSON.stringify(tpl.title));
            const previewUrl = `${API_URL}/documents/templates/${tpl.id}/view`;

            let dateString = "Unknown date";
            if (tpl.created_at) {
                let dateStr = tpl.created_at;
                if (!dateStr.endsWith('Z') && !dateStr.includes('+')) dateStr += 'Z';
                const dateObj = new Date(dateStr);
                if (!isNaN(dateObj)) {
                    dateString = dateObj.toLocaleDateString('en-US') + ' ' + dateObj.toLocaleTimeString('en-US', {
                        hour: '2-digit',
                        minute: '2-digit',
                        hour12: true
                    });
                }
            }

            const isChecked = selectedItems.has(String(tpl.id)) ? 'checked' : '';
            const checkboxHtml = isSelectionMode ? `
                <div class="pr-4 flex items-center h-full">
                    <input type="checkbox" value="${tpl.id}" ${fsAction('handleItemSelection', tpl.id)} ${isChecked} class="item-checkbox w-5 h-5 text-black rounded border-gray-300 focus:ring-black cursor-pointer">
                </div>
            ` : '';

            const topRoundedClass =
                index === 0 ? 'rounded-t-2xl' : '';

            return `
                <div id="template-row-${tpl.id}" class="${topRoundedClass} border-b border-gray-100 last:border-0 p-5 flex flex-col sm:flex-row sm:items-center justify-between gap-4 hover:bg-gray-50 transition-all duration-300">
                    ${checkboxHtml}
                    <div class="flex-grow min-w-0">
                        <div class="flex items-center gap-2 mb-1">
                            <span class="text-xs font-bold text-blue-600 tracking-wider uppercase">TEMPLATE</span>
                        </div>
                        <h4 class="text-lg font-bold text-[#1A1A1A] line-clamp-2 break-words" title="${escapeSecurityHtml(tpl.title)}">${escapeSecurityHtml(tpl.title)}</h4>
                        <p class="text-sm text-[#8A857A]">${dateString}</p>
                    </div>
                    <div class="flex items-center gap-2 sm:gap-3 flex-shrink-0">
                        <button ${fsAction('openPreviewModal', previewUrl, tpl.title)} class="px-4 py-2 border border-gray-200 rounded-xl text-sm font-bold text-black hover:bg-gray-50 transition-colors hidden sm:inline-block">
                            Preview
                        </button>
                        <button ${fsAction('useTemplate', tpl.id, tpl.title)} class="px-4 py-2 bg-black text-white rounded-xl text-sm font-bold flex items-center gap-2 hover:bg-gray-800 transition-colors">
                            Use Template
                        </button>
                        <div class="flex items-center gap-1 border-l border-gray-200 pl-2">
                            <div class="relative">
                                <button ${fsAction('toggleMoreMenu', `more-tpl-${tpl.id}`)} class="p-2 text-gray-400 hover:text-black hover:bg-gray-100 rounded-xl transition-colors">
                                    <svg class="w-5 h-5" fill="currentColor" viewBox="0 0 24 24"><circle cx="5" cy="12" r="2"/><circle cx="12" cy="12" r="2"/><circle cx="19" cy="12" r="2"/></svg>
                                </button>
                                <div id="more-tpl-${tpl.id}" class="hidden absolute right-0 top-full mt-1 bg-white border border-gray-200 rounded-xl shadow-lg z-30 min-w-[180px] py-1">
                                    <button ${fsAction('openSignaturePositionModalMenu', `more-tpl-${tpl.id}`, "template", tpl.id)} class="w-full text-left px-4 py-2 text-sm text-gray-700 hover:bg-gray-50 flex items-center gap-2">
                                        <svg class="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M9 12h6m-6 4h6m2 5H7a2 2 0 01-2-2V5a2 2 0 012-2h5.586a1 1 0 01.707.293l5.414 5.414a1 1 0 01.293.707V19a2 2 0 01-2 2z"></path></svg>
                                        Prepare Document
                                    </button>
                                    <button ${fsAction('renameTemplateMenu', `more-tpl-${tpl.id}`, tpl.id, tpl.title)} class="w-full text-left px-4 py-2 text-sm text-gray-700 hover:bg-gray-50 flex items-center gap-2">
                                        <svg class="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M15.232 5.232l3.536 3.536m-2.036-5.036a2.5 2.5 0 113.536 3.536L6.5 21.036H3v-3.572L16.732 3.732z"></path></svg>
                                        Rename
                                    </button>
                                    <div class="border-t border-gray-100 my-1"></div>
                                    <button ${fsAction('deleteTemplateMenu', `more-tpl-${tpl.id}`, tpl.id, tpl.has_signature_position)} class="w-full text-left px-4 py-2 text-sm text-red-600 hover:bg-red-50 flex items-center gap-2">
                                        <svg class="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M19 7l-.867 12.142A2 2 0 0116.138 21H7.862a2 2 0 01-1.995-1.858L5 7m5 4v6m4-6v6m1-10V4a1 1 0 00-1-1h-4a1 1 0 00-1 1v3M4 7h16"></path></svg>
                                        Delete
                                    </button>
                                </div>
                            </div>
                        </div>
                    </div>
                </div>
            `;
        }).join('');
        finishAllDocumentsLoad(listContainer, loadState, templatesHtml);
        paginationControls.classList.remove("hidden");
        pageInfo.textContent = `Page ${currentPage} of ${totalPages}`;
        prevBtn.disabled = currentPage === 1;
        nextBtn.disabled = currentPage === totalPages;

        if (isSelectionMode) updateBulkActionsUI();

    } catch (err) {
        if (err?.name === 'AbortError' || loadState.id !== allDocumentsLoadId) return;
        console.error(err);
        finishAllDocumentsLoad(
            listContainer,
            loadState,
            `<div class="p-12 text-center text-red-500 font-medium">Σφάλμα κατά τη φόρτωση.</div>`,
            true
        );
        paginationControls.classList.add("hidden");
    }
}

async function loadTrash() {
    const currentReqPage = currentPage;
    const skip = (currentPage - 1) * limitPerPage;
    const loadState = beginAllDocumentsLoad(listContainer, 'Loading trash...');

    try {
        const response = await apiFetch('/documents/trash', { signal: loadState.signal });

        if (response.status === 401) {
            await redirectToExpiredLogin(response);
            clearTimeout(loadState.timer);
            return;
        }

        if (!response.ok) throw new Error("Failed to fetch trash");

        let trashedDocs = await response.json();

        if (loadState.id !== allDocumentsLoadId) return;

        if (currentReqPage !== currentPage) return;

        if (searchQuery) {
            const normalizeText = (text) =>
                text.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase();

            const q = normalizeText(searchQuery);
            trashedDocs = trashedDocs.filter(doc => normalizeText(doc.title).includes(q));
        }

        const totalDocs = trashedDocs.length;
        const totalPages = Math.ceil(totalDocs / limitPerPage) || 1;

        if (currentPage > totalPages) {
            currentPage = totalPages;
            loadTrash();
            return;
        }

        const paginatedDocs = trashedDocs.slice(skip, skip + limitPerPage);

        if (paginatedDocs.length === 0) {
            if (currentPage > 1) {
                currentPage--;
                loadTrash();
                return;
            }

            listContainer.classList.add("items-center", "justify-center");
            const emptyHtml = `
                <div class="p-12 text-center flex-grow flex flex-col justify-center text-gray-500 font-medium">
                    <svg class="w-12 h-12 text-gray-300 mx-auto mb-4" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M19 7l-.867 12.142A2 2 0 0116.138 21H7.862a2 2 0 01-1.995-1.858L5 7m5 4v6m4-6v6m1-10V4a1 1 0 00-1-1h-4a1 1 0 00-1 1v3M4 7h16"></path></svg>
                    ${searchQuery ? 'No results found for "' + searchQuery + '"' : 'Trash is empty.'}
                </div>`;

            paginationControls.classList.add("hidden");
            finishAllDocumentsLoad(listContainer, loadState, emptyHtml, true);
            return;
        }

        listContainer.classList.remove("items-center", "justify-center");
        const trashHtml = paginatedDocs
            .map((doc, index) => generateTrashRow(doc, index === 0))
            .join('');

        finishAllDocumentsLoad(listContainer, loadState, trashHtml);

        paginationControls.classList.remove("hidden");
        pageInfo.textContent = `Page ${currentPage} of ${totalPages}`;
        prevBtn.disabled = currentPage === 1;
        nextBtn.disabled = currentPage === totalPages;

        if (isSelectionMode) updateBulkActionsUI();

    } catch (err) {
        if (err?.name === 'AbortError' || loadState.id !== allDocumentsLoadId) return;
        console.error(err);
        finishAllDocumentsLoad(
            listContainer,
            loadState,
            `<div class="p-12 text-center text-red-500 font-medium">Fail loading.</div>`,
            true
        );
        paginationControls.classList.add("hidden");
    }
}

function formatTimeRemaining(deletedAtIso) {
    const deletedDate = new Date(deletedAtIso);
    const expiryDate = new Date(deletedDate.getTime() + 7 * 24 * 60 * 60 * 1000);
    const now = new Date();
    const msLeft = expiryDate - now;

    if (msLeft <= 0) {
        return { label: "Deleting soon", urgent: true, exactDate: expiryDate };
    }

    const hoursLeft = msLeft / (1000 * 60 * 60);
    const daysLeft = Math.floor(hoursLeft / 24);
    const remainderHours = Math.floor(hoursLeft % 24);

    const label = daysLeft >= 1 ? `${daysLeft}d ${remainderHours}h left` : `${remainderHours}h left`;

    return { label, urgent: hoursLeft <= 24, exactDate: expiryDate };
}

function generateTrashRow(doc, isFirst = false) {
    const isSigned = doc.status === 'signed';
    const isCancelled = doc.status === 'cancelled';
    const isDeclined = doc.status === 'declined';
    const isInactive = isCancelled || isDeclined;

    const statusColor = isSigned
        ? 'bg-green-500'
        : isInactive
            ? 'bg-gray-400'
            : 'bg-orange-400';

    const statusTextColor = isSigned
        ? 'text-green-600'
        : isInactive
            ? 'text-gray-500'
            : 'text-orange-500';

    let dateString = "Unknown date";
    if (doc.deleted_at) {
        const dateObj = new Date(doc.deleted_at);
        if (!isNaN(dateObj)) {
            dateString = dateObj.toLocaleDateString('en-US') + ' ' + dateObj.toLocaleTimeString('en-US', {
                hour: '2-digit',
                minute: '2-digit',
                hour12: true
            });
        }
    }

    const timeRemaining = formatTimeRemaining(doc.deleted_at);
    const daysLeftBadge = `<span class="text-[10px] font-bold ${timeRemaining.urgent ? 'text-red-700 bg-red-50 border-red-200' : 'text-gray-500 bg-gray-100 border-gray-200'} px-2 py-0.5 rounded border uppercase tracking-wider">${timeRemaining.label}</span>`;

    const isChecked = selectedItems.has(String(doc.secure_token)) ? 'checked' : '';
    const checkboxHtml = isSelectionMode ? `
        <div class="pr-4 flex items-center h-full">
            <input type="checkbox" value="${doc.secure_token}" ${fsAction('handleItemSelection', doc.secure_token)} ${isChecked} class="item-checkbox w-5 h-5 text-black rounded border-gray-300 focus:ring-black cursor-pointer">
        </div>
    ` : '';

    const topRoundedClass = isFirst ? 'rounded-t-2xl' : '';
    return `
        <div id="trash-row-${doc.secure_token}" class="${topRoundedClass} border-b border-gray-100 last:border-0 p-5 flex flex-col sm:flex-row sm:items-center justify-between gap-4 hover:bg-gray-50 transition-all duration-300">
            ${checkboxHtml}
            <div class="flex-grow min-w-0">
                <div class="flex items-center gap-2 mb-1">
                    <span class="w-2 h-2 rounded-full ${statusColor}"></span>
                    <span class="text-xs font-bold ${statusTextColor} tracking-wider uppercase">${doc.status}</span>
                    ${daysLeftBadge}
                </div>
                <h4 class="text-lg font-bold text-[#1A1A1A] line-clamp-2 break-words">${escapeSecurityHtml(doc.title)}</h4>
                <p class="text-sm text-[#8A857A]">Deleted ${dateString}</p>
            </div>
            <div class="flex items-center gap-2 sm:gap-3 flex-shrink-0">
                <button ${fsAction('restoreDocument', doc.secure_token)} class="px-4 py-2 bg-black text-white rounded-xl text-sm font-bold flex items-center gap-2 hover:bg-gray-800 transition-colors">
                    <svg class="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M4 4v5h.582m15.356 2A8.001 8.001 0 004.582 9m0 0H9m11 11v-5h-.581m0 0a8.003 8.003 0 01-15.357-2m15.357 2H15"></path></svg>
                    Restore
                </button>
                <button ${fsAction('permanentlyDeleteDocument', doc.secure_token)} title="Delete Forever" class="p-2 text-gray-400 hover:text-red-600 hover:bg-red-50 rounded-xl transition-colors">
                    <svg class="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M19 7l-.867 12.142A2 2 0 0116.138 21H7.862a2 2 0 01-1.995-1.858L5 7m5 4v6m4-6v6m1-10V4a1 1 0 00-1-1h-4a1 1 0 00-1 1v3M4 7h16"></path></svg>
                </button>
            </div>
        </div>
    `;
}

async function restoreDocument(token) {
    if (!checkTokenExp()) return;

    try {
        const response = await apiFetch(`/documents/${token}/restore`, { method: 'PUT' });

        if (response.status === 401) {
            await redirectToExpiredLogin(response);
            return;
        }

        if (response.ok) {
            showToast("Document restored successfully.", "success");
            loadTrash();
        } else {
            showToast("Failed to restore document.", "error");
        }
    } catch (err) {
        console.error(err);
        showToast("Network error.", "error");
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
    document.getElementById('use-template-payment-note').classList.toggle('hidden', userPlan !== 'pro');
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

        if (res.status === 429) {
            const errorData = await res.json().catch(() => ({}));

            showToast(errorData.detail || "Account safety limit reached. Please try again later.", "error");

            throw new Error(
                "Limit_Reached"
            );
        }

        if (!res.ok) throw new Error("Failed to create document.");
        const data = await res.json();
        const secureToken = data.secure_token;
        const signUrl = `${window.location.origin}/sign.html?token=${secureToken}`;

        if (nameInput && nameInput !== currentUseTemplateOriginalTitle) {
            await apiFetch(`/documents/${secureToken}/rename`, {
                method: 'PUT',
                body: { new_title: nameInput }
            });
        }

        if (action === 'email') {
            const sendResponse = await apiFetch(`/documents/set-signer/${secureToken}`, {
                    method: 'POST',
                    body: {
                        signer_email: emailInput
                    }
                }
            );

            if (!sendResponse.ok) {
                const errorData =
                    await sendResponse
                        .json()
                        .catch(() => ({}));

                throw new Error(
                    errorData.detail ||
                    'Agreement created, but the invitation email could not be sent.'
                );
            }

            closeUseTemplateModal();

            showInteractiveToast(
                "Agreement created & sent!"
            );
        } else {
            await navigator.clipboard.writeText(signUrl);
            closeUseTemplateModal();
            showInteractiveToast("Agreement created & signing link copied!");
        }

        refreshCurrentList();

    } catch (e) {
        console.error(e);

        if (e.message !== "Limit_Reached") {
            showToast(e.message || "Error processing template.", "error");
        }
    } finally {
        sendBtn.innerHTML = originalSendHtml;
        copyBtn.innerHTML = originalCopyHtml;
        sendBtn.disabled = false; copyBtn.disabled = false;
    }
}

function showInteractiveToast(message) {
    const toast = document.createElement("div");

    toast.className = `fixed top-5 right-5 bg-gray-900 text-white px-6 py-4 rounded-xl shadow-2xl transform transition-all duration-300 translate-y-[-100%] opacity-0 z-50 flex items-center gap-3 cursor-pointer hover:bg-black border border-gray-800`;

    toast.innerHTML = `<svg class="w-6 h-6 text-green-400" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M9 12l2 2 4-4m6 2a9 9 0 11-18 0 9 9 0 0118 0z"></path></svg>`;
    const label = document.createElement('span');
    label.className = 'text-sm';
    label.textContent = String(message ?? '');
    const linkHint = document.createElement('u');
    linkHint.className = 'font-bold ml-1 text-blue-300';
    linkHint.textContent = 'View in Agreements →';
    label.appendChild(linkHint);
    toast.appendChild(label);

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

function getExpirationHtml(expiresOn, isSigned) {
    if (!expiresOn || isSigned) {
        return '';
    }

    const parts = expiresOn.split('-');

    if (parts.length !== 3) {
        return '';
    }

    const year = Number(parts[0]);
    const month = Number(parts[1]);
    const day = Number(parts[2]);

    const displayDate = new Date(
        year,
        month - 1,
        day
    );

    if (isNaN(displayDate.getTime())) {
        return '';
    }

    const todayUtc = new Date()
        .toISOString()
        .slice(0, 10);

    const isExpired =
        todayUtc > expiresOn;

    const currentYear =
        new Date().getUTCFullYear();

    const formattedDate =
        displayDate.toLocaleDateString(
            'en-US',
            {
                month: 'short',
                day: 'numeric',
                ...(year !== currentYear
                    ? { year: 'numeric' }
                    : {})
            }
        );

    return `
        <span class="text-xs ${
            isExpired
                ? 'text-red-500 font-semibold'
                : 'text-gray-400'
        }">
            ${isExpired ? 'Expired' : 'Expires'}
            ${formattedDate}
        </span>
    `;
}

function formatPaymentAmount(payment) {
    return new Intl.NumberFormat(
        'en-US',
        {
            style: 'currency',
            currency:
                payment.currency || 'EUR'
        }
    ).format(
        Number(payment.amount_cents) / paymentCurrencyFactor(payment.currency)
    );
}

function getPaymentChipHtml(
    docData,
    isSigned,
    isInactive,
    isExpired
) {
    const payment = docData.payment;

    if (payment) {
        const status =
            String(
                payment.status || 'unpaid'
            ).toLowerCase();

        const styleMap = {
            paid:
                'bg-green-50 text-green-700 border-green-200',
            processing:
                'bg-blue-50 text-blue-700 border-blue-200',
            failed:
                'bg-red-50 text-red-700 border-red-200',
            refunded:
                'bg-gray-100 text-gray-600 border-gray-200',
            unpaid:
                'bg-amber-50 text-amber-700 border-amber-200'
        };

        const css =
            styleMap[status]
            || styleMap.unpaid;

        const label =
            status.charAt(0).toUpperCase()
            + status.slice(1);

        return `
            <button
                type="button"
                ${fsAction('openPaymentModal', docData.secure_token)}
                class="inline-flex items-center px-2.5 py-1 rounded-lg border text-xs font-bold ${css} hover:opacity-80 transition-opacity whitespace-nowrap"
            >
                ${formatPaymentAmount(payment)} · ${label}
            </button>
        `;
    }

    const canCollect =
        !isSigned
        && !isInactive
        && !isExpired
        && !docData.has_signers
        && !docData.email_sent_at;

    if (!canCollect || userPlan === null) {
        return '';
    }

    if (userPlan !== 'pro') {
        return `
            <button
                type="button"
                ${fsAction('openPaymentModal', docData.secure_token)}
                class="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg border border-gray-200 bg-white text-xs font-bold text-gray-500 hover:text-black hover:border-gray-300 transition-colors whitespace-nowrap"
            >
                <svg class="w-3.5 h-3.5"
                     fill="none"
                     stroke="currentColor"
                     viewBox="0 0 24 24">
                    <path stroke-linecap="round"
                          stroke-linejoin="round"
                          stroke-width="2"
                          d="M12 15v2m-6 4h12a2 2 0 002-2v-6a2 2 0 00-2-2H6a2 2 0 00-2 2v6a2 2 0 002 2zm10-10V7a4 4 0 00-8 0v4h8z">
                    </path>
                </svg>
                Collect payment · Pro
            </button>
        `;
    }

    return `
        <button
            type="button"
            ${fsAction('openPaymentModal', docData.secure_token)}
            class="inline-flex items-center px-2.5 py-1 rounded-lg border border-gray-200 bg-white text-xs font-bold text-gray-600 hover:text-black hover:border-gray-300 transition-colors whitespace-nowrap"
        >
            + Collect payment
        </button>
    `;
}

function generateAgreementRow(docData, isFirst = false) {
    const isSigned = docData.status === 'signed';
    const isCancelled = docData.status === 'cancelled';
    const isDeclined = docData.status === 'declined';
    const isInactive = isCancelled || isDeclined;
    const isExpired = !isSigned && !!docData.expires_on && new Date().toISOString().slice(0, 10) > docData.expires_on;
    const isActiveAgreement = docData.status === 'pending' && !isExpired;
    const canEditAgreement = isActiveAgreement && docData.expiration_edit_mode === 'edit';
    
    const expirationHtml = getExpirationHtml(docData.expires_on, isSigned || isInactive);
    const paymentHtml = getPaymentChipHtml(docData, isSigned, isInactive, isExpired);
    const previewUrl = isSigned
        ? `${API_URL}/documents/view-signed/${docData.secure_token}`
        : `${API_URL}/documents/view/${docData.secure_token}`;

    const signUrl = `${window.location.origin}/sign.html?token=${docData.secure_token}`;
    const canCopyLink = isActiveAgreement && !docData.signer_email && !docData.email_sent_at && !docData.has_signers;
    
    const statusColor = isSigned
        ? 'bg-green-500'
        : isInactive
            ? 'bg-gray-400'
            : 'bg-orange-400';

    const statusTextColor = isSigned
        ? 'text-green-600'
        : isInactive
            ? 'text-gray-500'
            : 'text-orange-500';

    let dateString = "Unknown date";
    if (docData.created_at) {
        let dateStr = docData.created_at;
        if (!dateStr.endsWith('Z') && !dateStr.includes('+')) dateStr += 'Z';
        const dateObj = new Date(dateStr);
        if (!isNaN(dateObj)) {
            dateString = dateObj.toLocaleDateString('en-US') + ' ' + dateObj.toLocaleTimeString('en-US', {
                hour: '2-digit',
                minute: '2-digit',
                hour12: true
            });
        }
    }

    const safeTitle = escapeSecurityHtml(JSON.stringify(docData.title));

    const mainActionButtons = isSigned ? `
        <button type="button" ${fsAction('openPreviewModal', previewUrl, docData.title, docData.secure_token)} class="px-4 py-2 bg-green-600 text-white rounded-xl text-sm font-bold hover:bg-green-700 transition-colors">
            <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" style="display:inline-block;vertical-align:-3px;margin-right:6px;" aria-hidden="true">
                <path stroke-linecap="round" stroke-linejoin="round" d="M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7S2 12 2 12Z"/>
                <circle cx="12" cy="12" r="3"/>
            </svg>
            Preview Signed
        </button>

    ` : isInactive ? `

        <button
            ${fsAction('openPreviewModal', previewUrl, docData.title, docData.secure_token)}
            class="px-4 py-2 border border-gray-200 rounded-xl text-sm font-bold text-black hover:bg-gray-50 transition-colors"
        >
            Preview
        </button>

    ` : `

        <button ${fsAction('openPreviewModal', previewUrl, docData.title, docData.secure_token)} class="px-4 py-2 border border-gray-200 rounded-xl text-sm font-bold text-black hover:bg-gray-50 transition-colors hidden sm:inline-block">
            Preview
        </button>

        ${canCopyLink ? `
        <button ${fsAction('copyToClipboard', signUrl)} class="px-4 py-2 bg-black text-white rounded-xl text-sm font-bold flex items-center gap-2 hover:bg-gray-800 transition-colors">
            <svg class="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M13.828 10.172a4 4 0 00-5.656 0l-4 4a4 4 0 105.656 5.656l1.102-1.101m-.758-4.899a4 4 0 005.656 0l4-4a4 4 0 00-5.656-5.656l-1.1 1.1"></path>
            </svg>
            Copy Link
        </button>
        ` : ''}
    `;

    const multiSignerLocked = Boolean(
        docData.signer_email || docData.email_sent_at
    );

    const visibleActions = `
        ${canEditAgreement ? `<button ${fsAction('openSignaturePositionModal', "document", docData.secure_token)} title="Prepare Document" class="p-2 text-gray-400 hover:text-black hover:bg-gray-100 rounded-xl transition-colors"><svg class="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M9 12h6m-6 4h6m2 5H7a2 2 0 01-2-2V5a2 2 0 012-2h5.586a1 1 0 01.707.293l5.414 5.414a1 1 0 01.293.707V19a2 2 0 01-2 2z"></path></svg></button>` : ''}
        ${canEditAgreement && !docData.signer_email && !docData.has_signers ? `<button ${fsAction('openShareModal', docData.secure_token, docData.payment ? formatPaymentAmount(docData.payment) : null)} title="Send via Email" class="p-2 text-gray-400 hover:text-blue-600 hover:bg-blue-50 rounded-xl transition-colors"><svg class="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M3 8l7.89 5.26a2 2 0 002.22 0L21 8M5 19h14a2 2 0 002-2V7a2 2 0 00-2-2H5a2 2 0 00-2 2v10a2 2 0 002 2z"></path></svg></button>` : ''}
        ${(isActiveAgreement && (docData.has_signers || (canEditAgreement && !docData.signer_email && !docData.email_sent_at))) ? `<button ${multiSignerLocked ? 'disabled aria-disabled="true"' : fsAction('openManageSignersModal', docData.secure_token)} title="${multiSignerLocked ? 'Multi-signer unavailable: a single recipient is assigned' : 'Manage Signers'}" class="p-2 text-gray-400 ${multiSignerLocked ? 'opacity-40 cursor-not-allowed' : 'hover:text-purple-600 hover:bg-purple-50'} rounded-xl transition-colors"><svg class="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M12 4.354a4 4 0 110 5.292M15 21H3v-1a6 6 0 0112 0v1zm0 0h6v-1a6 6 0 00-9-5.197M13 7a4 4 0 11-8 0 4 4 0 018 0z"></path></svg></button>` : ''}
    `;

    const moreMenuId = `more-menu-${docData.secure_token}`;
    const moreActions = `
        <div class="relative">
            <button ${fsAction('toggleMoreMenu', moreMenuId)} class="p-2 text-gray-400 hover:text-black hover:bg-gray-100 rounded-xl transition-colors">
                <svg class="w-5 h-5" fill="currentColor" viewBox="0 0 24 24"><circle cx="5" cy="12" r="2"/><circle cx="12" cy="12" r="2"/><circle cx="19" cy="12" r="2"/></svg>
            </button>
            <div id="${moreMenuId}" class="hidden absolute right-0 top-full mt-1 bg-white border border-gray-200 rounded-xl shadow-lg z-30 min-w-[200px] py-1">
                ${isActiveAgreement && ['edit', 'set', 'extend'].includes(docData.expiration_edit_mode) ? `<button ${fsAction('openExpirationModalMenu', moreMenuId, docData.secure_token, docData.expires_on || "", docData.expiration_edit_mode)} class="w-full text-left px-4 py-2 text-sm text-gray-700 hover:bg-gray-50 flex items-center gap-2"><svg class="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M8 7V3m8 4V3M5 11h14M5 5h14a2 2 0 012 2v12a2 2 0 01-2 2H5a2 2 0 01-2-2V7a2 2 0 012-2z"></path></svg> ${docData.expiration_edit_mode === 'extend' ? 'Extend Expiration' : 'Set Expiration'} </button>` : ''}
                ${isActiveAgreement && (docData.signer_email || docData.multi_signers_sent) ? `<button ${fsAction('sendReminderNowMenu', moreMenuId, docData.secure_token)} class="w-full text-left px-4 py-2 text-sm text-gray-700 hover:bg-gray-50 flex items-center gap-2"><svg class="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M15 17h5l-1.405-1.405A2.032 2.032 0 0118 14.158V11a6.002 6.002 0 00-4-5.659V5a2 2 0 10-4 0v.341C7.67 6.165 6 8.388 6 11v3.159c0 .538-.214 1.055-.595 1.436L4 17h5m6 0v1a3 3 0 11-6 0v-1m6 0H9"></path></svg>Send Reminder Now</button>` : ''}
                ${isActiveAgreement && !!docData.signer_email && !docData.has_signers ? `<button ${fsAction('resendInvitationEmailMenu', moreMenuId, docData.secure_token)} class="w-full text-left px-4 py-2 text-sm text-gray-700 hover:bg-gray-50 flex items-center gap-2 whitespace-nowrap"><svg class="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M3 8l7.89 5.26a2 2 0 002.22 0L21 8M5 19h14a2 2 0 002-2V7a2 2 0 00-2-2H5a2 2 0 00-2 2v10a2 2 0 002 2z"></path></svg>Resend Invitation Email</button>` : ''}
                ${canEditAgreement ? `<button ${fsAction('renameDocumentMenu', moreMenuId, docData.secure_token, docData.title)} class="w-full text-left px-4 py-2 text-sm text-gray-700 hover:bg-gray-50 flex items-center gap-2"><svg class="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M15.232 5.232l3.536 3.536m-2.036-5.036a2.5 2.5 0 113.536 3.536L6.5 21.036H3v-3.572L16.732 3.732z"></path></svg>Rename</button>` : ''}
                ${!isSigned && !isInactive ? `<button ${fsAction('openCancelAgreementModalMenu', moreMenuId, docData.secure_token)} class="w-full text-left px-4 py-2 text-sm text-red-600 hover:bg-red-50 flex items-center gap-2 whitespace-nowrap"><svg class="w-4 h-4 flex-shrink-0" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M6 18L18 6M6 6l12 12"></path></svg><span>Cancel Agreement</span></button>` : ''}
                <div class="border-t border-gray-100 my-1"></div>
                <button ${fsAction('deleteDocumentMenu', moreMenuId, docData.secure_token)} class="w-full text-left px-4 py-2 text-sm text-red-600 hover:bg-red-50 flex items-center gap-2"><svg class="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M19 7l-.867 12.142A2 2 0 0116.138 21H7.862a2 2 0 01-1.995-1.858L5 7m5 4v6m4-6v6m1-10V4a1 1 0 00-1-1h-4a1 1 0 00-1 1v3M4 7h16"></path></svg>Delete</button>
            </div>
        </div>
    `;

    const isChecked = selectedItems.has(String(docData.secure_token)) ? 'checked' : '';
    const checkboxHtml = isSelectionMode ? `
        <div class="pr-4 flex items-center h-full">
            <input type="checkbox" value="${docData.secure_token}" ${fsAction('handleItemSelection', docData.secure_token)} ${isChecked} class="item-checkbox w-5 h-5 text-black rounded border-gray-300 focus:ring-black cursor-pointer">
        </div>
    ` : '';

    const topRoundedClass = isFirst ? 'rounded-t-2xl' : '';
    return `
        <div id="doc-row-${docData.secure_token}" class="${topRoundedClass} border-b border-gray-100 last:border-0 p-5 flex flex-col sm:flex-row sm:items-center justify-between gap-4 hover:bg-gray-50 transition-all duration-300">
            ${checkboxHtml}
            <div class="flex-grow min-w-0">
                <div class="flex items-center gap-2 mb-1">
                    <span class="w-2 h-2 rounded-full ${statusColor}"></span>
                    <span class="text-xs font-bold ${statusTextColor} tracking-wider uppercase">${docData.status}</span>

                    ${expirationHtml}

                    ${docData.signer_email ? `
                        <span class="text-xs text-gray-400">
                            (Sent to ${escapeSecurityHtml(docData.signer_email)})
                        </span>
                    ` : docData.multi_signers_sent ? `
                        <span class="text-xs text-gray-400">
                            (Sent to multiple signers)
                        </span>
                    ` : ''}

                    ${!isSigned && !isInactive && docData.reminder_sent ? `<span class="inline-flex items-center gap-1 text-[10px] font-bold text-blue-700 bg-blue-50 px-2 py-0.5 rounded border border-blue-200 select-none uppercase tracking-wider">🔔 Reminder Sent</span>` : ''}
                </div>
                <h4 id="doc-title-${docData.secure_token}" class="text-lg font-bold text-[#1A1A1A] truncate">${escapeSecurityHtml(docData.title)}</h4>
                <div class="flex flex-wrap items-center gap-2 mt-1">
                    <p class="text-sm text-[#8A857A]">
                        ${dateString}
                    </p>

                    ${paymentHtml}
                </div>
            </div>
            <div class="flex items-center gap-2 sm:gap-3 flex-shrink-0">
                ${mainActionButtons}
                <div class="flex items-center gap-1 border-l border-gray-200 pl-2">
                    ${visibleActions}
                    ${moreActions}
                </div>
            </div>
        </div>
    `;
}

function toggleMoreMenu(menuId) {
    const menu = document.getElementById(menuId);
    if (!menu) return;
    const isHidden = menu.classList.contains('hidden');
    document.querySelectorAll('[id^="more-menu-"], [id^="more-tpl-"]').forEach(m => m.classList.add('hidden'));
    if (isHidden) menu.classList.remove('hidden');
}

function closeMoreMenu(menuId) {
    const menu = document.getElementById(menuId);
    if (menu) menu.classList.add('hidden');
}

document.addEventListener('click', (e) => {
    if (!e.target.closest('[id^="more-menu-"]') && !e.target.closest('button[data-fs-action="toggleMoreMenu"]')) {
        document.querySelectorAll('[id^="more-menu-"]').forEach(m => m.classList.add('hidden'));
    }
});

async function loadAllAgreements() {
    const currentReqPage = currentPage;
    const skip = (currentPage - 1) * limitPerPage;

    const loadState = beginAllDocumentsLoad(listContainer, 'Loading agreements...');

    try {
        const path = `/documents/all?skip=${skip}&limit=${limitPerPage}&search=${encodeURIComponent(searchQuery)}`;
        const response = await apiFetch(path, { signal: loadState.signal });

        if (response.status === 401) {
            await redirectToExpiredLogin(response);
            clearTimeout(loadState.timer);
            return;
        }

        if (!response.ok) throw new Error("Failed to fetch documents");

        const data = await response.json();

        if (loadState.id !== allDocumentsLoadId) return;

        if (currentReqPage !== currentPage) return;

        const documents = data.items;
        const totalDocs = data.total;
        const totalPages = Math.ceil(totalDocs / limitPerPage) || 1;

        if (currentPage > totalPages) {
            currentPage = totalPages;
            loadAllAgreements();
            return;
        }

        if (documents.length === 0) {
            if (currentPage > 1) {
                currentPage--;
                loadAllAgreements();
                return;
            }

            listContainer.classList.add("items-center", "justify-center");
            const emptyHtml = `
                <div class="p-12 text-center flex-grow flex flex-col justify-center text-gray-500 font-medium">
                    <svg class="w-12 h-12 text-gray-300 mx-auto mb-4" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M21 21l-6-6m2-5a7 7 0 11-14 0 7 7 0 0114 0z"></path></svg>
                    ${searchQuery ? 'No results found for "' + searchQuery + '"' : 'No agreements uploaded yet.'}
                </div>`;

            paginationControls.classList.add("hidden");
            finishAllDocumentsLoad(listContainer, loadState, emptyHtml, true);
            return;
        }

        listContainer.classList.remove("items-center", "justify-center");

        let finalHtml = "";

        documents.forEach((doc, index) => {
            finalHtml += generateAgreementRow(
                doc,
                index === 0
            );
        });

        finishAllDocumentsLoad(listContainer, loadState, finalHtml);

        paginationControls.classList.remove("hidden");
        pageInfo.textContent = `Page ${currentPage} of ${totalPages}`;

        prevBtn.disabled = currentPage === 1;
        nextBtn.disabled = currentPage === totalPages;

        if (isSelectionMode) updateBulkActionsUI();

    } catch (error) {
        if (error?.name === 'AbortError' || loadState.id !== allDocumentsLoadId) return;
        console.error(error);
        finishAllDocumentsLoad(
            listContainer,
            loadState,
            `<div class="p-12 text-center text-red-500 font-medium">Σφάλμα κατά τη φόρτωση δεδομένων.</div>`,
            true
        );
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
    const trashTab = document.getElementById('tab-trash');
    const toggleSelectionBtn = document.getElementById('toggle-selection-btn');

    const activeClass = "text-xl font-bold text-[#1A1A1A] border-b-2 border-[#1A1A1A] pb-1 transition";
    const inactiveClass = "text-xl font-bold text-gray-400 hover:text-[#1A1A1A] border-b-2 border-transparent pb-1 transition";

    agreementsTab.className = inactiveClass;
    templatesTab.className = inactiveClass;
    trashTab.className = inactiveClass;

    if (tab === 'agreements') {
        agreementsTab.className = activeClass;
        searchInput.placeholder = "Search by title or email...";
        searchInput.parentElement.classList.remove('hidden');
        toggleSelectionBtn.classList.remove('hidden');
        loadAllAgreements();
    } else if (tab === 'templates') {
        templatesTab.className = activeClass;
        searchInput.placeholder = "Search by template name...";
        searchInput.parentElement.classList.remove('hidden');
        toggleSelectionBtn.classList.remove('hidden');
        loadAllTemplates();
    } else {
        trashTab.className = activeClass;
        searchInput.placeholder = "Search deleted items...";
        searchInput.parentElement.classList.remove('hidden');
        toggleSelectionBtn.classList.remove('hidden');
        loadTrash();
    }

    document.getElementById('all-documents-toolbar').style.opacity = '1';
    
}

let currentSignersDocToken = null;
let currentSignersList = [];

const SIGNER_COLORS = ['#2563eb', '#16a34a', '#9333ea', '#ea580c', '#db2777', '#0891b2', '#65a30d', '#7c3aed', '#c026d3', '#0d9488'];

function getSignerColor(index) {
    return SIGNER_COLORS[index % SIGNER_COLORS.length];
}

async function openManageSignersModal(token) {
    if (!checkTokenExp()) return;

    currentSignersDocToken = token;
    currentSignersList = [];

    const sendBtn = document.getElementById('send-to-signers-btn');
    sendBtn.disabled = true;
    sendBtn.textContent = 'Send to All Signers';

    document.getElementById('add-signers-section')
        ?.classList.add('hidden');
    currentSignersList = [];

    document.getElementById('new-signer-email-input').value = '';
    document.getElementById('new-signer-name-input').value = '';
    document.getElementById('signer-add-error').classList.add('hidden');

    const modal = document.getElementById('manage-signers-modal');
    const gate = document.getElementById('signers-payment-gate');
    const note = document.getElementById('signers-payment-gate-text');
    const errorEl = document.getElementById('signers-payment-gate-error');
    const removeBtn = document.getElementById('remove-payment-for-signers-btn');
    const editor = document.getElementById('manage-signers-editor');
    const footer = document.getElementById('manage-signers-footer');

    gate.classList.remove('hidden');
    note.textContent = 'Checking payment request...';

    errorEl.textContent = '';
    errorEl.classList.add('hidden');

    removeBtn.classList.add('hidden');
    editor.classList.add('hidden');
    footer.classList.add('hidden');

    modal.classList.remove('hidden');

    try {
        const res = await apiFetch(
            `/api/payments/documents/${token}`
        );

        if (res.status === 401) {
            await redirectToExpiredLogin(res);
            return;
        }

        if (!res.ok) {
            const data = await res.json().catch(() => ({}));
            throw new Error(
                data.detail || 'Could not check payment request.'
            );
        }

        const data = await res.json();

        if (
            currentSignersDocToken !== token ||
            modal.classList.contains('hidden')
        ) return;

        if (data.payment) {
            const payment = data.payment;

            const canRemove =
                ['unpaid', 'failed'].includes(
                    String(payment.status).toLowerCase()
                ) && data.can_edit !== false;

            note.textContent = canRemove
                ? `Collect Payment (${formatPaymentAmount(payment)}) only supports single-signer agreements. Remove this payment request to add multiple signers. This cannot be undone.`
                : `This payment request (${formatPaymentAmount(payment)}) cannot be removed, so you cannot add multiple signers.`;

            removeBtn.classList.toggle('hidden', !canRemove);
            return;
        }

        gate.classList.add('hidden');
        editor.classList.remove('hidden');
        footer.classList.remove('hidden');

        updateSendSignersButtonState();
        await loadSignersList();

    } catch (error) {
        if (currentSignersDocToken !== token) return;

        note.textContent = 'Could not check the payment request.';
        errorEl.textContent = error.message || 'Please try again.';
        errorEl.classList.remove('hidden');
    }
}

function closeManageSignersModal() {
    document.getElementById('manage-signers-modal').classList.add('hidden');
    currentSignersDocToken = null;
}

document.getElementById('signers-payment-cancel-btn')
    .addEventListener('click', closeManageSignersModal);

document.getElementById('remove-payment-for-signers-btn')
    .addEventListener('click', async function () {

    if (
        !checkTokenExp() ||
        !currentSignersDocToken ||
        this.disabled
    ) return;

    const token = currentSignersDocToken;
    const errorEl = document.getElementById('signers-payment-gate-error');
    const originalText = this.textContent;

    this.disabled = true;
    this.textContent = 'Removing...';
    errorEl.classList.add('hidden');

    try {
        const res = await apiFetch(
            `/api/payments/documents/${token}`,
            { method: 'DELETE' }
        );

        if (res.status === 401) {
            await redirectToExpiredLogin(res);
            return;
        }

        if (!res.ok) {
            const data = await res.json().catch(() => ({}));
            throw new Error(
                data.detail || 'Could not remove payment request.'
            );
        }

        if (currentSignersDocToken !== token) return;

        currentSignersList = [];
        updateSendSignersButtonState();

        document.getElementById('signers-payment-gate')
            .classList.add('hidden');

        document.getElementById('manage-signers-editor')
            .classList.remove('hidden');

        document.getElementById('manage-signers-footer')
            .classList.remove('hidden');

        await loadSignersList();

        refreshCurrentList();

        showToast(
            'Payment request removed. You can now add signers.',
            'success'
        );

    } catch (error) {
        if (currentSignersDocToken !== token) return;

        errorEl.textContent =
            error.message || 'Could not remove payment request.';

        errorEl.classList.remove('hidden');

    } finally {
        this.disabled = false;
        this.textContent = originalText;
    }
});

async function loadSignersList() {
    const listEl = document.getElementById('signers-list');
    listEl.innerHTML = `<p class="text-sm text-gray-400 text-center py-4">Loading...</p>`;

    try {
        const res = await apiFetch(`/documents/${currentSignersDocToken}/signers`);
        if (res.status === 401) { await redirectToExpiredLogin(res); return; }
        if (!res.ok) throw new Error();

        currentSignersList = await res.json();
        renderSignersList();
    } catch (e) {
        listEl.innerHTML = `<p class="text-sm text-red-500 text-center py-4">Failed to load signers.</p>`;
    }
}

function haveSignerInvitationsBeenSent() {
    return currentSignersList.some(
        signer => signer.invited_at != null
    );
}

function updateSendSignersButtonState() {
    const btn = document.getElementById('send-to-signers-btn');
    if (!btn) return;

    const allSigned = currentSignersList.length >= 2 &&
        currentSignersList.every(s => s.status === 'signed');

    const invitationsSent = haveSignerInvitationsBeenSent();

    btn.disabled =
        currentSignersList.length < 2 ||
        allSigned ||
        invitationsSent;

    btn.textContent = invitationsSent
        ? 'Invitations Sent'
        : 'Send to All Signers';

    document.getElementById('send-signers-hint')
        ?.classList.toggle('hidden', invitationsSent);
}

function renderSignersList() {
    const listEl = document.getElementById('signers-list');

    const allSigned = currentSignersList.length >= 2 && currentSignersList.every(s => s.status === 'signed');
    const invitationsSent = haveSignerInvitationsBeenSent();

    document.getElementById('add-signers-section')
        ?.classList.toggle(
            'hidden',
            invitationsSent || allSigned
        );
    const bannerEl = document.getElementById('all-signers-complete-banner');
    if (bannerEl) bannerEl.classList.toggle('hidden', !allSigned);

    ['new-signer-email-input', 'new-signer-name-input', 'add-signer-btn'].forEach(id => {
        const element = document.getElementById(id);
        if (!element) return;

        const locked = allSigned || invitationsSent;

        element.disabled = locked;
        element.classList.toggle('opacity-50', locked);
        element.classList.toggle('cursor-not-allowed', locked);
    });

    if (currentSignersList.length === 0) {
        listEl.innerHTML = `<p class="text-sm text-gray-400 text-center py-4">No signers added yet.</p>`;
    } else {
        listEl.innerHTML = currentSignersList.map((signer, index) => {
            const color = getSignerColor(index);
            const statusBadge = signer.status === 'signed'
                ? `<span class="text-[10px] font-bold text-green-700 bg-green-50 px-2 py-0.5 rounded border border-green-200 uppercase">Signed</span>`
                : `<span class="text-[10px] font-bold text-orange-700 bg-orange-50 px-2 py-0.5 rounded border border-orange-200 uppercase">Pending</span>`;

            const reminderBadge = (signer.status === 'pending' && signer.reminder_sent)
                ? `<span title="Reminder sent" class="text-[10px] font-bold text-blue-700 bg-blue-50 px-1.5 py-0.5 rounded border border-blue-200">🔔</span>`
                : '';

            const removeBtn = signer.status === 'signed' || invitationsSent
                ? ''
                : `<button ${fsAction('removeSigner', signer.id)} class="text-gray-300 hover:text-red-600 transition"><svg class="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M6 18L18 6M6 6l12 12"></path></svg></button>`;

            return `
                <div class="flex items-center justify-between bg-gray-50 rounded-xl px-3 py-2.5 gap-2">
                    <div class="flex items-center gap-2 min-w-0">
                        <span class="w-2.5 h-2.5 rounded-full flex-shrink-0" style="background-color: ${color};"></span>
                        <div class="min-w-0">
                            <p class="text-sm font-semibold text-[#1A1A1A] truncate">${escapeSecurityHtml(signer.name || signer.email)}</p>
                            ${signer.name ? `<p class="text-xs text-gray-500 truncate">${escapeSecurityHtml(signer.email)}</p>` : ''}
                        </div>
                    </div>
                    <div class="flex items-center gap-2 flex-shrink-0">
                        ${reminderBadge}
                        ${statusBadge}
                        ${removeBtn}
                    </div>
                </div>
            `;
        }).join('');
    }

    updateSendSignersButtonState();
}

document.getElementById('add-signer-btn').addEventListener('click', async () => {
    if (haveSignerInvitationsBeenSent()) return;
    const emailInput = document.getElementById('new-signer-email-input');
    const nameInput = document.getElementById('new-signer-name-input');
    const errorEl = document.getElementById('signer-add-error');

    const email = emailInput.value.trim();
    const name = nameInput.value.trim();

    const emailRegex = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;
    if (!emailRegex.test(email)) {
        errorEl.textContent = "Please enter a valid email address.";
        errorEl.classList.remove('hidden');
        return;
    }
    errorEl.classList.add('hidden');

    const btn = document.getElementById('add-signer-btn');
    const originalText = btn.textContent;
    btn.textContent = "Adding...";
    btn.disabled = true;

    try {
        const res = await apiFetch(`/documents/${currentSignersDocToken}/signers`, {
            method: 'POST',
            body: { signers: [{ email: email, name: name || null }] }
        });

        if (res.status === 401) { await redirectToExpiredLogin(res); return; }

        if (res.ok) {
            emailInput.value = '';
            nameInput.value = '';
            await loadSignersList();
            refreshCurrentList();
        } else {
            const err = await res.json().catch(() => ({}));
            const { fieldErrors, generalMessage } = extractFieldErrors(err);
            errorEl.textContent = generalMessage || Object.values(fieldErrors)[0] || "Failed to add signer.";
            errorEl.classList.remove('hidden');
        }
    } catch (e) {
        errorEl.textContent = "Network error.";
        errorEl.classList.remove('hidden');
    } finally {
        btn.textContent = originalText;
        btn.disabled = haveSignerInvitationsBeenSent() || (
            currentSignersList.length >= 2 &&
            currentSignersList.every(s => s.status === 'signed')
        );
    }
});

function removeSigner(signerId) {
    currentSignerToRemove = signerId;
    document.querySelector('#delete-modal p').textContent = "Remove this signer? They will no longer be able to sign this document.";
    document.getElementById('delete-modal').classList.remove('hidden');
}

async function prepareMissingSignerSpotsAndSend(token) {
    const manageModal =
        document.getElementById('manage-signers-modal');

    pendingSignerInvitationsToken = token;
    manageModal.classList.add('hidden');

    try {
        await openSignaturePositionModal(
            'document',
            token,
            async (saved) => {
                if (pendingSignerInvitationsToken !== token) {
                    return;
                }

                pendingSignerInvitationsToken = null;

                if (!saved) {
                    manageModal.classList.remove('hidden');
                    updateSendSignersButtonState();
                    return;
                }

                if (currentSignersDocToken !== token) {
                    return;
                }

                const btn =
                    document.getElementById('send-to-signers-btn');

                btn.disabled = true;
                btn.textContent = 'Sending...';

                try {
                    const res = await apiFetch(
                        `/documents/${token}/send-to-signers`,
                        { method: 'POST' }
                    );

                    if (res.status === 401) {
                        await redirectToExpiredLogin(res);
                        return;
                    }

                    const data = await res.json().catch(() => ({}));

                    if (!res.ok) {
                        throw new Error(
                            data.detail || 'Failed to send invitations.'
                        );
                    }

                    closeManageSignersModal();
                    refreshCurrentList();

                    showToast(
                        data.message || 'Invitations sent to all signers!',
                        'success'
                    );

                } catch (error) {
                    if (currentSignersDocToken === token) {
                        manageModal.classList.remove('hidden');

                        showToast(
                            error.message || 'Could not send invitations.',
                            'error'
                        );
                    }
                } finally {
                    if (currentSignersDocToken === token) {
                        updateSendSignersButtonState();
                    }
                }
            }
        );

        if (pendingSignerInvitationsToken === token) {
            updateSigPositionSaveState();
        }

    } catch (error) {
        pendingSignerInvitationsToken = null;
        manageModal.classList.remove('hidden');
        updateSendSignersButtonState();

        showToast(
            'Could not open Prepare Document.',
            'error'
        );
    }
}

document.getElementById('send-to-signers-btn').addEventListener('click', async () => {
    const btn = document.getElementById('send-to-signers-btn');
    btn.textContent = "Sending...";
    btn.disabled = true;

    try {
        const res = await apiFetch(`/documents/${currentSignersDocToken}/send-to-signers`, { method: 'POST' });
        if (res.status === 401) { await redirectToExpiredLogin(res); return; }

        if (res.ok) {
            showToast("Invitations sent to all signers!", "success");
            closeManageSignersModal();
            refreshCurrentList();
        } else {
            const err = await res.json().catch(() => ({}));
            if (
                err.detail ===
                'Every signer needs at least one signature spot before sending'
            ) {
                const token = currentSignersDocToken;

                updateSendSignersButtonState();

                await prepareMissingSignerSpotsAndSend(token);
                return;
            }

            showToast(
                err.detail || "Failed to send invitations.",
                "error"
            );

            updateSendSignersButtonState();
        }
    } catch (e) {
        showToast("Network error.", "error");
        updateSendSignersButtonState();
    }
});

document.getElementById('close-manage-signers-btn').addEventListener('click', closeManageSignersModal);

const urlParams = new URLSearchParams(window.location.search);
const initialTab = urlParams.get('tab') || 'agreements';
switchTab(initialTab);

let sseSource = null;

const SSE_LIST_EVENTS = new Set([
    'created',
    'sent',
    'reminder_sent',
    'signed',
    'completed',
    'renamed',
    'expiration_updated',
    'cancelled',
    'declined',
    'deleted',
    'restored',
    'payment_updated'
]);

const SSE_ACTIVITY_EVENTS = new Set([
    'sent',
    'invitation_resent',
    'opened',
    'reminder_sent',
    'signer_signed',
    'signed',
    'declined',
    'payment_updated',
    'expiration_updated',
]);

const SSE_SIGNER_EVENTS = new Set([
    'sent',
    'signer_signed',
    'reminder_sent'
]);

let sseListRefreshTimer = null;

function scheduleAllDocumentsSSERefresh() {
    clearTimeout(sseListRefreshTimer);

    sseListRefreshTimer = setTimeout(() => {
        sseListRefreshTimer = null;
        refreshCurrentList();
    }, 150);
}

function startSSE() {
    if (localStorage.getItem('fastsign_logged_in') === 'true' && !sseSource) {
        sseSource = new EventSource(`${API_URL}/documents/stream`, { withCredentials: true });
        sseSource.onmessage = (message) => {
            let data;

            try {
                data = JSON.parse(message.data);
            } catch {
                return;
            }

            if (
                !data ||
                data.type !== 'document_event'
            ) {
                scheduleAllDocumentsSSERefresh();

                const signersModal =
                    document.getElementById(
                        'manage-signers-modal'
                    );

                if (
                    signersModal &&
                    !signersModal.classList.contains('hidden') &&
                    currentSignersDocToken
                ) {
                    loadSignersList();
                }

                return;
            }

            const documentToken =
                String(data.document_token || '');

            const eventType =
                String(data.event || '');

            if (
                eventType === 'created' &&
                data.upload_limit_reached === true
            ) {
                showUploadLimitBanner();
            }

            const shouldRefreshList =
                (
                    currentTab === 'agreements' &&
                    SSE_LIST_EVENTS.has(eventType)
                ) ||
                (
                    currentTab === 'trash' &&
                    (
                        eventType === 'deleted' ||
                        eventType === 'restored'
                    )
                ) ||
                (
                    currentTab === 'templates' &&
                    eventType === 'created'
                );

            if (shouldRefreshList) {
                scheduleAllDocumentsSSERefresh();
            }

            if (
                currentPreviewToken &&
                documentToken === String(currentPreviewToken) &&
                SSE_ACTIVITY_EVENTS.has(eventType)
            ) {
                currentPreviewActivityLoaded = false;

                const activityPanel =
                    document.getElementById(
                        'preview-activity-panel'
                    );

                if (
                    activityPanel &&
                    !activityPanel.classList.contains('hidden')
                ) {
                    loadPreviewActivity(true);
                }
            }

            const signersModal =
                document.getElementById(
                    'manage-signers-modal'
                );

            if (
                signersModal &&
                !signersModal.classList.contains('hidden') &&
                currentSignersDocToken &&
                documentToken === String(currentSignersDocToken) &&
                SSE_SIGNER_EVENTS.has(eventType)
            ) {
                loadSignersList();
            }
        };
    }
}

function stopSSE() {
    if (sseSource) {
        sseSource.close();
        sseSource = null;
    }
}

let checkingAccountAccess = false;

async function recheckAccountAccessOnReturn() {
    if (checkingAccountAccess || localStorage.getItem('fastsign_logged_in') !== 'true') return;

    checkingAccountAccess = true;

    try {
        const res = await apiFetch('/api/auth/me');

        if (res.status === 401) {
            await redirectToExpiredLogin(res);
            return;
        }

        if (!res.ok) return;

        const data = await res.json();

        if (!data || typeof data.subscription_plan !== 'string' ||
            !Number.isFinite(Number(data.documents_count))) return;

        userPlan = data.subscription_plan;

        if (userPlan !== 'pro' && Number(data.documents_count) >= 5) {
            showUploadLimitBanner();
        } else {
            document.getElementById('limit-banner')?.classList.add('hidden');
        }
    } catch (err) {
        console.warn('Could not refresh account access:', err);
    } finally {
        checkingAccountAccess = false;
    }
}

startSSE();

document.addEventListener("visibilitychange", () => {
    if (document.hidden) {
        stopSSE();
    } else {
        startSSE();
        recheckAccountAccessOnReturn();
        refreshCurrentList();
    }
});

window.addEventListener("beforeunload", () => {
    stopSSE();
});

// CSP-safe events for static and dynamically generated document controls.
// HTML attributes contain only encoded data, never executable JavaScript.
function fsAction(action, ...args) {
    return `data-fs-action="${escapeSecurityHtml(action)}" data-fs-args="${escapeSecurityHtml(JSON.stringify(args))}"`;
}

function fsDispatch(element) {
    if (element.disabled) return;
    const action = element.dataset.fsAction;
    let args;
    try {
        args = JSON.parse(element.dataset.fsArgs || '[]');
        if (!Array.isArray(args)) return;
    } catch (_) {
        return;
    }

    // Explicit allowlist: no eval, Function(), or dynamically computed function names.
    switch (action) {
        case 'switchTab': return switchTab(...args);
        case 'toggleSelectionMode': return toggleSelectionMode();
        case 'toggleSelectAll': return toggleSelectAll(element);
        case 'handleItemSelection': return handleItemSelection(element, ...args);
        case 'openBulkDeleteModal': return openBulkDeleteModal();
        case 'closeShareModal': return closeShareModal();
        case 'closeRenameModal': return closeRenameModal();
        case 'closeExpirationModal': return closeExpirationModal();
        case 'closeCancelAgreementModal': return closeCancelAgreementModal();
        case 'closeDeleteModal': return closeDeleteModal();
        case 'closeUseTemplateModal': return closeUseTemplateModal();
        case 'processTemplateUse': return processTemplateUse(...args);
        case 'closePreviewModal': return closePreviewModal();
        case 'setPreviewTab': return setPreviewTab(...args);
        case 'closePaymentModal': return closePaymentModal();
        case 'navigateSubscription': window.location.href = 'settings.html#subscription'; return;
        case 'startStripeConnect': return startStripeConnect();
        case 'removePaymentRequest': return removePaymentRequest();
        case 'confirmRemovePaymentRequest': return confirmRemovePaymentRequest();
        case 'cancelRemovePaymentRequest': return cancelRemovePaymentRequest();
        case 'savePaymentRequest': return savePaymentRequest();
        case 'closeUpgradeModal': return closeUpgradeModal();
        case 'setActiveSigner': return setActiveSigner(...args);
        case 'openPaymentModal': return openPaymentModal(...args);
        case 'openPreviewModal': return openPreviewModal(...args);
        case 'copyToClipboard': return copyToClipboard(args[0], element);
        case 'openSignaturePositionModal': return openSignaturePositionModal(args[0], args[1], () => {});
        case 'openShareModal': return openShareModal(...args);
        case 'openManageSignersModal': return openManageSignersModal(...args);
        case 'toggleMoreMenu': return toggleMoreMenu(...args);
        case 'openExpirationModalMenu': closeMoreMenu(args[0]); return openExpirationModal(args[1], args[2], args[3]);
        case 'sendReminderNowMenu': closeMoreMenu(args[0]); return sendReminderNow(args[1]);
        case 'resendInvitationEmailMenu': closeMoreMenu(args[0]); return resendInvitationEmail(args[1]);
        case 'renameDocumentMenu': closeMoreMenu(args[0]); return renameDocument(args[1], args[2]);
        case 'openCancelAgreementModalMenu': closeMoreMenu(args[0]); return openCancelAgreementModal(args[1]);
        case 'deleteDocumentMenu': closeMoreMenu(args[0]); return deleteDocument(args[1]);
        case 'useTemplate': return useTemplate(...args);
        case 'openSignaturePositionModalMenu': closeMoreMenu(args[0]); return openSignaturePositionModal(args[1], args[2], () => {});
        case 'renameTemplateMenu': closeMoreMenu(args[0]); return renameTemplate(args[1], args[2]);
        case 'deleteTemplateMenu': closeMoreMenu(args[0]); return deleteTemplate(args[1], args[2]);
        case 'removeSigner': return removeSigner(...args);
        case 'restoreDocument': return restoreDocument(...args);
        case 'permanentlyDeleteDocument': return permanentlyDeleteDocument(...args);
        default: return;
    }
}

document.addEventListener('click', (event) => {
    const element = event.target.closest('[data-fs-action]');
    if (element && element.tagName !== 'INPUT' && element.isConnected) {
        fsDispatch(element);
    }
});

document.addEventListener('change', (event) => {
    const element = event.target.closest('input[data-fs-action]');
    if (element && element.isConnected) fsDispatch(element);
});
