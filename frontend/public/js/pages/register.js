if (localStorage.getItem('fastsign_logged_in') === 'true') {
    window.location.replace('dashboard.html');
}

window.addEventListener('storage', function (event) {
    if (event.key === 'fastsign_logged_in' && event.newValue === 'true') {
        window.location.replace('dashboard.html');
    }
});

window.addEventListener('pageshow', function (event) {
    const submitBtn = document.querySelector('button[type="submit"]');
    if (submitBtn) {
        submitBtn.textContent = 'Create Account';
        submitBtn.disabled = false;
    }
    const passwordInput = document.getElementById('password');
    if (passwordInput) {
        passwordInput.value = '';
    }

    if (event.persisted || (window.performance && window.performance.getEntriesByType("navigation")[0].type === "back_forward")) {
        if (localStorage.getItem('fastsign_logged_in') === 'true') {
            window.location.replace('dashboard.html');
        }
    }
});

const passwordInput = document.getElementById('password');
const togglePasswordBtn = document.getElementById('togglePassword');
const eyeIcon = document.getElementById('eyeIcon');
const form = document.getElementById('registerForm');

const formContainer = form.parentElement;
const successState = document.getElementById('successState');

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

const emailInput = document.getElementById('email');
const emailError = document.getElementById('email-error');
const emailErrorText = document.getElementById('email-error-text');

function showEmailError(message) {
    emailErrorText.textContent = message;
    emailError.classList.remove('hidden');

    emailInput.classList.remove('border-gray-300', 'focus:ring-black');
    emailInput.classList.add('border-red-500', 'ring-2', 'ring-red-500', 'bg-red-50');
}

emailInput.addEventListener('input', () => {
    emailError.classList.add('hidden');
    emailInput.classList.remove('border-red-500', 'ring-2', 'ring-red-500', 'bg-red-50');
    emailInput.classList.add('border-gray-300', 'focus:ring-black');
});

form.addEventListener('submit', async (e) => {
    e.preventDefault();

    const nameVal = document.getElementById('name').value;
    const emailVal = document.getElementById('email').value.trim();
    const passwordVal = passwordInput.value;

    const nonAsciiRegex = /[^\x00-\x7F]/;
    if (nonAsciiRegex.test(emailVal)) {
        showEmailError("The email address must contain only standard English characters.");
        return;
    }

    const allValid = Object.values(rules).every(rule => rule.regex.test(passwordVal));

    if (!allValid) {
        passwordInput.classList.remove('focus:ring-black', 'border-gray-300');
        passwordInput.classList.add('ring-2', 'ring-red-500', 'border-red-500');
        setTimeout(() => {
            passwordInput.classList.add('focus:ring-black', 'border-gray-300');
            passwordInput.classList.remove('ring-2', 'ring-red-500', 'border-red-500');
        }, 1000);
        return;
    }

    const submitBtn = form.querySelector('button[type="submit"]');
    const originalText = submitBtn.textContent;
    submitBtn.textContent = 'Creating account...';
    submitBtn.disabled = true;

    grecaptcha.ready(function () {
        grecaptcha.execute('6Lf7Qo4tAAAAAHbiLHk38Ud2eahPvobeFHjEmq5d', { action: 'register' }).then(async function (token) {

            submitBtn.textContent = 'Creating account...';

            try {
                const response = await apiFetch('/api/auth/register', {
                    method: 'POST',
                    body: {
                        full_name: nameVal,
                        email: emailVal,
                        password: passwordVal,
                        recaptcha_token: token
                    }
                });

                if (response.ok) {
                    const data = await response.json();
                    sessionStorage.setItem('pending_email', data.pending_email);

                    document.getElementById('displaySentEmail').textContent = emailVal;
                    form.parentElement.classList.add('hidden');
                    document.getElementById('successState').classList.remove('hidden');

                } else {
                    const errorData = await response.json();
                    showEmailError(errorData.detail || "Registration failed. Please try again.");

                    submitBtn.textContent = originalText;
                    submitBtn.disabled = false;
                }
            } catch (error) {
                console.error("Error during registration:", error);
                alert("Network error. Please make sure the backend is running.");

                submitBtn.textContent = originalText;
                submitBtn.disabled = false;
            }
        });
    });
});