if (localStorage.getItem('fastsign_logged_in')) {
    window.location.replace('dashboard.html');
    throw new Error("Auth Guard: User already logged in. Stopping execution.");
}

window.addEventListener('storage', function (event) {
    if (event.key === 'fastsign_logged_in' && event.newValue) {
        window.location.replace('dashboard.html');
    }
});

window.addEventListener('pageshow', function (event) {
    if (event.persisted || (window.performance && window.performance.getEntriesByType("navigation")[0].type === "back_forward")) {
        if (localStorage.getItem('fastsign_logged_in')) {
            window.location.replace('dashboard.html');
        }
    }
});

const resendForm = document.getElementById('resendForm');
const resendEmail = document.getElementById('resendEmail');
const resendFormState = document.getElementById('resendFormState');
const resendSuccessState = document.getElementById('resendSuccessState');

const emailError = document.getElementById('email-error');
const emailErrorText = document.getElementById('email-error-text');

const pendingEmail = sessionStorage.getItem('pending_email');
if (pendingEmail) {
    resendEmail.value = pendingEmail;
}

function showError(msg) {
    emailErrorText.textContent = msg;
    emailError.classList.remove('hidden');
    resendEmail.classList.remove('border-gray-300', 'focus:ring-black');
    resendEmail.classList.add('border-red-500', 'ring-2', 'ring-red-500', 'bg-red-50');
}

resendEmail.addEventListener('input', () => {
    emailError.classList.add('hidden');
    resendEmail.classList.remove('border-red-500', 'ring-2', 'ring-red-500', 'bg-red-50');
    resendEmail.classList.add('border-gray-300', 'focus:ring-black');
});

resendForm.addEventListener('submit', async (e) => {
    e.preventDefault();

    const typedEmail = resendEmail.value;
    const submitBtn = resendForm.querySelector('button[type="submit"]');

    submitBtn.textContent = 'Sending...';
    submitBtn.disabled = true;

    try {
        const response = await apiFetch('/api/auth/resend-verification',
            {
                method: 'POST',
                body: {
                    email: typedEmail
                }
            }
        );

        if (response.ok) {
            document.getElementById('sentEmailDisplay').textContent = typedEmail;
            resendFormState.classList.add('hidden');
            resendSuccessState.classList.remove('hidden');

            submitBtn.textContent = 'Resend Verification Link';
            submitBtn.disabled = false;
        } else if (response.status === 429) {
            const data = await response.json().catch(() => ({}));
            showError(data.detail || "Too many requests. Please try again later.");
            submitBtn.textContent = 'Resend Verification Link';
            submitBtn.disabled = false;
        } else {
            showError("Failed to send link. Please try again.");
            submitBtn.textContent = 'Resend Verification Link';
            submitBtn.disabled = false;
        }
    } catch (error) {
        console.error("Error:", error);
        showError("Network error. Please try again later.");
        submitBtn.textContent = 'Resend Verification Link';
        submitBtn.disabled = false;
    }
});

function resetResendForm() {
    resendSuccessState.classList.add('hidden');
    resendFormState.classList.remove('hidden');
    resendEmail.value = '';
    resendEmail.focus();
}
document.getElementById('reset-resend-form-btn')?.addEventListener('click', resetResendForm);
