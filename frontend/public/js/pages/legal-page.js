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
        await window.FastSignLegalI18n
            ?.ready;

        const urlParams =
            new URLSearchParams(
                window.location.search
            );

        const expiredReason =
            urlParams.get('expired');

        if (expiredReason) {
            window.history.replaceState(
                {},
                document.title,
                window.location.pathname
            );

            if (
                expiredReason ===
                'max_age'
            ) {
                showToast(
                    legalT(
                        'sessionExpiredMaxAge'
                    )
                );
            } else {
                showToast(
                    legalT(
                        'sessionExpiredInactive'
                    )
                );
            }
        }

        await checkAuthOptional();

        translateLegalAuthNavigation();
    }
);