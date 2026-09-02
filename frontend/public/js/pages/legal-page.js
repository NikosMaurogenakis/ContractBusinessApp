window.addEventListener('storage', function (event) {
    if (event.key === 'fastsign_logged_in') {
        location.reload();
    }
});

window.addEventListener('pageshow', function (event) {
    if (event.persisted || (window.performance && window.performance.getEntriesByType("navigation")[0].type === "back_forward")) {
        location.reload();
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

    checkAuthOptional();
});