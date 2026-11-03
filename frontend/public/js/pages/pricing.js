// FastSign public Pricing page. Existing backend endpoint handles the actual Stripe subscription.
window.addEventListener('storage', (event) => {
    if (event.key === 'fastsign_logged_in') window.location.reload();
});
window.addEventListener('pageshow', (event) => {
    if (event.persisted) window.location.reload();
});

const monthlyButton = document.getElementById('billing-monthly');
const annualButton = document.getElementById('billing-annual');
const unlimitedPrice = document.getElementById('unlimited-price');
const billingDescription = document.getElementById('billing-description');
const unlimitedCta = document.getElementById('unlimited-cta');
const checkoutFeedback = document.getElementById('checkout-feedback');
let selectedInterval = 'monthly';
let account = null;

function selectBilling(interval) {
    selectedInterval = interval;
    const annual = interval === 'annual';
    monthlyButton.setAttribute('aria-pressed', String(!annual));
    annualButton.setAttribute('aria-pressed', String(annual));
    monthlyButton.className = `rounded-lg px-5 py-2.5 text-sm font-bold transition ${annual ? 'text-[#5C5952] hover:text-black' : 'bg-[#1A1A1A] text-white'}`;
    annualButton.className = `rounded-lg px-5 py-2.5 text-sm font-bold transition ${annual ? 'bg-[#1A1A1A] text-white' : 'text-[#5C5952] hover:text-black'}`;
    unlimitedPrice.textContent = annual ? '€7.90' : '€9.90';
    billingDescription.textContent = annual ? 'Billed €94.80 once every year (save 20%).' : 'Billed €9.90 every month.';
    checkoutFeedback.textContent = '';
}
monthlyButton.addEventListener('click', () => selectBilling('monthly'));
annualButton.addEventListener('click', () => selectBilling('annual'));

function updateCallsToAction() {
    if (!account) return;
    const freeButton = document.getElementById('free-plan-btn');
    const bottomButton = document.getElementById('bottom-cta');
    freeButton.href = 'dashboard.html';
    freeButton.textContent = 'Go to Dashboard';
    bottomButton.href = 'dashboard.html';
    bottomButton.textContent = 'Go to Dashboard ↗';
    unlimitedCta.textContent = account.subscription_plan === 'pro' ? 'Manage your subscription' : 'Get FastSign Unlimited';
}

unlimitedCta.addEventListener('click', async () => {
    if (!account) {
        window.location.href = 'register.html';
        return;
    }
    if (account.subscription_plan === 'pro') {
        window.location.href = 'settings.html';
        return;
    }
    unlimitedCta.disabled = true;
    unlimitedCta.textContent = 'Redirecting to Stripe…';
    checkoutFeedback.textContent = '';
    try {
        const response = await apiFetch('/api/stripe/create-checkout-session', {
            method: 'POST',
            body: { interval: selectedInterval }
        });
        if (!response.ok) throw new Error('Checkout could not be started.');
        const data = await response.json();
        if (!data.url) throw new Error('Checkout link is missing.');
        window.location.href = data.url;
    } catch (error) {
        checkoutFeedback.textContent = 'Could not start checkout. Please try again.';
        if (typeof showToast === 'function') showToast('Could not start checkout. Please try again.', 'error');
        unlimitedCta.disabled = false;
        unlimitedCta.textContent = 'Get FastSign Unlimited';
    }
});

const topButton = document.getElementById('back-to-top');
if (topButton) {
    const updateTopButton = () => {
        const visible = window.scrollY > 400;
        topButton.classList.toggle('opacity-0', !visible);
        topButton.classList.toggle('pointer-events-none', !visible);
        topButton.classList.toggle('opacity-100', visible);
    };
    window.addEventListener('scroll', updateTopButton, { passive: true });
    updateTopButton();
    topButton.addEventListener('click', () => window.scrollTo({ top: 0, behavior: 'smooth' }));
}

document.addEventListener('DOMContentLoaded', async () => {
    try {
        if (typeof checkAuthOptional === 'function') account = await checkAuthOptional();
        updateCallsToAction();
    } finally {
        document.documentElement.classList.remove('auth-pending');
    }
    const notice = document.getElementById('cookie-notice');
    if (!localStorage.getItem('fastsign_cookies_choice') && notice) {
        window.setTimeout(() => notice.classList.remove('translate-y-full'), 900);
    }
    const choose = (choice) => {
        localStorage.setItem('fastsign_cookies_choice', choice);
        localStorage.setItem('fastsign_cookies_choice_date', new Date().toISOString());
        notice?.classList.add('translate-y-full');
    };
    document.getElementById('accept-cookies')?.addEventListener('click', () => choose('acknowledged'));
    document.getElementById('decline-cookies')?.addEventListener('click', () => choose('declined'));
});

document.querySelector('nav[aria-label="Main navigation"] a[aria-current="page"]')?.addEventListener('click', (e) => {
    e.preventDefault();
    window.scrollTo({ top: 0, behavior: 'smooth' });
});

const menuToggle = document.getElementById('mobile-menu-toggle');
const mainNav = document.getElementById('main-nav');
const menuIcon = document.getElementById('mobile-menu-icon');

if (menuToggle && mainNav && menuIcon) {
    const setMenu = (open) => {
        mainNav.classList.toggle('hidden', !open);
        mainNav.classList.toggle('flex', open);
        menuToggle.setAttribute('aria-expanded', String(open));
        menuToggle.setAttribute('aria-label', open ? 'Close menu' : 'Open menu');
        menuIcon.textContent = open ? '×' : '☰';
    };

    menuToggle.addEventListener('click', () => setMenu(menuToggle.getAttribute('aria-expanded') !== 'true'));
    mainNav.addEventListener('click', (e) => { if (e.target.closest('a')) setMenu(false); });
    document.addEventListener('keydown', (e) => { if (e.key === 'Escape') setMenu(false); });
    document.addEventListener('click', (e) => {
        if (!mainNav.contains(e.target) && !menuToggle.contains(e.target)) setMenu(false);
    });
    window.addEventListener('resize', () => { if (window.innerWidth >= 768) setMenu(false); });
}