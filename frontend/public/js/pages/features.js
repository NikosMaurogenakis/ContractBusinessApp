// Public features page interactions. Uses the existing auth.js and cookie keys.
window.addEventListener('storage', (event) => {
    if (event.key === 'fastsign_logged_in') window.location.reload();
});

window.addEventListener('pageshow', (event) => {
    if (event.persisted) window.location.reload();
});

const topButton = document.getElementById('back-to-top');
if (topButton) {
    const updateTopButton = () => {
        const visible = window.scrollY > 300;
        topButton.classList.toggle('opacity-0', !visible);
        topButton.classList.toggle('pointer-events-none', !visible);
        topButton.classList.toggle('opacity-100', visible);
        topButton.classList.toggle('pointer-events-auto', visible);
    };
    window.addEventListener('scroll', updateTopButton, { passive: true });
    updateTopButton();
    topButton.addEventListener('click', () => window.scrollTo({ top: 0, behavior: 'smooth' }));
}

document.addEventListener('DOMContentLoaded', async () => {
    const loggedIn = localStorage.getItem('fastsign_logged_in') === 'true';
    const ctaLinks = document.querySelectorAll('[data-auth-cta]');
    if (loggedIn) {
        ctaLinks.forEach((link) => {
            link.href = 'dashboard.html';
            link.innerHTML = 'Go to Dashboard <span aria-hidden="true">↗</span>';
        });
    }

    try {
        if (typeof checkAuthOptional === 'function') await checkAuthOptional();
    } finally {
        document.documentElement.classList.remove('auth-pending');
    }

    const cookieNotice = document.getElementById('cookie-notice');
    const acceptButton = document.getElementById('accept-cookies');
    const declineButton = document.getElementById('decline-cookies');
    const choice = localStorage.getItem('fastsign_cookies_choice');

    if (!choice && cookieNotice) {
        // Match the index page and avoid opening the banner on every navigation.
        window.setTimeout(() => cookieNotice.classList.remove('translate-y-full'), 900);
    }
    const saveChoice = (value) => {
        localStorage.setItem('fastsign_cookies_choice', value);
        localStorage.setItem('fastsign_cookies_choice_date', new Date().toISOString());
        cookieNotice?.classList.add('translate-y-full');
    };
    acceptButton?.addEventListener('click', () => saveChoice('acknowledged'));
    declineButton?.addEventListener('click', () => saveChoice('declined'));
});


// Lightweight, accessible walkthroughs on the public Features page.
// All visual examples are static illustrations; these buttons never change account data.
document.addEventListener('DOMContentLoaded', () => {
    document.querySelectorAll('[data-walkthrough]').forEach((chapter) => {
        const steps = [...chapter.querySelectorAll('.fs-step')];
        const scenes = [...chapter.querySelectorAll('[data-scene]')];
        const description = chapter.querySelector('[data-step-detail]');
        steps.forEach((button, index) => button.addEventListener('click', () => {
            steps.forEach((step, i) => step.setAttribute('aria-pressed', String(i === index)));
            scenes.forEach((scene, i) => { scene.hidden = i !== index; });
            if (description) description.textContent = button.dataset.detail || '';
        }));
    });
});
