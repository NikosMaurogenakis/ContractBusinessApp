const API_URL = "http://localhost:8000";

async function apiFetch(path, options = {}) {
    const opts = {
        credentials: "include",
        ...options,
        headers: { ...(options.headers || {}) }
    };

    const isFormData = opts.body instanceof FormData;
    if (opts.body && typeof opts.body !== "string" && !isFormData) {
        opts.headers["Content-Type"] = "application/json";
        opts.body = JSON.stringify(opts.body);
    }

    return fetch(`${API_URL}${path}`, opts);
}

function extractFieldErrors(errData) {
    const fieldErrors = {};
    let generalMessage = null;

    if (typeof errData?.detail === 'string') {
        generalMessage = errData.detail;
    } else if (Array.isArray(errData?.detail)) {
        errData.detail.forEach(e => {
            const field = Array.isArray(e.loc) ? e.loc[e.loc.length - 1] : null;
            const msg = (e.msg || '').replace(/^Value error,\s*/, '') || 'Invalid value.';
            if (field) {
                fieldErrors[field] = msg;
            } else {
                generalMessage = msg;
            }
        });
    }

    return { fieldErrors, generalMessage };
}