function checkTokenExp() {
    if (localStorage.getItem('fastsign_logged_in') !== 'true') {
        localStorage.removeItem('fastsign_logged_in');
        localStorage.removeItem('fastsign_user_name');
        window.location.replace('login.html?expired=true');
        return false;
    }
    return true;
}

let pendingLogoFile = null;
let pendingRemoveLogo = false;
let savedBranding = { company_name: null, company_logo_url: null };
let savedProfileName = null;
let savedReminderDays = null;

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
        }
        location.reload();
    }
});

function updateNotificationOptionsState() {
    const masterToggle =
        document.getElementById('notification-toggle');

    const signedToggle =
        document.getElementById('agreement-signed-notification');

    const openedToggle =
        document.getElementById('agreement-opened-notification');

    const declinedToggle =
        document.getElementById('agreement-declined-notification');

    const paymentToggle =
        document.getElementById('payment-received-notification');

    const options =
        document.getElementById('notification-options');

    if (
        !masterToggle ||
        !signedToggle ||
        !openedToggle ||
        !declinedToggle ||
        !paymentToggle ||
        !options
    ) {
        return;
    }

    const disabled = !masterToggle.checked;

    signedToggle.disabled = disabled;
    openedToggle.disabled = disabled;
    declinedToggle.disabled = disabled;
    paymentToggle.disabled = disabled;

    options.classList.toggle(
        'opacity-50',
        disabled
    );
}

function updateUI(userData) {

    document.getElementById('avatar-btn').textContent = getInitials(userData.full_name);
    document.getElementById('dropdown-name').textContent = userData.full_name;
    document.getElementById('profile-name').value = userData.full_name;

    savedProfileName = userData.full_name.trim();

    if (userData.email) {
        document.getElementById('dropdown-email').textContent = userData.email;
        document.getElementById('profile-email').value = userData.email;
    }

    if (userData.email_notifications !== undefined) {
        document.getElementById('notification-toggle').checked = userData.email_notifications;
    }

    if (userData.agreement_signed_notifications !== undefined) {
        document.getElementById('agreement-signed-notification').checked =
            userData.agreement_signed_notifications;
    }

    if (userData.agreement_declined_notifications !== undefined) {
        document.getElementById('agreement-declined-notification').checked =
            userData.agreement_declined_notifications;
    }

    if (userData.agreement_opened_notifications !== undefined) {
        document.getElementById('agreement-opened-notification').checked =
            userData.agreement_opened_notifications;
    }

    if (userData.payment_received_notifications !== undefined) {
        document.getElementById('payment-received-notification').checked =
            userData.payment_received_notifications;
    }

    updateNotificationOptionsState();

    if (userData.automated_reminders !== undefined) {
        document.getElementById('reminder-toggle').checked = userData.automated_reminders;
    }

    if (userData.allow_recipient_decline !== undefined) {
        document.getElementById('allow-recipient-decline-toggle').checked = userData.allow_recipient_decline;
    }

    if (userData.reminder_days !== undefined) {
        const daysInput = document.getElementById('reminder-days-input');
        const reminderDays = userData.reminder_days || 3;

        if (daysInput) daysInput.value = reminderDays;

        savedReminderDays = reminderDays;
    }

    if (userData.company_name) {
        const nameInput = document.getElementById('company-name-input');
        if (nameInput) nameInput.value = userData.company_name;
    }

    if (userData.company_logo_url) {
        const preview = document.getElementById('logo-preview');
        const wrapper = document.getElementById('logo-preview-wrapper');
        const prompt = document.getElementById('logo-upload-prompt');
        const removeBtn = document.getElementById('remove-logo-btn');

        if (preview) preview.src = userData.company_logo_url;
        if (wrapper) wrapper.classList.remove('hidden');
        if (prompt) prompt.textContent = 'Click to change logo';
        if (removeBtn) removeBtn.classList.remove('hidden');
    }

    savedBranding = {
        company_name: userData.company_name || null,
        company_logo_url: userData.company_logo_url || null
    };

    if (userData.subscription_plan !== undefined) {

        const storageKey = 'fastsign_plan_' + userData.email;
        const previousPlan = localStorage.getItem(storageKey);

        if (previousPlan === 'pro' && userData.subscription_plan === 'free') {
            document.getElementById('downgrade-modal').classList.remove('hidden');
        }

        localStorage.setItem(storageKey, userData.subscription_plan);

        const planNameEl = document.getElementById('plan-name-display');
        const manageBtn = document.getElementById('manage-billing-btn');
        const upgradeCard = document.getElementById('upgrade-card');
        const statusDot = document.getElementById('plan-status-dot');

        if (userData.subscription_plan === 'pro') {

            const cycleText = userData.billing_cycle === 'year' ?
                '<span class="text-sm text-gray-500 font-normal ml-1">(Annual)</span>' :
                '<span class="text-sm text-gray-500 font-normal ml-1">(Monthly)</span>';

            if (userData.cancel_at) {
                const endDate = new Date(userData.cancel_at * 1000);
                const today = new Date();
                const diffTime = Math.abs(endDate - today);
                const diffDays = Math.ceil(diffTime / (1000 * 60 * 60 * 24));

                planNameEl.innerHTML = `FastSign Unlimited ${cycleText} <span class="text-xs font-bold text-yellow-800 bg-yellow-100 border border-yellow-200 px-2.5 py-0.5 rounded-full ml-2 uppercase tracking-wider shadow-sm">Ends in ${diffDays} days</span>`;
                statusDot.className = 'w-2.5 h-2.5 bg-yellow-400 rounded-full animate-pulse';
            } else {
                planNameEl.innerHTML = `FastSign Unlimited ${cycleText} <span class="text-xs font-bold text-green-700 bg-green-100 border border-green-200 px-2.5 py-0.5 rounded-full ml-2 uppercase tracking-wider shadow-sm">Active</span>`;
                statusDot.className = 'w-2.5 h-2.5 bg-green-500 rounded-full';
            }
            manageBtn.classList.remove('hidden');
            manageBtn.classList.add('flex');
            upgradeCard.classList.add('hidden');
        } else {
            const docCount = userData.documents_count || 0;
            const trialNotice = document.getElementById('trial-notice');

            if (docCount < 5) {
                planNameEl.innerHTML = `Free Plan <span class="text-sm font-medium text-gray-500 ml-1">(${docCount}/5 uploads used)</span>`;
            } else {
                planNameEl.innerHTML = `Free Plan <span class="text-sm font-bold text-red-500 ml-1">(Limit Reached)</span>`;
            }
            statusDot.className = `w-2.5 h-2.5 ${docCount < 5 ? 'bg-green-500' : 'bg-red-500'} rounded-full`;
            if (trialNotice) trialNotice.classList.add('hidden');

            manageBtn.classList.add('hidden');
            manageBtn.classList.remove('flex');
            upgradeCard.classList.remove('hidden');
        }
    }
}

let selectedInterval = 'monthly';
const btnMonthly = document.getElementById('btn-monthly');
const btnAnnual = document.getElementById('btn-annual');
const priceDisplay = document.getElementById('price-display');
const billingSubtext = document.getElementById('billing-subtext');

btnMonthly.addEventListener('click', () => {
    selectedInterval = 'monthly';
    btnMonthly.classList.add('bg-gray-100', 'text-gray-900');
    btnMonthly.classList.remove('text-gray-500');
    btnAnnual.classList.remove('bg-gray-100', 'text-gray-900');
    btnAnnual.classList.add('text-gray-500');

    priceDisplay.innerHTML = '€9.90<span class="text-base text-gray-500 font-medium">/mo</span>';
    billingSubtext.textContent = 'Billed €9.90 every month';
});

btnAnnual.addEventListener('click', () => {
    selectedInterval = 'annual';
    btnAnnual.classList.add('bg-gray-100', 'text-gray-900');
    btnAnnual.classList.remove('text-gray-500');
    btnMonthly.classList.remove('bg-gray-100', 'text-gray-900');
    btnMonthly.classList.add('text-gray-500');

    priceDisplay.innerHTML = '€7.90<span class="text-base text-gray-500 font-medium">/mo</span>';
    billingSubtext.textContent = 'Billed €94.80 every year (-20%)';
});

async function initSettings() {
    const cachedName = localStorage.getItem('fastsign_user_name');

    if (cachedName) {
        document.getElementById('avatar-btn').textContent = getInitials(cachedName);
        document.getElementById('dropdown-name').textContent = cachedName;
    }

    const data = await requireAuth();
    if (!data) return;

    updateUI(data);
    loadSecurityActivity();

    initializeStripeConnect(data.subscription_plan);

    document.getElementById('profile-form')?.classList.remove('pointer-events-none');
    document.getElementById('subscription')?.classList.remove('pointer-events-none');

    if (window.location.hash === '#subscription') {
        requestAnimationFrame(() => {
            const subCard = document.getElementById('subscription');
            if (subCard) {
                subCard.scrollIntoView({ behavior: 'smooth', block: 'center' });
            }
        });
    }

    if (data.is_admin) {
        const adminContainer = document.getElementById('admin-menu-container');
        if (adminContainer) {
            adminContainer.innerHTML = `
                <div class="border-t border-[#E8E4D9]"></div>
                <div class="py-1">
                    <a href="admin-unlock.html" class="block px-4 py-2 text-sm font-bold text-blue-600 hover:bg-blue-50 transition">Admin Panel</a>
                </div>
            `;
        }
    }
}

document.getElementById('allow-recipient-decline-toggle')?.addEventListener('change', async (e) => {
        if (!checkTokenExp()) return;

        const isEnabled =
            e.target.checked;

        try {
            const response = await apiFetch(
                '/api/auth/settings',
                {
                    method: 'PUT',
                    body: {
                        allow_recipient_decline:
                            isEnabled
                    }
                }
            );

            if (!response.ok) {
                throw new Error();
            }

            showToast(
                isEnabled
                    ? 'Recipient declining enabled'
                    : 'Recipient declining disabled',
                'success'
            );

        } catch {
            e.target.checked =
                !isEnabled;

            showToast(
                'Failed to update setting.',
                'error'
            );
        }
    }
);

document.getElementById('save-branding-btn')?.addEventListener('click', async () => {
    if (!checkTokenExp()) return;
    const btn = document.getElementById('save-branding-btn');
    const errorEl = document.getElementById('branding-save-error');
    const companyName = document.getElementById('company-name-input')?.value.trim();

    btn.textContent = 'Saving...';
    btn.disabled = true;
    errorEl.classList.add('hidden');

    const noLogoChange = !pendingLogoFile && !pendingRemoveLogo;
    const noNameChange = (companyName || null) === savedBranding.company_name;

    if (noLogoChange && noNameChange) {
        showToast("No changes to save.", "info");
        btn.textContent = 'Save Branding';
        btn.disabled = false;
        return;
    }

    try {
        if (pendingRemoveLogo) {
            await apiFetch('/api/auth/logo', { method: 'DELETE' });
            pendingRemoveLogo = false;
        } else if (pendingLogoFile) {
            const formData = new FormData();
            formData.append('file', pendingLogoFile);
            const logoRes = await apiFetch('/api/auth/logo', {
                method: 'POST',
                body: formData
            });
            if (!logoRes.ok) {
                const err = await logoRes.json().catch(() => ({}));
                errorEl.textContent = err.detail || 'Failed to upload logo.';
                errorEl.classList.remove('hidden');
                btn.textContent = 'Save Branding';
                btn.disabled = false;
                return;
            }
            pendingLogoFile = null;
        }

        const nameRes = await apiFetch('/api/auth/settings', {
            method: 'PUT',
            body: { company_name: companyName || null }
        });

        if (nameRes.status === 401) { await redirectToExpiredLogin(nameRes); return; }

        if (nameRes.ok) {
            savedBranding = {
                company_name: companyName || null,
                company_logo_url: pendingRemoveLogo ? null : (savedBranding.company_logo_url)
            };
            showToast('Branding saved!', 'success');
        } else {
            const err = await nameRes.json().catch(() => ({}));
            errorEl.textContent = err.detail || 'Failed to save.';
            errorEl.classList.remove('hidden');
        }
    } catch {
        errorEl.textContent = 'Network error.';
        errorEl.classList.remove('hidden');
    } finally {
        btn.textContent = 'Save Branding';
        btn.disabled = false;
    }
});

const logoDropzone = document.getElementById('logo-dropzone');
const logoFileInput = document.getElementById('company-logo-file');
const removeLogoBtn = document.getElementById('remove-logo-btn');

const allowedLogoTypes = [
    'image/png',
    'image/jpeg',
    'image/webp'
];

function handleLogoFile(file) {
    if (!file) return;

    if (!allowedLogoTypes.includes(file.type)) {
        showToast('Please select a PNG, JPG or WebP image.', 'error');
        if (logoFileInput) logoFileInput.value = '';
        return;
    }

    if (file.size > 1 * 1024 * 1024) {
        showToast('Logo is too large. Maximum 1MB.', 'error');
        if (logoFileInput) logoFileInput.value = '';
        return;
    }

    pendingLogoFile = file;
    pendingRemoveLogo = false;

    const reader = new FileReader();

    reader.onload = (e) => {
        const preview = document.getElementById('logo-preview');
        const wrapper = document.getElementById('logo-preview-wrapper');
        const prompt = document.getElementById('logo-upload-prompt');

        if (preview) {
            preview.src = e.target.result;
        }

        if (wrapper) {
            wrapper.classList.remove('hidden');
        }

        if (prompt) {
            prompt.textContent = 'Drag and drop a new logo, or click to change';
        }

        if (removeLogoBtn) {
            removeLogoBtn.classList.remove('hidden');
        }
    };

    reader.readAsDataURL(file);

    if (logoFileInput) {
        logoFileInput.value = '';
    }
}

if (logoDropzone && logoFileInput) {

    // Click to browse
    logoDropzone.addEventListener('click', () => {
        logoFileInput.click();
    });

    // File selected through browser
    logoFileInput.addEventListener('change', (e) => {
        handleLogoFile(e.target.files[0]);
    });

    // Drag over
    logoDropzone.addEventListener('dragover', (e) => {
        e.preventDefault();

        logoDropzone.classList.add(
            'border-black',
            'bg-gray-50'
        );
    });

    // Drag leaves the area
    logoDropzone.addEventListener('dragleave', () => {
        logoDropzone.classList.remove(
            'border-black',
            'bg-gray-50'
        );
    });

    // File dropped
    logoDropzone.addEventListener('drop', (e) => {
        e.preventDefault();

        logoDropzone.classList.remove(
            'border-black',
            'bg-gray-50'
        );

        if (
            e.dataTransfer.files &&
            e.dataTransfer.files.length > 0
        ) {
            handleLogoFile(e.dataTransfer.files[0]);
        }
    });
}

if (removeLogoBtn) {
    removeLogoBtn.addEventListener('click', () => {
        pendingRemoveLogo = true;
        pendingLogoFile = null;

        const preview = document.getElementById('logo-preview');
        const wrapper = document.getElementById('logo-preview-wrapper');
        const prompt = document.getElementById('logo-upload-prompt');

        if (preview) preview.src = '';
        if (wrapper) wrapper.classList.add('hidden');
        if (prompt) prompt.textContent = 'Drag and drop your logo here, or click to browse';
        removeLogoBtn.classList.add('hidden');
    });
}

document.getElementById('reminder-toggle').addEventListener('change', async (e) => {
    if (!checkTokenExp()) return;
    const isEnabled = e.target.checked;
    try {
        const response = await apiFetch('/api/auth/settings', {
            method: 'PUT',
            body: { automated_reminders: isEnabled }
        });

        if (response.status === 401) {
            await redirectToExpiredLogin(response);
            return;
        }

        if (response.ok) {
            showToast(isEnabled ? "Automated reminders enabled" : "Automated reminders disabled", "success");
        } else {
            throw new Error("Failed to update");
        }
    } catch (err) {
        showToast("Failed to update setting.", "error");
        e.target.checked = !isEnabled;
    }
});

document.getElementById('save-reminder-days-btn')?.addEventListener('click', async () => {
    if (!checkTokenExp()) return;

    const input = document.getElementById('reminder-days-input');
    const btn = document.getElementById('save-reminder-days-btn');
    const days = parseInt(input.value, 10);

    if (!days || days < 1 || days > 30) {
        showToast("Please enter a number between 1 and 30.", "error");
        return;
    }

    if (days === savedReminderDays) {
        showToast("No changes to save.", "info");
        return;
    }

    const originalText = btn.textContent;
    btn.textContent = "Saving...";
    btn.disabled = true;

    try {
        const response = await apiFetch('/api/auth/settings', {
            method: 'PUT',
            body: { reminder_days: days }
        });

        if (response.status === 401) {
            await redirectToExpiredLogin(response);
            return;
        }

        if (response.ok) {
            savedReminderDays = days;
            showToast(`Reminders will be sent after ${days} day(s).`, "success");
        } else {
            throw new Error();
        }
    } catch {
        showToast("Failed to update reminder timing.", "error");
    } finally {
        btn.textContent = originalText;
        btn.disabled = false;
    }
});

document.getElementById('profile-form').addEventListener('submit', async (e) => {
    e.preventDefault();

    if (!checkTokenExp()) return;

    const newName = document.getElementById('profile-name').value.trim();

    if (newName === savedProfileName) {
        showToast("No changes to save.", "info");
        return;
    }

    const btn = e.target.querySelector('button');
    const originalText = btn.textContent;

    btn.textContent = "Saving...";
    btn.disabled = true;

    try {
        const response = await apiFetch('/api/auth/name', {
            method: 'PUT',
            body: { full_name: newName }
        });

        if (response.status === 401) {
            await redirectToExpiredLogin(response);
            return;
        }

        if (response.ok) {
            const data = await response.json();

            localStorage.setItem('fastsign_user_name', data.full_name);

            updateUI({ full_name: data.full_name, email: document.getElementById('profile-email').value });

            showToast("Profile updated successfully!", "success");
        } else {
            const errorData = await response.json();
            showToast(errorData.detail || "Failed to update profile.", "error");
        }
    } catch (error) {
        showToast("Network error. Please try again.", "error");
    } finally {
        btn.textContent = originalText;
        btn.disabled = false;
    }
});

document.getElementById('notification-toggle').addEventListener('change', async (e) => {
        if (!checkTokenExp()) return;

        const isEnabled = e.target.checked;

        updateNotificationOptionsState();

        try {
            const response = await apiFetch(
                '/api/auth/settings',
                {
                    method: 'PUT',
                    body: {
                        email_notifications: isEnabled
                    }
                }
            );

            if (response.status === 401) {
                await redirectToExpiredLogin(response);
                return;
            }

            if (response.ok) {
                showToast(
                    isEnabled
                        ? "Email notifications enabled"
                        : "Email notifications disabled",
                    "success"
                );
            } else {
                throw new Error(
                    "Failed to update"
                );
            }

        } catch (err) {

            e.target.checked = !isEnabled;

            updateNotificationOptionsState();

            showToast(
                "Failed to update setting.",
                "error"
            );
        }
    });

document.getElementById('agreement-signed-notification').addEventListener('change', async (e) => {
        if (!checkTokenExp()) return;

        const isEnabled = e.target.checked;

        try {
            const response = await apiFetch(
                '/api/auth/settings',
                {
                    method: 'PUT',
                    body: {
                        agreement_signed_notifications:
                            isEnabled
                    }
                }
            );

            if (response.status === 401) {
                await redirectToExpiredLogin(response);
                return;
            }

            if (!response.ok) {
                throw new Error(
                    "Failed to update"
                );
            }

            showToast(
                isEnabled
                    ? "Signed agreement notifications enabled"
                    : "Signed agreement notifications disabled",
                "success"
            );

        } catch (err) {

            e.target.checked = !isEnabled;

            showToast(
                "Failed to update setting.",
                "error"
            );
        }
    });

document.getElementById('agreement-declined-notification').addEventListener('change', async (e) => {
        if (!checkTokenExp()) return;

        const isEnabled = e.target.checked;

        try {
            const response = await apiFetch(
                '/api/auth/settings',
                {
                    method: 'PUT',
                    body: {
                        agreement_declined_notifications:
                            isEnabled
                    }
                }
            );

            if (response.status === 401) {
                await redirectToExpiredLogin(response);
                return;
            }

            if (!response.ok) {
                throw new Error(
                    'Failed to update setting'
                );
            }

            showToast(
                isEnabled
                    ? 'Declined agreement notifications enabled'
                    : 'Declined agreement notifications disabled',
                'success'
            );

        } catch (err) {
            e.target.checked = !isEnabled;

            showToast(
                'Failed to update setting.',
                'error'
            );
        }
    });

document.getElementById('agreement-opened-notification').addEventListener('change', async (e) => {
        if (!checkTokenExp()) return;

        const isEnabled = e.target.checked;

        try {
            const response = await apiFetch(
                '/api/auth/settings',
                {
                    method: 'PUT',
                    body: {
                        agreement_opened_notifications:
                            isEnabled
                    }
                }
            );

            if (response.status === 401) {
                await redirectToExpiredLogin(response);
                return;
            }

            if (!response.ok) {
                throw new Error(
                    "Failed to update"
                );
            }

            showToast(
                isEnabled
                    ? "Agreement opened notifications enabled"
                    : "Agreement opened notifications disabled",
                "success"
            );

        } catch (err) {

            e.target.checked = !isEnabled;

            showToast(
                "Failed to update setting.",
                "error"
            );
        }
    });
    
document.getElementById('payment-received-notification')?.addEventListener('change', async (e) => {
    if (!checkTokenExp()) return;

    const isEnabled = e.target.checked;

    try {
        const response = await apiFetch('/api/auth/settings', {
            method: 'PUT',
            body: {
                payment_received_notifications: isEnabled
            }
        });

        if (response.status === 401) {
            await redirectToExpiredLogin(response);
            return;
        }

        if (!response.ok) {
            throw new Error('Failed to update');
        }

        showToast(
            isEnabled
                ? 'Payment notifications enabled'
                : 'Payment notifications disabled',
            'success'
        );

    } catch {
        e.target.checked = !isEnabled;
        showToast('Failed to update setting.', 'error');
    }
});

const newPasswordInput = document.getElementById('new-password');
const togglePasswordBtn = document.getElementById('togglePassword');
const eyeIcon = document.getElementById('eyeIcon');

togglePasswordBtn.addEventListener('click', () => {
    if (!checkTokenExp()) return;
    if (newPasswordInput.type === 'password') {
        newPasswordInput.type = 'text';
        eyeIcon.innerHTML = `<path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M13.875 18.825A10.05 10.05 0 0112 19c-4.478 0-8.268-2.943-9.543-7a9.97 9.97 0 011.563-3.029m5.858.908a3 3 0 114.243 4.243M9.878 9.878l4.242 4.242M9.88 9.88l-3.29-3.29m7.532 7.532l3.29 3.29M3 3l3.59 3.59m0 0A9.953 9.953 0 0112 5c4.478 0 8.268 2.943 9.543 7a10.025 10.025 0 01-4.132 5.411m0 0L21 21"></path>`;
    } else {
        newPasswordInput.type = 'password';
        eyeIcon.innerHTML = `<path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M15 12a3 3 0 11-6 0 3 3 0 016 0z"></path><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M2.458 12C3.732 7.943 7.523 5 12 5c4.478 0 8.268 2.943 9.542 7-1.274 4.057-5.064 7-9.542 7-4.477 0-8.268-2.943-9.542-7z"></path>`;
    }
});

const rules = {
    length: { regex: /.{8,}/, element: document.getElementById('rule-length') },
    upper: { regex: /[A-ZΆΈΉΊΌΎΏΑ-Ω]/, element: document.getElementById('rule-upper') },
    number: { regex: /[0-9]/, element: document.getElementById('rule-number') },
    special: { regex: /[^A-Za-z0-9Ά-Ωά-ωάέήίόύώΆΈΉΊΌΎΏ]/, element: document.getElementById('rule-special') }
};

function updateRuleUI(element, isValid) {
    const svg = element.querySelector('svg');
    if (isValid) {
        element.classList.remove('text-gray-400');
        element.classList.add('text-green-600');
        svg.innerHTML = `<path stroke-linecap="round" stroke-linejoin="round" stroke-width="2.5" d="M5 13l4 4L19 7"></path>`;
        svg.setAttribute('fill', 'none');
        svg.setAttribute('stroke', 'currentColor');
    } else {
        element.classList.remove('text-green-600');
        element.classList.add('text-gray-400');
        svg.innerHTML = `<circle cx="12" cy="12" r="4"></circle>`;
        svg.setAttribute('fill', 'currentColor');
        svg.removeAttribute('stroke');
    }
}

newPasswordInput.addEventListener('input', (e) => {
    const val = e.target.value;
    Object.keys(rules).forEach(key => {
        const isValid = rules[key].regex.test(val);
        updateRuleUI(rules[key].element, isValid);
    });
});

document.getElementById('upgrade-btn').addEventListener('click', async () => {
    const btn = document.getElementById('upgrade-btn');
    btn.textContent = "Redirecting...";
    btn.disabled = true;

    try {
        const response = await apiFetch('/api/stripe/create-checkout-session', {
            method: 'POST',
            body: { interval: selectedInterval }
        });

        if (response.ok) {
            const data = await response.json();
            window.location.href = data.url;
        } else {
            showToast("Something went wrong with the payment.", "error");
            btn.textContent = "Upgrade to Unlimited";
            btn.disabled = false;
        }
    } catch (e) {
        showToast("Network error.", "error");
        btn.textContent = "Upgrade to Unlimited";
        btn.disabled = false;
    }
});

document.getElementById('manage-billing-btn').addEventListener('click', async () => {
    if (!checkTokenExp()) return;
    const btn = document.getElementById('manage-billing-btn');
    const originalHtml = btn.innerHTML;

    btn.innerHTML = `<span>Loading...</span>`;
    btn.disabled = true;

    try {
        const response = await apiFetch('/api/stripe/create-portal-session', {
            method: 'POST'
        });

        if (response.ok) {
            const data = await response.json();
            window.location.href = data.url;
        } else {
            const err = await response.json().catch(() => ({}));
            showToast(err.detail || "Could not open billing portal.", "error");
            btn.innerHTML = originalHtml;
            btn.disabled = false;
        }
    } catch (e) {
        showToast("Network error. Please try again.", "error");
        btn.innerHTML = originalHtml;
        btn.disabled = false;
    }
});

document.getElementById('password-form').addEventListener('submit', async (e) => {
    e.preventDefault();
    if (!checkTokenExp()) return;
    const currentPassword = document.getElementById('current-password').value;
    const newPassword = newPasswordInput.value;
    const confirmPassword = document.getElementById('confirm-password').value;

    if (!currentPassword && !newPassword && !confirmPassword) {
        showToast("No changes to save.", "info");
        return;
    }

    if (newPassword !== confirmPassword) {
        showToast("New passwords do not match!", "error");
        return;
    }

    if (currentPassword === newPassword) {
        showToast("New password cannot be the same as the current one!", "error");
        return;
    }

    const allValid = Object.values(rules).every(rule => rule.regex.test(newPassword));
    if (!allValid) {
        showToast("Please ensure all password rules are met.", "error");
        return;
    }

    const btn = e.target.querySelector('button[type="submit"]');
    const originalText = btn.textContent;
    btn.textContent = "Updating...";
    btn.disabled = true;

    try {
        const response = await apiFetch('/api/auth/password', {
            method: 'PUT',
            body: {
                current_password: currentPassword,
                new_password: newPassword
            }
        });

        if (response.status === 401) {
            await redirectToExpiredLogin(response);
            return;
        }

        if (response.ok) {
            localStorage.removeItem('fastsign_logged_in');
            localStorage.removeItem('fastsign_user_name');
            window.location.replace('login.html');
        } else {
            const errorData = await response.json();
            showToast(errorData.detail || "Failed to update password.", "error");
        }
    } catch (error) {
        showToast("Network error. Please try again.", "error");
    } finally {
        btn.textContent = originalText;
        btn.disabled = false;
    }
});

document.getElementById('forgot-current-password-btn').addEventListener('click', async function () {
    if (!checkTokenExp()) return;
    const userEmail = document.getElementById('profile-email').value;
    const btn = this;
    const originalText = btn.textContent;

    if (!userEmail || userEmail === "Loading...") {
        showToast("Please wait for your profile to load.", "error");
        return;
    }

    btn.textContent = "Sending...";
    btn.classList.add("opacity-50", "pointer-events-none");

    try {
        const response = await apiFetch('/api/auth/forgot-password', {
            method: 'POST',
            body: { email: userEmail }
        });

        if (response.status === 401) {
            await redirectToExpiredLogin(response);
            return;
        }

        if (response.ok) {
            showToast("A reset link has been sent to your email!", "success");

            setTimeout(() => {
                localStorage.removeItem('fastsign_logged_in');
                localStorage.removeItem('fastsign_user_name');
                window.location.replace('login.html');
            }, 2500);
        } else {
            const errorData = await response.json();
            showToast(errorData.detail || "Failed to send reset link.", "error");
            btn.textContent = originalText;
            btn.classList.remove("opacity-50", "pointer-events-none");
        }
    } catch (error) {
        showToast("Network error. Please try again.", "error");
        btn.textContent = originalText;
        btn.classList.remove("opacity-50", "pointer-events-none");
    }
});

let stripeConnectIsPro = false;

let stripeConnectHasAccount = false;

async function loadStripeCountries() {
    const response = await apiFetch('/api/payments/connect/countries');
    if (!response.ok) throw new Error('Could not load supported countries.');

    const data = await response.json();
    const select = document.getElementById('stripe-business-country');
    const names = new Intl.DisplayNames([navigator.language || 'en'], { type: 'region' });

    select.replaceChildren(new Option('Select your country', ''));

    const countries = data.countries.map(code => ({ code, name: names.of(code) || code }));
    countries.sort((a, b) => a.name.localeCompare(b.name));

    countries.forEach(country => select.add(new Option(country.name, country.code)));
    select.disabled = false;
}

async function loadStripeConnectStatus(plan) {
    stripeConnectIsPro = plan === 'pro';
    const btn = document.getElementById('stripe-connect-btn');
    const status = document.getElementById('stripe-connect-status');
    const description = document.getElementById('stripe-connect-description');
    btn.disabled = true;

    try {
        const response = await apiFetch('/api/payments/connect/status');
        if (response.status === 401) { await redirectToExpiredLogin(response); return null; }
        if (!response.ok) throw new Error('Could not check Stripe status.');

        const data = await response.json();

        stripeConnectHasAccount = data.connected;

        const countryWrap = document.getElementById('stripe-country-wrap');
        countryWrap.classList.toggle('hidden', data.connected || !stripeConnectIsPro);

        if (!data.connected && stripeConnectIsPro) {
            await loadStripeCountries();
        }

        if (!data.connected) {
            status.textContent = 'Not connected';
            description.textContent = 'Connect Stripe to receive agreement payments.';
        } else if (data.ready_for_payments) {
            status.textContent = stripeConnectIsPro ? 'Payments ready' : 'Stripe connected';
            description.textContent = 'Your Stripe account is ready to accept payments and payouts.';
        } else if (data.details_submitted) {
            status.textContent = 'Verification pending';
            description.textContent = 'Stripe may be reviewing your information or require additional details.';
        } else {
            status.textContent = 'Setup incomplete';
            description.textContent = 'Complete your business and bank account details.';
        }

        if (!stripeConnectIsPro) description.textContent += ' FastSign Unlimited is required to collect payments.';

        btn.textContent = !stripeConnectIsPro ? 'Unlimited required' : data.connected ? 'Continue setup' : 'Set up payments';
        btn.classList.toggle('hidden', data.ready_for_payments && stripeConnectIsPro);
        btn.disabled = !stripeConnectIsPro || data.ready_for_payments;
        return data;
    } catch {
        status.textContent = 'Connection unavailable';
        description.textContent = 'Could not verify Stripe. Refresh the page to try again.';
        btn.textContent = 'Unavailable';
        btn.classList.remove('hidden');
        btn.disabled = true;
        return null;
    }
}

async function startStripeOnboarding(fromRefresh = false) {
    if (!checkTokenExp() || !stripeConnectIsPro) return;

    const btn = document.getElementById('stripe-connect-btn');
    if (btn.disabled) return;

    if (!fromRefresh) sessionStorage.removeItem('fastsign_stripe_refresh_once');
    const country = stripeConnectHasAccount
        ? null
        : document.getElementById('stripe-business-country').value;

    if (!stripeConnectHasAccount && !country) {
        showToast('Please select your business registration country.', 'error');
        return;
    }
    const originalText = btn.textContent;
    btn.disabled = true;
    btn.textContent = 'Redirecting...';

    try {
        const response = await apiFetch('/api/payments/connect/onboard', {
            method: 'POST',
            body: { country }
        });
        if (response.status === 401) { await redirectToExpiredLogin(response); return; }

        const data = await response.json().catch(() => ({}));
        if (!response.ok || !data.url) throw new Error(data.detail || 'Could not start Stripe onboarding.');

        const url = new URL(data.url);
        if (url.protocol !== 'https:') throw new Error('Invalid Stripe onboarding URL.');
        window.location.assign(url.href);
    } catch (error) {
        showToast(error.message || 'Failed to connect Stripe.', 'error');
        btn.textContent = originalText;
        btn.disabled = false;
    }
}

async function initializeStripeConnect(plan) {
    const action = new URLSearchParams(window.location.search).get('stripe_connect');

    if (action) {
        const url = new URL(window.location.href);
        url.searchParams.delete('stripe_connect');
        history.replaceState(null, '', url.toString());
    }

    const data = await loadStripeConnectStatus(plan);
    if (!data) return;

    if (action === 'return') {
        sessionStorage.removeItem('fastsign_stripe_refresh_once');
        showToast(
            data.ready_for_payments ? 'Stripe payments are ready!' : 'Returned from Stripe. Verification may still be pending.',
            data.ready_for_payments ? 'success' : 'info'
        );
    }

    if (action === 'refresh' && !data.ready_for_payments && stripeConnectIsPro) {
        if (sessionStorage.getItem('fastsign_stripe_refresh_once')) {
            showToast('Stripe link expired again. Click Continue setup to retry.', 'error');
        } else {
            sessionStorage.setItem('fastsign_stripe_refresh_once', '1');
            await startStripeOnboarding(true);
        }
    }
}

document.getElementById('stripe-connect-btn')?.addEventListener('click', () => startStripeOnboarding());

document.addEventListener('DOMContentLoaded', initSettings);

const avatarBtn = document.getElementById('avatar-btn');
const dropdown = document.getElementById('avatar-dropdown');
avatarBtn.addEventListener('click', (e) => {
    e.stopPropagation();
    dropdown.classList.toggle('hidden');
});
document.addEventListener('click', (e) => {
    if (!dropdown.contains(e.target) && !avatarBtn.contains(e.target)) {
        dropdown.classList.add('hidden');
    }
});

const logoutBtn = document.getElementById('logout-btn');
if (logoutBtn) {
    logoutBtn.addEventListener('click', () => logout('login.html'));
}

function openDeleteAccountModal() {
    if (!checkTokenExp()) return;
    document.getElementById('delete-account-modal').classList.remove('hidden');
}

function closeDeleteAccountModal() {
    if (!checkTokenExp()) return;
    document.getElementById('delete-account-modal').classList.add('hidden');
    document.getElementById('delete-account-password').value = '';
}

document.getElementById('confirm-delete-account-btn').addEventListener('click', async function () {
    if (!checkTokenExp()) return;
    const passwordInput = document.getElementById('delete-account-password');
    const currentPassword = passwordInput.value;
    if (!currentPassword.trim()) {
        showToast('Enter your current password to confirm deletion.', 'error');
        passwordInput.focus();
        return;
    }
    const btn = this;
    const originalText = btn.textContent;
    btn.textContent = "Deleting...";
    btn.disabled = true;

    try {
        const response = await apiFetch('/api/auth/account', {
            method: 'DELETE',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ current_password: currentPassword })
        });

        if (response.ok) {
            localStorage.clear();

            window.location.replace('index.html');
        } else {
            const errorData = await response.json();
            showToast(errorData.detail || "Failed to delete account.", "error");
            btn.textContent = originalText;
            btn.disabled = false;
            closeDeleteAccountModal();
        }
    } catch (error) {
        showToast("Network error. Please try again.", "error");
        btn.textContent = originalText;
        btn.disabled = false;
    }
});

async function loadSecurityActivity() {
    const area = document.getElementById('security-activity');
    if (!area) return;
    try {
        const response = await apiFetch('/api/auth/security/activity');
        if (!response.ok) throw new Error('Could not load security activity');
        const data = await response.json();
        area.replaceChildren();
        if (!data.events.length) {
            area.textContent = 'No security activity recorded yet.';
            return;
        }
        const labels = {
            sign_in: 'Sign-in', new_device: 'New browser detected',
            repeated_failed_logins: 'Unsuccessful sign-in attempts',
            password_changed: 'Password changed', password_reset: 'Password reset',
            sessions_revoked: 'All sessions revoked'
        };
        for (const event of data.events) {
            const item = document.createElement('div');
            const warning = event.type === 'new_device' || event.type === 'repeated_failed_logins';
            item.className = warning
                ? 'rounded-xl border border-amber-200 bg-amber-50 p-3'
                : 'rounded-xl border border-gray-100 bg-gray-50 p-3';
            const heading = document.createElement('p');
            heading.className = 'font-semibold text-gray-900';
            heading.textContent = labels[event.type] || 'Security event';
            const details = document.createElement('p');
            details.className = 'text-xs text-gray-600 mt-1';
            details.textContent = event.details;
            const meta = document.createElement('p');
            meta.className = 'text-xs text-gray-400 mt-2';
            let formattedDate = '';
            if (event.created_at) {
                let dateStr = event.created_at;
                if (!/(Z|[+-]\d{2}:\d{2})$/i.test(dateStr)) dateStr += 'Z';

                const dateObj = new Date(dateStr);
                if (!isNaN(dateObj.getTime())) {
                    formattedDate = dateObj.toLocaleDateString('en-US') + ' ' +
                        dateObj.toLocaleTimeString('en-US', {
                            hour: '2-digit', minute: '2-digit', hour12: true
                        }).replace(/\b(AM|PM)\b/g, m => m.toLowerCase());
                }
            }
            meta.textContent = [formattedDate, event.device, event.ip].filter(Boolean).join(' · ');
            item.append(heading, details, meta);
            area.appendChild(item);
        }
    } catch (e) {
        area.textContent = 'Security activity is temporarily unavailable.';
    }
}

document.getElementById('logout-all-devices')?.addEventListener('click', async function () {
    const password = document.getElementById('logout-all-password').value;
    if (!password) {
        showToast('Enter your current password first.', 'error');
        return;
    }
    const button = this;
    button.disabled = true;
    try {
        const response = await apiFetch('/api/auth/security/logout-all', {
            method: 'POST', body: { current_password: password }
        });
        if (!response.ok) {
            const error = await response.json().catch(() => ({}));
            showToast(error.detail || 'Could not log out of all devices.', 'error');
            return;
        }
        localStorage.removeItem('fastsign_logged_in');
        localStorage.removeItem('fastsign_user_name');
        window.location.replace('login.html');
    } catch (_) {
        showToast('Network error. Try again.', 'error');
    } finally {
        button.disabled = false;
        document.getElementById('logout-all-password').value = '';
    }
});

// Explicit listeners instead of inline HTML handlers; compatible with enforced CSP.
document.getElementById('open-delete-account-modal-btn')?.addEventListener('click', openDeleteAccountModal);
document.getElementById('close-delete-account-modal-btn')?.addEventListener('click', closeDeleteAccountModal);
document.getElementById('acknowledge-downgrade-btn')?.addEventListener('click', () => {
    document.getElementById('downgrade-modal')?.classList.add('hidden');
});

document.getElementById('download-privacy-export')?.addEventListener('click', async function () {
    if (!checkTokenExp()) return;
    const input = document.getElementById('privacy-export-password');
    if (!input.value) return showToast('Enter your current password.', 'error');

    this.disabled = true;
    try {
        const response = await apiFetch('/api/auth/privacy/export', {
            method: 'POST',
            body: { current_password: input.value }
        });
        if (!response.ok) {
            const error = await response.json().catch(() => ({}));
            throw new Error(error.detail || 'Could not export account data.');
        }

        const url = URL.createObjectURL(await response.blob());
        const link = document.createElement('a');
        link.href = url;
        link.download = 'fastsign-account-data.json';
        document.body.appendChild(link);
        link.click();
        link.remove();
        setTimeout(() => URL.revokeObjectURL(url), 1000);
        showToast('Account data downloaded.', 'success');
    } catch (error) {
        showToast(error.message || 'Export failed.', 'error');
    } finally {
        input.value = '';
        this.disabled = false;
    }
});
