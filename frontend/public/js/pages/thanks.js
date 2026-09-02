const urlParams = new URLSearchParams(window.location.search);
const sessionId = urlParams.get('session_id');

if (!sessionId || sessionStorage.getItem('success_page_shown')) {
    window.location.replace('dashboard.html');
} else {
    sessionStorage.setItem('success_page_shown', 'true');
    window.history.replaceState({}, document.title, window.location.pathname);
}

window.addEventListener('popstate', function () {
    window.location.replace('dashboard.html');
});