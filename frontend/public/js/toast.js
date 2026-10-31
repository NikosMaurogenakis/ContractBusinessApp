function getApiErrorMessage(detail, fallback = 'Something went wrong.') {
    const value = detail && typeof detail === 'object' && !Array.isArray(detail) ? detail.detail : detail;
    if (typeof value !== 'string' || !value.trim()) return fallback;
    const messages = {
        document_expired: 'Document expired.',
        document_cancelled: 'Document cancelled.',
        document_declined: 'Document declined.'
    };
    return messages[value.trim()] || value.trim();
}

function showToast(message, type = "info") {
    const existingToast = document.getElementById('global-toast');
    if (existingToast) {
        existingToast.remove();
    }

    const toast = document.createElement("div");
    toast.id = 'global-toast';

    const styles = {
        error: "bg-red-500",
        success: "bg-green-600",
        info: "bg-blue-500"
    };
    const bgColor = styles[type] || styles.info;

    const icons = {
        error: `<svg class="w-5 h-5 flex-shrink-0" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M12 8v4m0 4h.01M21 12a9 9 0 11-18 0 9 9 0 0118 0z"></path></svg>`,
        success: `<svg class="w-5 h-5 flex-shrink-0" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M5 13l4 4L19 7"></path></svg>`,
        info: `<svg class="w-5 h-5 flex-shrink-0" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M13 16h-1v-4h-1m1-4h.01M21 12a9 9 0 11-18 0 9 9 0 0118 0z"></path></svg>`
    };
    const icon = icons[type] || icons.info;

    toast.className = `fixed bottom-5 left-1/2 transform -translate-x-1/2 ${bgColor} text-white px-6 py-3.5 rounded-xl shadow-2xl transition-all duration-300 translate-y-[200%] opacity-0 z-50 flex items-center gap-3`;
    // SVG artwork is a local constant. Messages may originate in API errors:
    // never interpret them as HTML.
    toast.innerHTML = icon;
    const messageElement = document.createElement('span');
    messageElement.className = 'font-bold text-sm tracking-wide';
    messageElement.textContent = getApiErrorMessage(message, String(message ?? ''));
    toast.appendChild(messageElement);

    document.body.appendChild(toast);

    setTimeout(() => toast.classList.remove("translate-y-[200%]", "opacity-0"), 10);

    setTimeout(() => {
        toast.classList.add("translate-y-[200%]", "opacity-0");
        setTimeout(() => toast.remove(), 300);
    }, 4000);
}