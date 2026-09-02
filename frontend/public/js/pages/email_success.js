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

let seconds = 4;
const countdownEl = document.getElementById('countdown');

const interval = setInterval(() => {
    seconds--;
    countdownEl.textContent = seconds;

    if (seconds <= 0) {
        clearInterval(interval);
        window.location.href = 'login.html';
    }
}, 1000);