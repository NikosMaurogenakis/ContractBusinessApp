const EXPIRES_ON_LABELS = {
    en: 'Expires on',
    el: 'Λήγει στις',
    de: 'Läuft ab am',
    fr: 'Expire le',
    es: 'Vence el',
    it: 'Scade il',
    pt: 'Expira em',
    nl: 'Verloopt op',
    pl: 'Wygasa',
    zh: '截止日期',
    ja: '有効期限',
    ko: '만료일',
    tr: 'Son geçerlilik tarihi',
    id: 'Berakhir pada',
    sv: 'Upphör att gälla',
    da: 'Udløber den',
    no: 'Utløper',
    cs: 'Platnost končí',
    ro: 'Expiră la',
    uk: 'Термін дії до'
};

let currentSignerExpiration = null;

function renderSignerExpiration(expiresOn) {
    currentSignerExpiration = expiresOn || null;

    const note = document.getElementById('sign-expiration-note');
    if (!note) return;

    const valid = /^\d{4}-\d{2}-\d{2}$/.test(
        currentSignerExpiration || ''
    );

    note.classList.toggle('hidden', !valid);

    if (!valid) return;

    const lang = document.documentElement.lang || 'en';

    const date = new Date(
        `${currentSignerExpiration}T12:00:00Z`
    );

    document.getElementById('sign-expiration-label').textContent =
        EXPIRES_ON_LABELS[lang] || EXPIRES_ON_LABELS.en;

    document.getElementById('sign-expiration-date').textContent =
        new Intl.DateTimeFormat(lang, {
            year: 'numeric',
            month: 'short',
            day: 'numeric',
            timeZone: 'UTC'
        }).format(date);
}

new MutationObserver(() => {
    if (currentSignerExpiration) {
        renderSignerExpiration(currentSignerExpiration);
    }
}).observe(
    document.documentElement,
    {
        attributes: true,
        attributeFilter: ['lang']
    }
);
let currentRecipientFields = [];
let canDeclineAgreement = false;
let currentAgreementPayment = null;

const SIGN_BACKEND_ERROR_KEYS = {
    'Document not found': 'documentNotFound',
    'Document not found.': 'documentNotFound',
    'Invalid or missing signing session': 'invalidSigningSession',
    'Missing signer identifier': 'invalidSigningSession',
    'Signer not found': 'signerNotFound',
    'Signer not found for this document': 'signerNotFound',

    'You have already signed this document': 'alreadySigned',
    'Document is already fully signed': 'alreadySigned',
    'Document is already signed': 'alreadySigned',

    'A signed agreement cannot be declined': 'cannotDeclineSigned',
    'Declining this agreement is disabled by the sender': 'declineDisabled',
    'Decline reason must be 500 characters or fewer.': 'declineReasonTooLong',
    'A signer who has already signed cannot decline': 'cannotDeclineAfterSigning',
    'Decline is only available to an assigned recipient': 'declineAssignedOnly',

    'Signature cannot be empty': 'drawSignatureError',
    'Name cannot be blank': 'invalidFullName',
    'Name must contain only letters': 'invalidFullName',
    'Email must contain only standard English characters': 'invalidEmail',

    'Invalid recipient field': 'completeRequiredFields',
    'Duplicate recipient field value': 'completeRequiredFields'
};

function paymentCurrencyFactor(currency) {
    const zeroDecimal = new Set([
        'bif', 'clp', 'djf', 'gnf', 'jpy', 'kmf', 'krw', 'mga',
        'pyg', 'rwf', 'ugx', 'vnd', 'vuv', 'xaf', 'xof', 'xpf'
    ]);
    return zeroDecimal.has(String(currency || '').toLowerCase()) ? 1 : 100;
}

function translateSignerBackendError(detail, fallbackKey = 'failedToSign') {
    if (!detail || typeof detail !== 'string') {
        return signT(fallbackKey);
    }

    const exactKey = SIGN_BACKEND_ERROR_KEYS[detail];

    if (exactKey) {
        return signT(exactKey);
    }

    const dynamicPatterns = [
        [/^(.+) is required$/, 'fieldRequired'],
        [/^(.+) is too long$/, 'fieldTooLong'],
        [/^(.+) must be a valid number$/, 'fieldInvalidNumber'],
        [/^(.+) must be a valid date$/, 'fieldInvalidDate'],
        [/^Invalid value for (.+)$/, 'fieldInvalidValue']
    ];

    for (const [pattern, key] of dynamicPatterns) {
        const match = detail.match(pattern);

        if (match) {
            return `${match[1]}: ${signT(key)}`;
        }
    }

    return signT(fallbackKey);
}

function translateSignValidationResponse(errData) {
    const { fieldErrors, generalMessage } =
        extractFieldErrors(errData);

    const validationKeys = [];

    Object.keys(fieldErrors).forEach(field => {
        if (field === 'signer_name') {
            validationKeys.push('invalidFullName');
        } else if (field === 'signer_email') {
            validationKeys.push('invalidEmail');
        } else if (field === 'signature_data') {
            validationKeys.push('drawSignatureError');
        } else if (field === 'recipient_field_values') {
            validationKeys.push('completeRequiredFields');
        }
    });

    const uniqueKeys = [...new Set(validationKeys)];

    if (uniqueKeys.length > 0) {
        return (
            signT('validationPrefix') +
            uniqueKeys
                .map(key => signT(key))
                .join(signT('validationSeparator')) +
            signT('validationSuffix')
        );
    }

    if (generalMessage) {
        return translateSignerBackendError(
            generalMessage,
            'failedToSign'
        );
    }

    return signT('failedToSign');
}

function showFastSignBrand() {
    const brand = document.getElementById('sign-brand');
    if (!brand) return;
    brand.innerHTML = 'FastSign<span class="text-blue-600">.</span>';
    brand.style.opacity = '1';
}

function showUnavailableState(reason = null) {
    const unavailableScreen = document.getElementById('unavailable-screen');
    const unavailableTitle = document.getElementById('unavailable-title');
    const unavailableMessage = document.getElementById('unavailable-message');
    const gate = document.getElementById('security-gate');
    const mainContent = document.getElementById('main-signing-content');

    if (!unavailableScreen) return;

    showFastSignBrand();

    let titleKey;
    let messageKey;

    if (reason === 'document_cancelled') {
        titleKey = 'unavailableCancelledTitle';
        messageKey = 'unavailableCancelledMessage';
    } else if (reason === 'document_declined') {
        titleKey = 'unavailableDeclinedTitle';
        messageKey = 'unavailableSigningMessage';
    } else if (reason === 'document_expired') {
        titleKey = 'unavailableExpiredTitle';
        messageKey = 'unavailableSigningMessage';
    } else {
        titleKey = 'linkUnavailable';
        messageKey = 'linkUnavailableMessage';
    }

    unavailableTitle.dataset.i18n = titleKey;
    unavailableMessage.dataset.i18n = messageKey;

    unavailableTitle.textContent = signT(titleKey);
    unavailableMessage.textContent = signT(messageKey);

    unavailableScreen.classList.remove('hidden');
    gate?.classList.add('hidden');
    mainContent?.classList.add('hidden');
}

function formatAgreementPayment(payment) {
    if (
        !payment ||
        !Number.isFinite(
            Number(payment.amount_cents)
        )
    ) {
        return '';
    }

    return new Intl.NumberFormat(
        document.documentElement.lang || 'en',
        {
            style: 'currency',
            currency:
                payment.currency || 'EUR'
        }
    ).format(
        Number(payment.amount_cents) / paymentCurrencyFactor(payment.currency)
    );
}


function renderAgreementPayment(payment) {
    currentAgreementPayment =
        payment || null;

    const summary =
        document.getElementById(
            'payment-summary'
        );

    const amount =
        document.getElementById(
            'payment-summary-amount'
        );

    const description =
        document.getElementById(
            'payment-summary-description'
        );

    const submitLabel =
        document.getElementById(
            'submit-btn-label'
        );

    const submitAmount =
        document.getElementById(
            'submit-payment-amount'
        );

    if (!payment) {
        summary?.classList.add('hidden');

        if (submitLabel) {
            submitLabel.dataset.i18n =
                'signButton';

            submitLabel.textContent =
                signT('signButton');
        }

        submitAmount?.classList.add(
            'hidden'
        );

        return;
    }

    const formattedAmount =
        formatAgreementPayment(payment);

    if (amount) {
        amount.textContent =
            formattedAmount;
    }

    if (
        description &&
        payment.description
    ) {
        description.textContent =
            payment.description;

        description.classList.remove(
            'hidden'
        );
    } else {
        description?.classList.add(
            'hidden'
        );

        if (description) {
            description.textContent = '';
        }
    }

    summary?.classList.remove('hidden');

    if (submitLabel) {
        submitLabel.dataset.i18n =
            'signAndPayButton';

        submitLabel.textContent =
            signT('signAndPayButton');
    }

    if (submitAmount) {
        submitAmount.textContent =
            formattedAmount;

        submitAmount.classList.remove(
            'hidden'
        );
    }
}


function showPaymentPendingState(
    payment,
    token,
    messageKey = 'paymentStillRequired'
) {
    const mainContent =
        document.getElementById(
            'main-signing-content'
        );

    if (!mainContent) return;
    showFastSignBrand();

    mainContent.classList.remove(
        'hidden'
    );

    document
        .getElementById(
            'security-gate'
        )
        ?.classList.add('hidden');

    document
        .getElementById(
            'unavailable-screen'
        )
        ?.classList.add('hidden');

    mainContent.innerHTML = `
        <div class="text-center py-10">

            <div class="w-20 h-20 bg-blue-50 text-blue-600 rounded-full flex items-center justify-center mx-auto mb-6 border border-blue-200">
                <svg
                    class="w-10 h-10"
                    fill="none"
                    stroke="currentColor"
                    viewBox="0 0 24 24"
                >
                    <path
                        stroke-linecap="round"
                        stroke-linejoin="round"
                        stroke-width="2"
                        d="M3 10h18M7 15h2m4 0h2M5 19h14a2 2 0 002-2V7a2 2 0 00-2-2H5a2 2 0 00-2 2v10a2 2 0 002 2z"
                    ></path>
                </svg>
            </div>

            <h1
                class="text-3xl font-extrabold text-black mb-3"
            >
                ${signT(
                    'signatureCompletePaymentPending'
                )}
            </h1>

            <p
                id="payment-pending-message"
                class="text-gray-600 max-w-md mx-auto mb-6"
            ></p>

            <div
                class="inline-flex items-center justify-center px-5 py-3 bg-gray-50 border border-gray-200 rounded-xl mb-6"
            >
                <span
                    id="payment-pending-amount"
                    class="text-xl font-extrabold text-black"
                ></span>
            </div>
            
            <p data-i18n="adaptivePricingNotice"
            class="text-xs text-gray-500 leading-relaxed max-w-sm mx-auto mb-5">
                ${signT('adaptivePricingNotice')}
            </p>

            <div>
                <button
                    id="payment-continue-btn"
                    type="button"
                    class="w-full max-w-sm bg-black text-white font-bold py-4 px-6 rounded-xl hover:bg-gray-800 transition-colors"
                >
                    ${signT(
                        'continueToPayment'
                    )}
                </button>
            </div>

            <p
                id="payment-pending-error"
                class="hidden text-sm font-semibold text-red-500 mt-4"
            ></p>

        </div>
    `;

    document
        .getElementById(
            'payment-pending-message'
        )
        .textContent =
            signT(messageKey);

    document
        .getElementById(
            'payment-pending-amount'
        )
        .textContent =
            formatAgreementPayment(
                payment
            );

    document
        .getElementById(
            'payment-continue-btn'
        )
        ?.addEventListener(
            'click',
            () => {
                startAgreementPayment(
                    token
                );
            }
        );
}

async function startAgreementPayment(
    token,
    downloadUrl = null
) {
    if (downloadUrl) {
        sessionStorage.setItem(
            `fastsign_download_${token}`,
            downloadUrl
        );
    }

    const pendingButton =
        document.getElementById(
            'payment-continue-btn'
        );

    const pendingError =
        document.getElementById(
            'payment-pending-error'
        );

    const originalButtonText =
        pendingButton
            ? pendingButton.textContent
            : null;

    if (pendingButton) {
        pendingButton.disabled = true;

        pendingButton.textContent =
            signT('startingPayment');
    }

    pendingError?.classList.add(
        'hidden'
    );

    try {
        const response =
            await apiFetch(
                `/api/payments/documents/${encodeURIComponent(token)}/checkout`,
                {
                    method: 'POST'
                }
            );

        const data =
            await response
                .json()
                .catch(() => ({}));

        if (!response.ok) {
            throw new Error(
                data.detail ||
                signT(
                    'paymentStartFailed'
                )
            );
        }

        if (data.paid === true) {
            goToSuccessPage(
                token
            );

            return true;
        }

        if (data.url) {
            window.location.href =
                data.url;

            return true;
        }

        throw new Error(
            signT(
                'paymentStartFailed'
            )
        );

    } catch (error) {
        console.error(error);

        if (
            currentAgreementPayment
        ) {
            showPaymentPendingState(
                currentAgreementPayment,
                token,
                'paymentStartFailed'
            );
        }

        const newError =
            document.getElementById(
                'payment-pending-error'
            );

        if (newError) {
            newError.textContent =
                error.message ||
                signT(
                    'paymentStartFailed'
                );

            newError.classList.remove(
                'hidden'
            );
        }

        return false;

    } finally {
        if (
            pendingButton &&
            document.body.contains(
                pendingButton
            )
        ) {
            pendingButton.disabled =
                false;

            pendingButton.textContent =
                originalButtonText;
        }
    }
}

async function establishSigningSession(
    token,
    magicToken,
    signerId
) {
    if (!magicToken) {
        return {
            ok: true,
            detail: null
        };
    }

    const response = await apiFetch(
        `/documents/${token}/signing-session`,
        {
            method: 'POST',
            body: {
                magic: magicToken,
                signer: signerId || null
            }
        }
    );

    if (!response.ok) {
        const data =
            await response.json().catch(() => ({}));

        return {
            ok: false,
            detail: data.detail || null
        };
    }

    const cleanParams = new URLSearchParams();

    cleanParams.set('token', token);

    if (signerId) {
        cleanParams.set('signer', signerId);
    }

    window.history.replaceState(
        {},
        '',
        `${window.location.pathname}?${cleanParams.toString()}`
    );

    return {
        ok: true,
        detail: null
    };
}

window.addEventListener('pageshow', function (event) {
    const navigation =
        window.performance &&
        window.performance.getEntriesByType('navigation')[0];

    const isBackForward =
        event.persisted ||
        (navigation && navigation.type === 'back_forward');

    if (isBackForward) {
        window.location.reload();
    }
});

document.addEventListener('DOMContentLoaded', async () => {
    await window.FastSignI18n?.ready;
    const urlParams = new URLSearchParams(window.location.search);
    const hashParams = new URLSearchParams(
        window.location.hash.substring(1)
    );

    const token = urlParams.get('token');
    const magicToken = hashParams.get('magic');
    const signerId = urlParams.get('signer');

    const gate = document.getElementById('security-gate');
    const unavailableScreen = document.getElementById('unavailable-screen');
    const mainContent = document.getElementById('main-signing-content');
    const detailsContainer = document.getElementById('signer-details-container');
    const gateError = document.getElementById('gate-error');

    if (!token) {
        showUnavailableState();
        return;
    }

    if (magicToken) {
        try {
            const sessionResult =
                await establishSigningSession(
                    token,
                    magicToken,
                    signerId
                );

            if (!sessionResult.ok) {
                showUnavailableState(
                    sessionResult.detail
                );

                return;
            }

        } catch (error) {
            console.error(
                "Failed to establish signing session:",
                error
            );

            showUnavailableState();
            return;
        }
    }

    window.checkAccess = async function () {
        try {
            let fetchPath = `/documents/${token}/status`;

            if (signerId) {
                fetchPath += `?signer=${encodeURIComponent(signerId)}`;
            }

            const response = await apiFetch(fetchPath);

            if (!response.ok) {
                const errorData =
                    await response.json().catch(() => ({}));

                showUnavailableState(
                    errorData.detail || null
                );

                return false;
            }

            const data = await response.json();

            renderSignerExpiration(data.expires_on);
            
            currentAgreementPayment = data.payment || null;

            canDeclineAgreement =
                data.can_decline === true;

            const moreActions =
                document.getElementById('sign-more-actions');

            if (moreActions) {
                moreActions.classList.toggle(
                    'hidden',
                    !canDeclineAgreement
                );
            }

            currentRecipientFields =
                Array.isArray(data.recipient_fields)
                    ? data.recipient_fields
                    : [];

            renderRecipientFields(currentRecipientFields);

            if (
                !data.is_multi_signer &&
                data.status === 'signed'
            ) {
                const paymentReturn =
                    urlParams.get('payment');

                const payment =
                    data.payment;

                if (
                    payment &&
                    payment.status === 'paid'
                ) {
                    if (
                        paymentReturn === 'success'
                    ) {
                        goToSuccessPage(
                            token
                        );

                        return false;
                    }

                    showUnavailableState();

                    gate.classList.add(
                        'hidden'
                    );

                    return false;
                }

                if (
                    payment &&
                    payment.status !== 'paid'
                ) {
                    const messageKey =
                        paymentReturn === 'cancelled'
                            ? 'paymentCancelled'
                            : 'paymentStillRequired';

                    showPaymentPendingState(
                        payment,
                        token,
                        messageKey
                    );

                    if (
                        paymentReturn === 'success'
                    ) {
                        await startAgreementPayment(
                            token
                        );
                    }

                    return false;
                }

                showUnavailableState();

                gate.classList.add('hidden');

                return false;
            }

            if (data.is_multi_signer && data.signer_status === 'signed') {
                showPostSignState(data.all_signed, token, signerId);
                return false;
            }

            const documentTitle = document.getElementById('document-title');

            const senderName = document.getElementById('sender-name');

            if (data.title) {
                documentTitle.textContent =
                    data.title;

                documentTitle.removeAttribute(
                    'data-i18n'
                );
            } else {
                documentTitle.dataset.i18n =
                    'secureDocument';

                documentTitle.textContent =
                    signT('secureDocument');
            }

            if (data.sender_name) {
                senderName.textContent =
                    data.sender_name;

                senderName.removeAttribute(
                    'data-i18n'
                );
            } else {
                senderName.dataset.i18n =
                    'secureSender';

                senderName.textContent =
                    signT('secureSender');
            }
            document.getElementById('sender-email').textContent = data.sender_email ? `<${data.sender_email}>` : "";

            const brandEl = document.getElementById('sign-brand');

            if (brandEl) {
                if (data.company_name || data.company_logo_url) {
                    const safeLogo = typeof data.company_logo_url === 'string' &&
                        /^\/logos\/[a-z0-9_-]+_[0-9a-f]{8}\.(?:png|jpg|jpeg|webp|svg)$/i.test(data.company_logo_url)
                        ? data.company_logo_url : null;

                    brandEl.replaceChildren();
                    const wrapper = document.createElement('div');
                    wrapper.style.cssText = 'display:flex; align-items:center; gap:8px;';

                    if (safeLogo) {
                        const logoImage = document.createElement('img');
                        logoImage.src = safeLogo;
                        logoImage.alt = data.company_name || signT('companyLogo');
                        logoImage.style.cssText = 'height:28px; width:auto; max-width:120px; object-fit:contain;';
                        wrapper.appendChild(logoImage);
                    }

                    if (data.company_name) {
                        const name = document.createElement('span');
                        name.textContent = data.company_name;
                        name.style.cssText = 'font-weight:800; font-size:1.1rem; color:#1A1A1A; letter-spacing:-0.01em;';
                        wrapper.appendChild(name);
                    }
                    brandEl.appendChild(wrapper);
                }

                const logo = brandEl.querySelector('img');
                if (logo && !data.company_name) {
                    logo.dataset.i18nAlt =
                        'companyLogo';

                    logo.alt =
                        signT('companyLogo');
                }

                const showBrand = () => {
                    requestAnimationFrame(() => {
                        brandEl.style.opacity = '1';
                    });
                };

                if (logo && !logo.complete) {
                    logo.addEventListener('load', showBrand, { once: true });
                    logo.addEventListener('error', showBrand, { once: true });
                } else {
                    showBrand();
                }
            }

            renderAgreementPayment(
                data.payment
            );

            gate.classList.add('hidden');
            mainContent.classList.remove('hidden');
            detailsContainer.classList.remove('hidden');

            if (data.signer_email) {
                const emailInput =
                    document.getElementById('signer-email-input');

                emailInput.value = data.signer_email;
                emailInput.readOnly = true;

                emailInput.classList.add(
                    'bg-gray-100',
                    'cursor-not-allowed',
                    'text-gray-500'
                );
            }

            loadPdfIntoIframe(
                token,
                signerId
            );

            setTimeout(resizeCanvas, 300);

            return true;

        } catch (error) {
            console.error("Connection error:", error);
            showUnavailableState();
            return false;
        }
    };

    const nameInputForHint = document.getElementById('signer-name-input');
    if (nameInputForHint && !document.getElementById('signer-name-hint')) {
        nameInputForHint.insertAdjacentHTML('afterend', `
            <p id="signer-name-hint" data-i18n="nameHint" class="text-xs text-gray-400 mt-1">${signT('nameHint')}</p>
        `);
    }

    const emailInputForClear = document.getElementById('signer-email-input');

    if (nameInputForHint) {
        nameInputForHint.addEventListener('input', () => {
            nameInputForHint.classList.remove('border-red-500', 'ring-2', 'ring-red-500');
        });
    }
    if (emailInputForClear) {
        emailInputForClear.addEventListener('input', () => {
            emailInputForClear.classList.remove('border-red-500', 'ring-2', 'ring-red-500');
        });
    }

    await checkAccess();
});

const signMoreActionsBtn = document.getElementById('sign-more-actions-btn');
const signMoreActionsMenu = document.getElementById('sign-more-actions-menu');
const declineToSignBtn = document.getElementById('decline-to-sign-btn');
const declineSignModal = document.getElementById('decline-sign-modal');
const declineReason = document.getElementById('decline-reason');
const declineReasonCount = document.getElementById('decline-reason-count');
const keepSigningBtn = document.getElementById('keep-signing-btn');
const confirmDeclineBtn = document.getElementById('confirm-decline-btn');

function closeSignMoreActionsMenu() {
    signMoreActionsMenu?.classList.add('hidden');
}

function openDeclineSignModal() {
    closeSignMoreActionsMenu();

    declineSignModal?.classList.remove('hidden');
}

function closeDeclineSignModal() {
    declineSignModal?.classList.add('hidden');

    if (declineReason) declineReason.value = '';
    if (declineReasonCount) declineReasonCount.textContent = '0 / 500';
}

declineReason?.addEventListener('input', () => {
    if (declineReasonCount) {
        declineReasonCount.textContent =
            `${declineReason.value.length} / 500`;
    }
});

signMoreActionsBtn?.addEventListener(
    'click',
    (event) => {
        event.stopPropagation();

        signMoreActionsMenu?.classList.toggle(
            'hidden'
        );
    }
);

confirmDeclineBtn?.addEventListener('click', async () => {
        const reason =
            declineReason?.value.trim() || '';

        if (!canDeclineAgreement) return;

        const params =
            new URLSearchParams(
                window.location.search
            );

        const token =
            params.get('token');

        const signerId =
            params.get('signer');

        if (!token) return;

        const originalText =
            confirmDeclineBtn.textContent;

        confirmDeclineBtn.textContent = signT('declining');

        confirmDeclineBtn.disabled = true;

        try {
            let path =
                `/documents/${encodeURIComponent(token)}/decline`;

            if (signerId) {
                path +=
                    `?signer=${encodeURIComponent(signerId)}`;
            }

            const response =
                await apiFetch(
                    path,
                    {
                        method: 'POST',
                        body: {
                            reason
                        }
                    }
                );

            const data =
                await response
                    .json()
                    .catch(() => ({}));

            if (!response.ok) {

                if (
                    data.detail === 'document_cancelled' ||
                    data.detail === 'document_declined' ||
                    data.detail === 'document_expired'
                ) {
                    closeDeclineSignModal();

                    showUnavailableState(
                        data.detail
                    );

                    return;
                }

                alert(
                    translateSignerBackendError(
                        data.detail,
                        'failedDecline'
                    )
                );

                return;
            }

            closeDeclineSignModal();
            showFastSignBrand();

            canDeclineAgreement = false;

            const moreActions =
                document.getElementById(
                    'sign-more-actions'
                );

            moreActions?.classList.add(
                'hidden'
            );

            const mainContent =
                document.getElementById(
                    'main-signing-content'
                );

            mainContent.innerHTML = `
                <div class="text-center py-12">
                    <div class="w-20 h-20 bg-gray-100 text-gray-600 rounded-full flex items-center justify-center mx-auto mb-6">
                        <svg class="w-10 h-10" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                            <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M6 18L18 6M6 6l12 12"></path>
                        </svg>
                    </div>

                    <h1 data-i18n="agreementDeclinedTitle"
                        class="text-3xl font-extrabold text-black mb-3">
                        ${signT('agreementDeclinedTitle')}
                    </h1>

                    <p data-i18n="agreementDeclinedMessage"
                    class="text-gray-600 max-w-md mx-auto">
                        ${signT('agreementDeclinedMessage')}
                    </p>
                </div>
            `;

        } catch (error) {
            console.error(error);
            alert(signT('networkError'));

        } finally {
            confirmDeclineBtn.textContent =
                originalText;

            confirmDeclineBtn.disabled = false;
        }
    }
);

declineToSignBtn?.addEventListener(
    'click',
    () => {
        if (!canDeclineAgreement) return;

        openDeclineSignModal();
    }
);

keepSigningBtn?.addEventListener(
    'click',
    closeDeclineSignModal
);

document.addEventListener(
    'click',
    (event) => {
        if (
            !event.target.closest('#sign-more-actions')
        ) {
            closeSignMoreActionsMenu();
        }
    }
);

function loadPdfIntoIframe(token, signerId) {
    let pdfUrl =
        `${API_URL}/documents/view/${token}`;

    if (signerId) {
        pdfUrl +=
            `?signer=${encodeURIComponent(signerId)}`;
    }

    pdfUrl +=
        `#navpanes=0&toolbar=0&view=FitH`;

    const iframe =
        document.getElementById('pdf-iframe');

    if (iframe) {
        iframe.src = pdfUrl;
    }
}

function goToSuccessPage(token, signerId = null, downloadUrl = null) {
    if (downloadUrl) {
        sessionStorage.setItem(
            `fastsign_download_${token}`,
            downloadUrl
        );
    }

    sessionStorage.setItem('fastsign_success_allowed', 'true');
    
    const params = new URLSearchParams();
    params.set('token', token);

    if (signerId) {
        params.set('signer', signerId);
    }

    window.location.href = `success.html?${params.toString()}`;
}

function showPostSignState(allSigned, token, signerId) {
    showFastSignBrand();
    const mainContentEl =
        document.getElementById('main-signing-content');

    document
        .getElementById('security-gate')
        .classList.add('hidden');

    document
        .getElementById('unavailable-screen')
        .classList.add('hidden');

    mainContentEl.classList.remove('hidden');

    if (allSigned) {
        mainContentEl.innerHTML = `
            <div class="text-center py-12">
                <div class="w-20 h-20 bg-green-100 text-green-600 rounded-full flex items-center justify-center mx-auto mb-6 shadow-sm">
                    <svg class="w-10 h-10" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                        <path stroke-linecap="round" stroke-linejoin="round" stroke-width="3" d="M5 13l4 4L19 7"></path>
                    </svg>
                </div>

                <h1 data-i18n="documentSigned"
                    class="text-3xl font-extrabold text-black mb-3">
                    ${signT('documentSigned')}
                </h1>

                <p data-i18n="allSignersCompleted"
                class="text-gray-600 max-w-md mx-auto mb-8">
                    ${signT('allSignersCompleted')}
                </p>

                <a href="${API_URL}/documents/view-signed/${encodeURIComponent(token)}?signer=${encodeURIComponent(signerId || '')}"
                   target="_blank"
                   rel="noopener noreferrer"
                   class="inline-flex items-center gap-2 bg-black text-white font-bold px-8 py-4 rounded-xl hover:bg-gray-800 transition">
                    <svg class="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                        <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M4 16v1a3 3 0 003 3h10a3 3 0 003-3v-1m-4-4l-4 4m0 0l-4-4m4 4V4"></path>
                    </svg>

                    <span data-i18n="downloadSignedDocument">
                        ${signT('downloadSignedDocument')}
                    </span>
                </a>
            </div>
        `;
    } else {
        mainContentEl.innerHTML = `
            <div class="text-center py-12">
                <div class="w-20 h-20 bg-blue-100 text-blue-600 rounded-full flex items-center justify-center mx-auto mb-6 shadow-sm">
                    <svg class="w-10 h-10" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                        <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M12 8v4l3 3m6-3a9 9 0 11-18 0 9 9 0 0118 0z"></path>
                    </svg>
                </div>

                <h1 data-i18n="alreadySigned"
                    class="text-3xl font-extrabold text-black mb-3">
                    ${signT('alreadySigned')}
                </h1>

                <p data-i18n="waitingOtherSigners"
                class="text-gray-600 max-w-md mx-auto">
                    ${signT('waitingOtherSigners')}
                </p>
            </div>
        `;

        startWaitingPoll(token, signerId);
    }
}

const canvas = document.getElementById('signature-pad');
const ctx = canvas.getContext('2d');
const clearBtn = document.getElementById('clear-btn');

let isDrawing = false;
let paths = [];
let currentPath = [];

function resizeCanvas() {
    const ratio = Math.max(window.devicePixelRatio || 1, 1);
    canvas.width = canvas.offsetWidth * ratio;
    canvas.height = canvas.offsetHeight * ratio;
    ctx.scale(ratio, ratio);

    ctx.strokeStyle = '#000000';
    ctx.lineWidth = 2.5;
    ctx.lineCap = 'round';
    ctx.lineJoin = 'round';

    redrawPaths();
}

window.addEventListener('resize', resizeCanvas);
canvas.addEventListener('mousedown', startDrawing);
canvas.addEventListener('touchstart', startDrawing, { passive: false });

function getMousePos(e) {
    const rect = canvas.getBoundingClientRect();
    let clientX, clientY;

    if (e.type.includes('touch')) {
        clientX = e.touches[0].clientX;
        clientY = e.touches[0].clientY;
    } else {
        clientX = e.clientX;
        clientY = e.clientY;
    }

    const x = Math.max(0, Math.min(clientX - rect.left, rect.width)) / rect.width;
    const y = Math.max(0, Math.min(clientY - rect.top, rect.height)) / rect.height;

    return { x, y };
}

function startDrawing(e) {
    isDrawing = true;
    currentPath = [getMousePos(e)];

    window.addEventListener('mousemove', draw);
    window.addEventListener('mouseup', stopDrawing);
    window.addEventListener('touchmove', draw, { passive: false });
    window.addEventListener('touchend', stopDrawing);
}

function draw(e) {
    if (!isDrawing) return;
    e.preventDefault();

    currentPath.push(getMousePos(e));
    redrawPaths();
}

function stopDrawing() {
    if (!isDrawing) return;
    isDrawing = false;

    if (currentPath.length > 0) {
        paths.push([...currentPath]);
    }

    window.removeEventListener('mousemove', draw);
    window.removeEventListener('mouseup', stopDrawing);
    window.removeEventListener('touchmove', draw);
    window.removeEventListener('touchend', stopDrawing);
}

function redrawPaths() {
    ctx.clearRect(0, 0, canvas.width, canvas.height);
    paths.forEach(drawPath);
    if (isDrawing && currentPath.length > 0) {
        drawPath(currentPath);
    }
}

function drawPath(path) {
    if (path.length === 0) return;
    const w = canvas.offsetWidth;
    const h = canvas.offsetHeight;

    ctx.beginPath();
    ctx.moveTo(path[0].x * w, path[0].y * h);
    for (let i = 1; i < path.length; i++) {
        ctx.lineTo(path[i].x * w, path[i].y * h);
    }
    ctx.stroke();
}

clearBtn.addEventListener('click', () => {
    paths = [];
    currentPath = [];
    ctx.clearRect(0, 0, canvas.width, canvas.height);
});

let waitingPollInterval = null;

function startWaitingPoll(token, signerId) {
    if (waitingPollInterval) clearInterval(waitingPollInterval);

    waitingPollInterval = setInterval(async () => {
        try {
            const res = await apiFetch(`/documents/${token}/status?signer=${signerId}`);
            if (!res.ok) {
                const errorData =
                    await res.json().catch(() => ({}));

                if (
                    errorData.detail === 'document_cancelled' ||
                    errorData.detail === 'document_declined' ||
                    errorData.detail === 'document_expired'
                ) {
                    clearInterval(waitingPollInterval);
                    waitingPollInterval = null;

                    showUnavailableState(
                        errorData.detail
                    );
                }

                return;
            }

            const data = await res.json();
            if (data.all_signed) {
                clearInterval(waitingPollInterval);
                waitingPollInterval = null;

                goToSuccessPage(token, signerId);
            }
        } catch (e) {}
    }, 8000);
}

function renderRecipientFields(fields) {
    const container =
        document.getElementById('custom-recipient-fields');

    if (!container) return;

    container.innerHTML = '';

    fields.forEach(field => {
        const requiredMark =
            field.required ? ' *' : '';

        if (field.field_type === 'checkbox') {

            const wrapper =
                document.createElement('div');

            wrapper.className =
                'md:col-span-2';


            const label =
                document.createElement('label');

            label.className =
                'recipient-checkbox-wrapper flex items-start gap-3 bg-white border border-gray-300 rounded-xl px-4 py-3 cursor-pointer transition';


            const input =
                document.createElement('input');

            input.type = 'checkbox';
            input.id =
                `recipient-field-${field.id}`;

            input.dataset.recipientFieldId =
                field.id;

            input.dataset.fieldType =
                field.field_type;

            input.required =
                !!field.required;

            input.className =
                'mt-0.5 w-4 h-4 rounded border-gray-300 text-black focus:ring-black flex-shrink-0';


            const content =
                document.createElement('div');

            content.className =
                'flex-1 min-w-0';


            const statement =
                document.createElement('span');

            statement.className =
                'block text-sm font-semibold text-gray-700 leading-relaxed';

            statement.textContent =
                field.label;


            if (field.required) {

                const star =
                    document.createElement('span');

                star.className =
                    'text-red-500';

                star.textContent =
                    ' *';

                statement.appendChild(star);
            }

            const error =
                document.createElement('p');

            error.id =
                `recipient-field-error-${field.id}`;

            error.className =
                'hidden text-xs text-red-600 font-semibold mt-2 ml-7';

            error.dataset.i18n = 'checkboxRequired';
            error.textContent = signT('checkboxRequired');

            input.setAttribute(
                'aria-describedby',
                error.id
            );

            input.addEventListener(
                'change',
                () => {

                    if (input.checked) {

                        label.classList.remove(
                            'border-red-500',
                            'ring-2',
                            'ring-red-500'
                        );

                        error.classList.add(
                            'hidden'
                        );

                        input.setAttribute(
                            'aria-invalid',
                            'false'
                        );
                    }
                }
            );


            content.appendChild(
                statement
            );

            label.appendChild(
                input
            );

            label.appendChild(
                content
            );

            wrapper.appendChild(
                label
            );

            wrapper.appendChild(
                error
            );

            container.appendChild(
                wrapper
            );

            return;
        }

        const wrapper = document.createElement('div');

        const label = document.createElement('label');

        label.className =
            'block text-xs font-bold text-gray-700 tracking-wide mb-1';

        label.textContent =
            `${field.label}${requiredMark}`;

        const input = document.createElement('input');

        input.id = `recipient-field-${field.id}`;
        input.dataset.recipientFieldId = field.id;
        input.dataset.fieldType = field.field_type;

        if (field.field_type === 'number') {
            input.type = 'number';
        } else if (field.field_type === 'date') {
            input.type = 'date';
        } else {
            input.type = 'text';
        }

        input.className =
            'w-full px-4 py-3 rounded-xl border border-gray-300 bg-white outline-none focus:ring-2 focus:ring-black transition-all';

        input.addEventListener('input', () => {
            input.classList.remove(
                'border-red-500',
                'ring-2',
                'ring-red-500'
            );
        });

        wrapper.appendChild(label);
        wrapper.appendChild(input);

        container.appendChild(wrapper);
    });
}

function collectRecipientFieldValues() {
    const values = [];
    let valid = true;

    currentRecipientFields.forEach(field => {
        const input = document.getElementById(
            `recipient-field-${field.id}`
        );

        if (!input) {
            if (field.required) valid = false;
            return;
        }

        let value;

        if (field.field_type === 'checkbox') {

            value = input.checked;

            const wrapper =
                input.closest(
                    '.recipient-checkbox-wrapper'
                );

            const error =
                document.getElementById(
                    `recipient-field-error-${field.id}`
                );

            const fieldValid =
                !field.required ||
                value === true;

            if (!fieldValid) {

                valid = false;

                wrapper?.classList.add(
                    'border-red-500',
                    'ring-2',
                    'ring-red-500'
                );

                error?.classList.remove(
                    'hidden'
                );

                input.setAttribute(
                    'aria-invalid',
                    'true'
                );

            } else {

                wrapper?.classList.remove(
                    'border-red-500',
                    'ring-2',
                    'ring-red-500'
                );

                error?.classList.add(
                    'hidden'
                );

                input.setAttribute(
                    'aria-invalid',
                    'false'
                );
            }

        } else {
            value = input.value.trim();

            let fieldValid =
                !field.required || value !== '';

            if (
                field.field_type === 'number' &&
                value !== '' &&
                !Number.isFinite(Number(value))
            ) {
                fieldValid = false;
            }

            if (!fieldValid) {
                valid = false;

                input.classList.add(
                    'border-red-500',
                    'ring-2',
                    'ring-red-500'
                );
            } else {
                input.classList.remove(
                    'border-red-500',
                    'ring-2',
                    'ring-red-500'
                );
            }
        }

        values.push({
            field_id: field.id,
            value
        });
    });

    return {
        valid,
        values
    };
}

const submitBtn = document.getElementById('submit-btn');
const legalCheckbox = document.getElementById('legal-checkbox');
const signatureError = document.getElementById('signature-error');

if (submitBtn) {
    submitBtn.addEventListener('click', async () => {
        const isSignatureEmpty = paths.length === 0 && currentPath.length === 0;
        const isChecked = legalCheckbox.checked;

        const nameInput = document.getElementById('signer-name-input');
        const emailInput = document.getElementById('signer-email-input');

        const nameValue = nameInput.value.trim();
        const emailValue = emailInput.value.trim();
        const emailRegex = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;
        const nonAsciiRegex = /[^\x00-\x7F]/;
        const nameFormatRegex = /^[\p{L}\p{M}\s'-]+$/u;

        const isNameValid = nameValue.length >= 2 && nameFormatRegex.test(nameValue);
        const isEmailValid = emailRegex.test(emailValue) && !nonAsciiRegex.test(emailValue);
        const recipientFieldsResult = collectRecipientFieldValues();

        nameInput.classList.toggle('border-red-500', !isNameValid);
        nameInput.classList.toggle('ring-2', !isNameValid);
        nameInput.classList.toggle('ring-red-500', !isNameValid);

        emailInput.classList.toggle('border-red-500', !isEmailValid);
        emailInput.classList.toggle('ring-2', !isEmailValid);
        emailInput.classList.toggle('ring-red-500', !isEmailValid);

        const detailsValid =isNameValid && isEmailValid && recipientFieldsResult.valid;

        if (isSignatureEmpty || !isChecked || !detailsValid) {
            let errors = [];

            if (!isNameValid) errors.push(signT('invalidFullName'));
            if (!isEmailValid) errors.push(signT('invalidEmail'));
            if (!recipientFieldsResult.valid) errors.push(signT('completeRequiredFields'));
            if (isSignatureEmpty) errors.push(signT('drawSignatureError'));
            if (!isChecked) errors.push(signT('agreeLegalTerms'));

            signatureError.textContent =
                signT('validationPrefix') +
                errors.join(signT('validationSeparator')) +
                signT('validationSuffix');
            signatureError.classList.remove('hidden');

            submitBtn.classList.add('animate-pulse');
            setTimeout(() => submitBtn.classList.remove('animate-pulse'), 500);
            return;
        }

        signatureError.classList.add('hidden');

        const originalBtnText = submitBtn.innerHTML;
        submitBtn.innerHTML = `${signT('signingDocument')} <span class="animate-pulse">⏳</span>`;
        submitBtn.disabled = true;
        submitBtn.classList.add('opacity-80', 'cursor-not-allowed');

        const now = new Date();
        const timeZoneName = Intl.DateTimeFormat().resolvedOptions().timeZone;
        const localeMap = {
            en: 'en-US',
            de: 'de-DE',
            el: 'el-GR',
            fr: 'fr-FR',
            es: 'es-ES',
            it: 'it-IT',
            pt: 'pt-PT',
            nl: 'nl-NL',
            pl: 'pl-PL',
            zh: 'zh-CN',
            ja: 'ja-JP',
            ko: 'ko-KR',
            tr: 'tr-TR',
            id: 'id-ID',
            sv: 'sv-SE',
            da: 'da-DK',
            no: 'nb-NO',
            cs: 'cs-CZ',
            ro: 'ro-RO',
            uk: 'uk-UA'
        };

        const signerLocale = localeMap[window.FastSignI18n?.getLanguage()] || 'en-US';
        const localTimeString = now.toLocaleString(signerLocale, {
            year: 'numeric', month: '2-digit', day: '2-digit',
            hour: '2-digit', minute: '2-digit', second: '2-digit',
            hour12: false
        });
        const clientFormattedTimestamp = `${localTimeString} (${timeZoneName})`;

        const payload = {
            signature_data: paths,
            signer_name: nameValue,
            signer_email: emailValue,
            electronic_signature_consent: isChecked,
            signer_timestamp: clientFormattedTimestamp,
            recipient_field_values: recipientFieldsResult.values
        };

        const urlParams = new URLSearchParams(window.location.search);
        const currentToken = urlParams.get('token');
        const currentSignerId = urlParams.get('signer');

        try {
            let signPath = `/documents/sign/${currentToken}`;
            if (currentSignerId) signPath += `?signer=${currentSignerId}`;

            const response = await apiFetch(signPath, {
                method: 'POST',
                body: payload
            });

            if (response.ok) {
                const result = await response.json();
                const mainContent = document.getElementById('main-signing-content');

                if (result.all_signed === false) {
                    mainContent.innerHTML = `
                        <div class="text-center py-12">
                            <div class="w-20 h-20 bg-blue-100 text-blue-600 rounded-full flex items-center justify-center mx-auto mb-6 shadow-sm">
                                <svg class="w-10 h-10" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="3" d="M5 13l4 4L19 7"></path></svg>
                            </div>
                            <h1 data-i18n="signatureRecorded"
                                class="text-3xl font-extrabold text-black mb-3">
                                ${signT('signatureRecorded')}
                            </h1>

                            <p data-i18n="waitingOtherSigners"
                            class="text-gray-600 max-w-md mx-auto">
                                ${signT('waitingOtherSigners')}
                            </p>
                        </div>
                    `;
                    startWaitingPoll(currentToken, currentSignerId);
                } else {
                    if (
                        currentAgreementPayment &&
                        currentAgreementPayment.status
                            !== 'paid'
                    ) {
                        await startAgreementPayment(
                            currentToken,
                            result.download_url
                        );

                        return;
                    }

                    goToSuccessPage(
                        currentToken,
                        currentSignerId,
                        result.download_url
                    );

                    return;
                }
            } else {
                const errData =
                    await response.json().catch(() => ({}));

                if (
                    errData.detail === 'document_cancelled' ||
                    errData.detail === 'document_declined' ||
                    errData.detail === 'document_expired'
                ) {
                    showUnavailableState(
                        errData.detail
                    );

                    return;
                }

                signatureError.textContent =
                    translateSignValidationResponse(errData);

                signatureError.classList.remove('hidden');

                submitBtn.disabled = false;
                submitBtn.innerHTML = originalBtnText;
                submitBtn.classList.remove(
                    'opacity-80',
                    'cursor-not-allowed'
                );
            }
        } catch (e) {
            console.error(e);
            signatureError.textContent = signT('networkError');
            signatureError.classList.remove('hidden');
            submitBtn.disabled = false;
            submitBtn.innerHTML = originalBtnText;
            submitBtn.classList.remove('opacity-80', 'cursor-not-allowed');
        }
    });
}