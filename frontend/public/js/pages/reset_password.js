const urlParams = new URLSearchParams(window.location.search);
const token = urlParams.get('token');

if (token) {
    window.history.replaceState(
        {},
        document.title,
        window.location.pathname
    );
}

const invalidTokenState = document.getElementById('invalidTokenState');
const resetFormState = document.getElementById('resetFormState');
const successState = document.getElementById('successState');

if (!token) {
    resetFormState.classList.add('hidden');
    invalidTokenState.classList.remove('hidden');
}

const passwordInput = document.getElementById('password');
const togglePasswordBtn = document.getElementById('togglePassword');
const eyeIcon = document.getElementById('eyeIcon');

togglePasswordBtn.addEventListener('click', () => {
    if (passwordInput.type === 'password') {
        passwordInput.type = 'text';
        eyeIcon.innerHTML = `<path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M13.875 18.825A10.05 10.05 0 0112 19c-4.478 0-8.268-2.943-9.543-7a9.97 9.97 0 011.563-3.029m5.858.908a3 3 0 114.243 4.243M9.878 9.878l4.242 4.242M9.88 9.88l-3.29-3.29m7.532 7.532l3.29 3.29M3 3l3.59 3.59m0 0A9.953 9.953 0 0112 5c4.478 0 8.268 2.943 9.543 7a10.025 10.025 0 01-4.132 5.411m0 0L21 21"></path>`;
    } else {
        passwordInput.type = 'password';
        eyeIcon.innerHTML = `<path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M15 12a3 3 0 11-6 0 3 3 0 016 0z"></path><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M2.458 12C3.732 7.943 7.523 5 12 5c4.478 0 8.268 2.943 9.542 7-1.274 4.057-5.064 7-9.542 7-4.477 0-8.268-2.943-9.542-7z"></path>`;
    }
});

const rules = {
    length: { regex: /.{8,}/, element: document.getElementById('rule-length') },
    upper: { regex: /[A-ZΆΈΉΊΌΎΏΑ-Ω]/, element: document.getElementById('rule-upper') },
    number: { regex: /[0-9]/, element: document.getElementById('rule-number') },
    special: { regex: /[\p{P}\p{S}]/u, element: document.getElementById('rule-special') }
};

function updateRuleUI(element, isValid) {
    const svg = element.querySelector('svg');
    if (isValid) {
        element.classList.remove('text-gray-400');
        element.classList.add('text-green-600');
        svg.innerHTML = `<path stroke-linecap="round" stroke-linejoin="round" stroke-width="2.5" d="M5 13l4 4L19 7"></path>`;
        svg.setAttribute('fill', 'none');
        svg.setAttribute('stroke', 'currentColor');
    } else {
        element.classList.remove('text-green-600');
        element.classList.add('text-gray-400');
        svg.innerHTML = `<circle cx="12" cy="12" r="4"></circle>`;
        svg.setAttribute('fill', 'currentColor');
        svg.removeAttribute('stroke');
    }
}

passwordInput.addEventListener('input', (e) => {
    const val = e.target.value;
    Object.keys(rules).forEach(key => {
        const isValid = rules[key].regex.test(val);
        updateRuleUI(rules[key].element, isValid);
    });
});

const form = document.getElementById('resetPasswordForm');
const errorContainer = document.getElementById('error-container');
const errorText = document.getElementById('error-text');

form.addEventListener('submit', async (e) => {
    e.preventDefault();

    const passwordVal = passwordInput.value;
    const allValid = Object.values(rules).every(rule => rule.regex.test(passwordVal));

    if (!allValid) {
        passwordInput.classList.add('ring-2', 'ring-red-500', 'border-red-500');
        setTimeout(() => passwordInput.classList.remove('ring-2', 'ring-red-500', 'border-red-500'), 1000);
        return;
    }

    const submitBtn = form.querySelector('button[type="submit"]');
    const originalText = submitBtn.textContent;
    submitBtn.textContent = 'Updating...';
    submitBtn.disabled = true;
    errorContainer.classList.add('hidden');

    try {
        const response = await apiFetch('/api/auth/reset-password',
            {
                method: 'POST',
                body: {
                    token,
                    new_password:
                        passwordVal
                }
            }
        );

        if (response.ok) {
            resetFormState.classList.add('hidden');
            successState.classList.remove('hidden');
        } else {
            const errorData = await response.json();
            errorText.textContent = errorData.detail || "Link expired or invalid.";
            errorContainer.classList.remove('hidden');
            submitBtn.textContent = originalText;
            submitBtn.disabled = false;
        }
    } catch (error) {
        errorText.textContent = "Network error. Please try again.";
        errorContainer.classList.remove('hidden');
        submitBtn.textContent = originalText;
        submitBtn.disabled = false;
    }
});