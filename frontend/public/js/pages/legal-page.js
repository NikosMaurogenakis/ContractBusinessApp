window.addEventListener(
    'storage',
    function (event) {
        if (
            event.key ===
            'fastsign_logged_in'
        ) {
            location.reload();
        }
    }
);

window.addEventListener(
    'pageshow',
    function (event) {
        const navigation =
            window.performance &&
            window.performance
                .getEntriesByType(
                    'navigation'
                )[0];

        if (
            event.persisted ||
            (
                navigation &&
                navigation.type ===
                    'back_forward'
            )
        ) {
            location.reload();
        }
    }
);

function translateLegalAuthNavigation() {
    if (typeof legalT !== 'function') return;
    const nav =
        document.getElementById(
            'nav-auth-section'
        );

    if (!nav) return;

    const loginLink =
        nav.querySelector(
            'a[href="login.html"]'
        );

    const dashboardLink =
        nav.querySelector(
            'a[href="dashboard.html"]'
        );

    const settingsLink =
        nav.querySelector(
            'a[href="settings.html"]'
        );

    const logoutBtn =
        nav.querySelector(
            '#logout-btn'
        );

    const adminLink =
        nav.querySelector(
            'a[href="admin-unlock.html"], a[href="admin.html"]'
        );

    if (loginLink) {
        loginLink.textContent =
            legalT('login');
    }

    if (dashboardLink) {
        dashboardLink.textContent =
            legalT('dashboard');
    }

    if (settingsLink) {
        settingsLink.textContent =
            legalT('settings');
    }

    if (logoutBtn) {
        logoutBtn.textContent =
            legalT('logout');
    }

    if (adminLink) {
        adminLink.textContent =
            legalT('adminPanel');
    }
}

document.addEventListener(
    'DOMContentLoaded',
    async () => {
        const authPromise = checkAuthOptional();
        document.documentElement.classList.remove('auth-pending');
        await window.FastSignLegalI18n?.ready;
        translateLegalAuthNavigation();

        const urlParams =
            new URLSearchParams(
                window.location.search
            );

        const expiredReason =
            urlParams.get('expired');

        if (expiredReason === 'inactive' || expiredReason === 'max_age') {
            window.history.replaceState({}, document.title, window.location.pathname);

            const maxAge = expiredReason === 'max_age';
            const fallback = maxAge
                ? "For your security, you've been logged out after 60 days. Please log in again."
                : "For your security, you've been logged out due to inactivity. Please log in again.";

            showToast(typeof legalT === 'function'
                ? legalT(maxAge ? 'sessionExpiredMaxAge' : 'sessionExpiredInactive')
                : fallback);
        }

        await authPromise;
        translateLegalAuthNavigation();
    }
);

const legalMenuToggle = document.getElementById('mobile-menu-toggle');
const legalMainNav = document.getElementById('main-nav');
const legalMenuIcon = document.getElementById('mobile-menu-icon');

if (legalMenuToggle && legalMainNav && legalMenuIcon) {
    const setLegalMenu = (open) => {
        legalMainNav.classList.toggle('hidden', !open);
        legalMainNav.classList.toggle('flex', open);
        legalMenuToggle.setAttribute('aria-expanded', String(open));
        legalMenuToggle.setAttribute('aria-label', open ? 'Close menu' : 'Open menu');
        legalMenuIcon.textContent = open ? '×' : '☰';
    };

    legalMenuToggle.addEventListener('click', () => setLegalMenu(legalMenuToggle.getAttribute('aria-expanded') !== 'true'));
    legalMainNav.addEventListener('click', e => { if (e.target.closest('a')) setLegalMenu(false); });
    document.addEventListener('keydown', e => { if (e.key === 'Escape') setLegalMenu(false); });
    document.addEventListener('click', e => {
        if (!legalMainNav.contains(e.target) && !legalMenuToggle.contains(e.target)) setLegalMenu(false);
    });
    window.addEventListener('resize', () => { if (window.innerWidth >= 1024) setLegalMenu(false); });
}