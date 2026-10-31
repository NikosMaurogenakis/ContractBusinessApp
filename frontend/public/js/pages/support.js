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

const supportForm = document.getElementById('support-form');
const submitBtn = document.getElementById('submit-support-btn');
const responseMsg = document.getElementById('support-response-msg');

if (supportForm) {
    supportForm.addEventListener('submit', async (e) => {
        e.preventDefault();

        const email = document.getElementById('email').value.trim();
        const privacy_request_type = document.getElementById('privacy-request-type')?.value || null;
        const doc_link = null;
        const message = document.getElementById('message').value.trim();

        const originalText = submitBtn.textContent;
        submitBtn.textContent = 'Sending...';
        submitBtn.disabled = true;
        submitBtn.classList.add('opacity-80', 'cursor-not-allowed');
        responseMsg.classList.add('hidden');

        try {
            const response = await apiFetch('/api/support', {
                method: 'POST',
                body: { email, doc_link, message, privacy_request_type }
            });

            if (response.ok) {
                const data = await response.json();
                responseMsg.textContent = privacy_request_type
                    ? `Privacy request recorded (reference: ${data.reference}). Identity verification may be required.`
                    : `Support ticket recorded (reference: ${data.reference}). We will get back to you soon.`;
                responseMsg.className = "text-center text-sm font-semibold mt-4 text-green-600";
                responseMsg.classList.remove('hidden');
            } else {
                responseMsg.textContent = response.status === 429
                    ? "You've reached the limit of 3 support requests per hour. Please try again later."
                    : "Failed to send message. Please try again.";
                responseMsg.className = "text-center text-sm font-semibold mt-4 text-red-500";
                responseMsg.classList.remove('hidden');
            }
        } catch (error) {
            responseMsg.textContent = "Network error. Please try again later.";
            responseMsg.className = "text-center text-sm font-semibold mt-4 text-red-500";
            responseMsg.classList.remove('hidden');
        } finally {
            submitBtn.textContent = originalText;
            submitBtn.disabled = false;
            submitBtn.classList.remove('opacity-80', 'cursor-not-allowed');
        }
    });
}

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