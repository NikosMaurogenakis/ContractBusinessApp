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