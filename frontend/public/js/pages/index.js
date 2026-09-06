window.addEventListener('storage', function (event) {
    if (event.key === 'fastsign_logged_in') {
        location.reload();
    }
});

const backToTopBtn = document.getElementById('back-to-top');

if (backToTopBtn) {
    window.addEventListener('scroll', () => {
        if (window.scrollY > 300) {
            backToTopBtn.classList.remove('opacity-0', 'pointer-events-none');
            backToTopBtn.classList.add('opacity-100', 'pointer-events-auto');
        } else {
            backToTopBtn.classList.add('opacity-0', 'pointer-events-none');
            backToTopBtn.classList.remove('opacity-100', 'pointer-events-auto');
        }
    });

    backToTopBtn.addEventListener('click', () => {
        window.scrollTo({ top: 0, behavior: 'smooth' });
    });
}

async function updateHomepageForLoggedInUser() {
    const isLoggedIn = localStorage.getItem('fastsign_logged_in');
    if (isLoggedIn !== 'true') return;

    const heroBtn = document.getElementById('hero-cta-button');
    if (heroBtn) {
        heroBtn.textContent = 'Go to Dashboard ➔';
        heroBtn.href = 'dashboard.html';
    }

    const pricingBtn = document.getElementById('pricing-cta-button');
    if (pricingBtn) {
        pricingBtn.textContent = 'Upgrade Now';
        pricingBtn.href = 'dashboard.html';
    }

    const loggedOutTexts = document.getElementById('logged-out-subtexts');
    const loggedInText = document.getElementById('logged-in-subtext');

    if (loggedOutTexts) loggedOutTexts.classList.add('hidden');
    if (loggedInText) loggedInText.classList.remove('hidden');

    const user = await checkAuthOptional();

    if (user && loggedInText) {
        const firstName = user.full_name.split(' ')[0];
        loggedInText.innerHTML = `Welcome back, ${firstName}! Ready to send your next agreement?`;
    }
}

window.addEventListener('pageshow', function (event) {
    if (event.persisted || (window.performance && window.performance.getEntriesByType("navigation")[0].type === "back_forward")) {
        location.reload();
    }
});

document.getElementById('pricing-cta-button').addEventListener('click', async () => {
    const response = await apiFetch('/api/stripe/create-checkout-session', { method: 'POST' });

    if (response.ok) {
        const data = await response.json();
        window.location.href = data.url;
    } else {
        showToast("Something went wrong with the payment.", "error");
    }
});

document.addEventListener('DOMContentLoaded', () => {
    const urlParams = new URLSearchParams(window.location.search);

    const expiredReason = urlParams.get('expired');
    if (expiredReason) {
        window.history.replaceState({}, document.title, window.location.pathname);
        if (expiredReason === 'max_age') {
            showToast("For your security, you've been logged out after 60 days. Please log in again.");
        } else {
            showToast("For your security, you've been logged out due to inactivity. Please log in again.");
        }
    }

    updateHomepageForLoggedInUser();
});

document.addEventListener('DOMContentLoaded', () => {
    const cookieNotice = document.getElementById('cookie-notice');
    const acceptCookiesBtn = document.getElementById('accept-cookies');
    const declineCookiesBtn = document.getElementById('decline-cookies');

    const existingChoice = localStorage.getItem('fastsign_cookies_choice');

    if (!existingChoice && cookieNotice) {
        setTimeout(() => {
            cookieNotice.classList.remove('translate-y-full');
        }, 1000);
    }

    function recordCookieChoice(choice) {
        localStorage.setItem('fastsign_cookies_choice', choice);
        localStorage.setItem('fastsign_cookies_choice_date', new Date().toISOString());
        if (cookieNotice) cookieNotice.classList.add('translate-y-full');
    }

    if (acceptCookiesBtn) {
        acceptCookiesBtn.addEventListener('click', () => recordCookieChoice('accepted'));
    }

    if (declineCookiesBtn) {
        declineCookiesBtn.addEventListener('click', () => recordCookieChoice('declined'));
    }
});