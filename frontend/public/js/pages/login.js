if (localStorage.getItem('fastsign_logged_in')) {
    window.location.replace('dashboard.html');
}

window.addEventListener('storage', function (event) {
    if (event.key === 'fastsign_logged_in' && event.newValue) {
        window.location.replace('dashboard.html');
    }
});

document.addEventListener('DOMContentLoaded', () => {
    const urlParams = new URLSearchParams(window.location.search);
    const form = document.getElementById('loginForm');

    if (urlParams.get('already_verified') === 'true') {
        window.history.replaceState({}, document.title, window.location.pathname);

        const successBox = document.createElement('div');
        successBox.className = "bg-green-50 border border-green-200 rounded-xl p-3 flex items-start mb-5";
        successBox.innerHTML = `
            <svg class="w-5 h-5 text-green-500 mr-2 flex-shrink-0 mt-0.5" fill="currentColor" viewBox="0 0 20 20">
                <path fill-rule="evenodd" d="M10 18a8 8 0 100-16 8 8 0 000 16zm3.707-9.293a1 1 0 00-1.414-1.414L9 10.586 7.707 9.293a1 1 0 00-1.414 1.414l2 2a1 1 0 001.414 0l4-4z" clip-rule="evenodd"></path>
            </svg>
            <p class="text-sm font-medium text-green-700">Your account is already activated. Please log in.</p>
        `;
        form.parentElement.insertBefore(successBox, form);
    }
    else if (['inactive', 'max_age'].includes(urlParams.get('expired'))) {
        window.history.replaceState({}, document.title, window.location.pathname);

        const expiredReason = urlParams.get('expired');
        const expiredMessage = expiredReason === 'max_age'
            ? "For your security, you've been logged out after 60 days. Please log in again to continue."
            : "For your security, you've been logged out due to inactivity. Please log in again to continue.";

        const expiredBox = document.createElement('div');
        expiredBox.className = "bg-blue-50 border border-blue-200 rounded-xl p-3 flex items-start mb-5";
        expiredBox.innerHTML = `
            <svg class="w-5 h-5 text-blue-500 mr-2 flex-shrink-0 mt-0.5" fill="currentColor" viewBox="0 0 20 20">
                <path fill-rule="evenodd" d="M18 10a8 8 0 11-16 0 8 8 0 0116 0zm-7 4a1 1 0 11-2 0 1 1 0 012 0zm-1-9a1 1 0 00-1 1v4a1 1 0 102 0V6a1 1 0 00-1-1z" clip-rule="evenodd"></path>
            </svg>
            <p class="text-sm font-medium text-blue-700">${expiredMessage}</p>
        `;
        form.parentElement.insertBefore(expiredBox, form);
    }
});

const form = document.getElementById('loginForm');
const errorContainer = document.getElementById('error-container');
const errorText = document.getElementById('error-text');

function showLoginError(message) {
    errorText.textContent = message;
    errorContainer.classList.remove('hidden');
}

form.addEventListener('submit', async (e) => {
    e.preventDefault();

    const email = document.getElementById('email').value.trim();
    const password = document.getElementById('password').value;
    const submitBtn = form.querySelector('button[type="submit"]');

    const originalBtnText = submitBtn.textContent;
    submitBtn.textContent = 'Logging in...';
    submitBtn.disabled = true;
    errorContainer.classList.add('hidden');

    try {
        const response = await apiFetch('/api/auth/login', {
            method: 'POST',
            body: { email, password }
        });

        if (response.ok) {
            const data = await response.json();

            localStorage.setItem('fastsign_logged_in', 'true');
            localStorage.setItem('fastsign_user_name', data.full_name);
            sessionStorage.removeItem('pending_email');

            window.location.href = 'dashboard.html';
        } else {
            if (response.status === 429) {
                const errorData =await response.json().catch(() => ({}));
                showLoginError(errorData.detail || "Too many attempts. Please try again later.");
            } else {
                const errorData = await response.json().catch(() => ({}));
                showLoginError(errorData.detail || "Login failed. Please try again.");
            }

            submitBtn.textContent = originalBtnText;
            submitBtn.disabled = false;
        }
    } catch (error) {
        console.error("Network error:", error);
        showLoginError("Network error. Make sure the backend is running.");

        submitBtn.textContent = originalBtnText;
        submitBtn.disabled = false;
    }
});

window.addEventListener('pageshow', function (event) {
    const submitBtn = document.querySelector('button[type="submit"]');
    if (submitBtn) {
        submitBtn.textContent = 'Log in';
        submitBtn.disabled = false;
        submitBtn.classList.remove("opacity-80", "cursor-not-allowed");
    }
    const passwordInput = document.querySelector('input[type="password"]');
    if (passwordInput) {
        passwordInput.value = '';
    }

    if (event.persisted || (window.performance && window.performance.getEntriesByType("navigation")[0].type === "back_forward")) {
        if (localStorage.getItem('fastsign_logged_in')) {
            window.location.replace('dashboard.html');
        }
    }
});