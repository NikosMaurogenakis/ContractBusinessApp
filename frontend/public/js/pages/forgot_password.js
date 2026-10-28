if (localStorage.getItem('fastsign_logged_in') === 'true') {
    window.location.replace('dashboard.html');
    throw new Error("Auth Guard: User already logged in. Stopping execution.");
}

window.addEventListener('storage', function (event) {
    if (event.key === 'fastsign_logged_in' && event.newValue === 'true') {
        window.location.replace('dashboard.html');
    }
});

window.addEventListener('pageshow', function (event) {
    if (event.persisted || (window.performance && window.performance.getEntriesByType("navigation")[0].type === "back_forward")) {
        if (localStorage.getItem('fastsign_logged_in') === 'true') {
            window.location.replace('dashboard.html');
        }
    }
});

const urlParams = new URLSearchParams(window.location.search);
if (urlParams.get('expired') === 'true') {
    const headerTitle = document.querySelector('h1');
    if (headerTitle) {
        headerTitle.textContent = 'Link Expired. Try again.';
        headerTitle.classList.add('text-red-600');
    }
}

const form = document.getElementById('forgotPasswordForm');
const formState = document.getElementById('requestFormState');
const successState = document.getElementById('successState');

const emailInputEl = document.getElementById('email');
const emailError = document.getElementById('email-error');
const emailErrorText = document.getElementById('email-error-text');

function showError(msg) {
    emailErrorText.textContent = msg;
    emailError.classList.remove('hidden');
    emailInputEl.classList.remove('border-gray-300', 'focus:ring-black');
    emailInputEl.classList.add('border-red-500', 'ring-2', 'ring-red-500', 'bg-red-50');
}

emailInputEl.addEventListener('input', () => {
    emailError.classList.add('hidden');
    emailInputEl.classList.remove('border-red-500', 'ring-2', 'ring-red-500', 'bg-red-50');
    emailInputEl.classList.add('border-gray-300', 'focus:ring-black');
});

form.addEventListener('submit', async (e) => {
    e.preventDefault();

    const emailInput = emailInputEl.value;
    const submitBtn = form.querySelector('button[type="submit"]');

    const originalText = submitBtn.textContent;
    submitBtn.textContent = 'Sending...';
    submitBtn.disabled = true;

    try {
        const response = await apiFetch('/api/auth/forgot-password',
            {
                method: 'POST',
                body: {
                    email: emailInput
                }
            }
        );

        if (response.ok) {
            document.getElementById('displaySentEmail').textContent = emailInput;
            formState.classList.add('hidden');
            successState.classList.remove('hidden');
        } else if (response.status === 429) {
            const data = await response.json().catch(() => ({}));
            showError(data.detail || "Too many requests. Please try again later.");
            submitBtn.textContent = originalText;
            submitBtn.disabled = false;
        } else {
            showError("Something went wrong. Please try again.");
            submitBtn.textContent = originalText;
            submitBtn.disabled = false;
        }

    } catch (error) {
        console.error("Error:", error);
        showError("A network error occurred. Please try again later.");
        submitBtn.textContent = originalText;
        submitBtn.disabled = false;
    }
});
document.getElementById('forgot-try-again')?.addEventListener('click', event => {
    event.preventDefault();
    window.location.reload();
});
