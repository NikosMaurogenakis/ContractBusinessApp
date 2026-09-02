document.addEventListener('DOMContentLoaded', async () => {
    const urlParams = new URLSearchParams(window.location.search);
    const token = urlParams.get('token');
    let magicToken = urlParams.get('magic');

    const gate = document.getElementById('security-gate');
    const unavailableScreen = document.getElementById('unavailable-screen');
    const mainContent = document.getElementById('main-signing-content');
    const detailsContainer = document.getElementById('signer-details-container');
    const gateError = document.getElementById('gate-error');

    if (!token) {
        unavailableScreen.classList.remove('hidden');
        return;
    }

    window.checkAccess = async function (emailToVerify) {
        try {
            let fetchPath = `/documents/${token}/status`;

            if (magicToken && !emailToVerify) {
                fetchPath += `?magic=${magicToken}`;
            } else if (emailToVerify) {
                fetchPath += `?email=${encodeURIComponent(emailToVerify)}`;
            }

            const response = await apiFetch(fetchPath);

            if (!response.ok) {
                unavailableScreen.classList.remove('hidden');
                gate.classList.add('hidden');
                return false;
            }

            const data = await response.json();

            if (data.status === 'signed') {
                unavailableScreen.classList.remove('hidden');
                gate.classList.add('hidden');
                return false;
            }

            document.getElementById('document-title').textContent = data.title || "Secure Document";
            document.getElementById('sender-name').textContent = data.sender_name || "Secure Sender";
            document.getElementById('sender-email').textContent = data.sender_email ? `<${data.sender_email}>` : "";

            if (data.requires_verification) {
                gate.classList.remove('hidden');
                mainContent.classList.add('hidden');
                return false;
            } else {
                gate.classList.add('hidden');
                mainContent.classList.remove('hidden');
                detailsContainer.classList.remove('hidden');

                if (data.signer_email) {
                    const emailInput = document.getElementById('signer-email-input');
                    emailInput.value = data.signer_email;
                    emailInput.readOnly = true;
                    emailInput.classList.add('bg-gray-100', 'cursor-not-allowed', 'text-gray-500');
                }

                loadPdfIntoIframe(token, magicToken);
                setTimeout(resizeCanvas, 300);
                return true;
            }

        } catch (error) {
            console.error("Σφάλμα σύνδεσης:", error);
            unavailableScreen.classList.remove('hidden');
            return false;
        }
    };

    await checkAccess();

    const verifyBtn = document.getElementById('verify-email-btn');
    const verifyInput = document.getElementById('verify-email-input');

    verifyBtn.addEventListener('click', async () => {
        const emailInput = document.getElementById('verify-email-input');
        const email = emailInput.value.trim();
        const gateError = document.getElementById('gate-error');

        const nonAsciiRegex = /[^\x00-\x7F]/;
        if (nonAsciiRegex.test(email)) {
            gateError.textContent = "The email address must contain only standard English characters.";
            gateError.classList.remove('hidden');
            return;
        }

        if (!email) {
            gateError.textContent = "Please enter your email.";
            gateError.classList.remove('hidden');
            return;
        }

        const originalText = verifyBtn.textContent;
        verifyBtn.textContent = "Verifying...";
        verifyBtn.disabled = true;

        try {
            const vRes = await apiFetch(`/documents/verify-access/${token}`, {
                method: 'POST',
                body: { email: email }
            });

            if (vRes.ok) {
                const vData = await vRes.json();
                if (vData.magic_token) {
                    magicToken = vData.magic_token;
                }
                await checkAccess(email);

            } else if (vRes.status === 429) {
                gateError.textContent = "Too many attempts. Please wait 1 minute and try again.";
                gateError.classList.remove('hidden');
                verifyBtn.textContent = originalText;
                verifyBtn.disabled = false;
            } else {
                gateError.textContent = "Access Denied: This email is not authorized to sign this document.";
                gateError.classList.remove('hidden');
                verifyBtn.textContent = originalText;
                verifyBtn.disabled = false;
            }
        } catch (err) {
            gateError.textContent = "Network error. Please try again.";
            gateError.classList.remove('hidden');
            verifyBtn.textContent = originalText;
            verifyBtn.disabled = false;
        }
    });
});

function loadPdfIntoIframe(token, currentMagicToken) {
    let pdfUrl = `${API_URL}/documents/view/${token}`;

    if (currentMagicToken) {
        pdfUrl += `?magic=${currentMagicToken}#navpanes=0&toolbar=0&view=FitH`;
    } else {
        pdfUrl += `#navpanes=0&toolbar=0&view=FitH`;
    }

    const iframe = document.getElementById('pdf-iframe');
    if (iframe) iframe.src = pdfUrl;
}

const canvas = document.getElementById('signature-pad');
const ctx = canvas.getContext('2d');
const clearBtn = document.getElementById('clear-btn');

let isDrawing = false;
let paths = [];
let currentPath = [];

function resizeCanvas() {
    const ratio = Math.max(window.devicePixelRatio || 1, 1);
    canvas.width = canvas.offsetWidth * ratio;
    canvas.height = canvas.offsetHeight * ratio;
    ctx.scale(ratio, ratio);

    ctx.strokeStyle = '#000000';
    ctx.lineWidth = 2.5;
    ctx.lineCap = 'round';
    ctx.lineJoin = 'round';

    redrawPaths();
}

window.addEventListener('resize', resizeCanvas);
canvas.addEventListener('mousedown', startDrawing);
canvas.addEventListener('touchstart', startDrawing, { passive: false });

function getMousePos(e) {
    const rect = canvas.getBoundingClientRect();
    let clientX, clientY;

    if (e.type.includes('touch')) {
        clientX = e.touches[0].clientX;
        clientY = e.touches[0].clientY;
    } else {
        clientX = e.clientX;
        clientY = e.clientY;
    }

    const x = Math.max(0, Math.min(clientX - rect.left, rect.width)) / rect.width;
    const y = Math.max(0, Math.min(clientY - rect.top, rect.height)) / rect.height;

    return { x, y };
}

function startDrawing(e) {
    isDrawing = true;
    currentPath = [getMousePos(e)];

    window.addEventListener('mousemove', draw);
    window.addEventListener('mouseup', stopDrawing);
    window.addEventListener('touchmove', draw, { passive: false });
    window.addEventListener('touchend', stopDrawing);
}

function draw(e) {
    if (!isDrawing) return;
    e.preventDefault();

    currentPath.push(getMousePos(e));
    redrawPaths();
}

function stopDrawing() {
    if (!isDrawing) return;
    isDrawing = false;

    if (currentPath.length > 0) {
        paths.push([...currentPath]);
    }

    window.removeEventListener('mousemove', draw);
    window.removeEventListener('mouseup', stopDrawing);
    window.removeEventListener('touchmove', draw);
    window.removeEventListener('touchend', stopDrawing);
}

function redrawPaths() {
    ctx.clearRect(0, 0, canvas.width, canvas.height);
    paths.forEach(drawPath);
    if (isDrawing && currentPath.length > 0) {
        drawPath(currentPath);
    }
}

function drawPath(path) {
    if (path.length === 0) return;
    const w = canvas.offsetWidth;
    const h = canvas.offsetHeight;

    ctx.beginPath();
    ctx.moveTo(path[0].x * w, path[0].y * h);
    for (let i = 1; i < path.length; i++) {
        ctx.lineTo(path[i].x * w, path[i].y * h);
    }
    ctx.stroke();
}

clearBtn.addEventListener('click', () => {
    paths = [];
    currentPath = [];
    ctx.clearRect(0, 0, canvas.width, canvas.height);
});


const submitBtn = document.getElementById('submit-btn');
const legalCheckbox = document.getElementById('legal-checkbox');
const signatureError = document.getElementById('signature-error');

if (submitBtn) {
    submitBtn.addEventListener('click', async () => {
        const isSignatureEmpty = paths.length === 0 && currentPath.length === 0;
        const isChecked = legalCheckbox.checked;

        const nameInput = document.getElementById('signer-name-input');
        const emailInput = document.getElementById('signer-email-input');

        const nameValue = nameInput.value.trim();
        const emailValue = emailInput.value.trim();
        const emailRegex = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;
        const nonAsciiRegex = /[^\x00-\x7F]/;

        if (nonAsciiRegex.test(emailValue)) {
            signatureError.textContent = "The email address must contain only standard English characters.";
            signatureError.classList.remove('hidden');

            submitBtn.classList.add('animate-pulse');
            setTimeout(() => submitBtn.classList.remove('animate-pulse'), 500);
            return;
        }

        let detailsValid = true;
        if (!nameValue || nameValue.length < 2 || !emailRegex.test(emailValue)) {
            detailsValid = false;
        }

        if (isSignatureEmpty || !isChecked || !detailsValid) {
            let errorMsg = "Please check the following: ";
            let errors = [];

            if (!detailsValid) errors.push("fill in a valid Name and Email");
            if (isSignatureEmpty) errors.push("draw your signature");
            if (!isChecked) errors.push("agree to the legal terms");

            signatureError.textContent = errorMsg + errors.join(", ") + ".";
            signatureError.classList.remove('hidden');

            submitBtn.classList.add('animate-pulse');
            setTimeout(() => submitBtn.classList.remove('animate-pulse'), 500);
            return;
        }

        signatureError.classList.add('hidden');

        const originalBtnText = submitBtn.innerHTML;
        submitBtn.innerHTML = "Signing Document... <span class='animate-pulse'>⏳</span>";
        submitBtn.disabled = true;
        submitBtn.classList.add('opacity-80', 'cursor-not-allowed');

        const now = new Date();
        const timeZoneName = Intl.DateTimeFormat().resolvedOptions().timeZone;
        const localTimeString = now.toLocaleString('el-GR', {
            year: 'numeric', month: '2-digit', day: '2-digit',
            hour: '2-digit', minute: '2-digit', second: '2-digit',
            hour12: false
        });
        const clientFormattedTimestamp = `${localTimeString} (${timeZoneName})`;

        const payload = {
            signature_data: paths,
            signer_name: nameValue,
            signer_email: emailValue,
            signer_timestamp: clientFormattedTimestamp
        };

        const urlParams = new URLSearchParams(window.location.search);
        const currentToken = urlParams.get('token');

        try {
            const response = await apiFetch(`/documents/sign/${currentToken}`, {
                method: 'POST',
                body: payload
            });

            if (response.ok) {
                const result = await response.json();

                const mainContent = document.getElementById('main-signing-content');
                mainContent.innerHTML = `
                    <div class="text-center py-12">
                        <div class="w-20 h-20 bg-green-100 text-green-600 rounded-full flex items-center justify-center mx-auto mb-6 shadow-sm">
                            <svg class="w-10 h-10" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="3" d="M5 13l4 4L19 7"></path></svg>
                        </div>
                        <h1 class="text-3xl font-extrabold text-black mb-3">Document Signed!</h1>
                        <p class="text-gray-600 max-w-md mx-auto mb-8">Thank you for completing this agreement. A copy of the signed document has been sent to your email.</p>
                        <a href="${result.download_url}" target="_blank" class="inline-flex items-center gap-2 bg-black text-white font-bold px-8 py-4 rounded-xl hover:bg-gray-800 transition">
                            <svg class="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M4 16v1a3 3 0 003 3h10a3 3 0 003-3v-1m-4-4l-4 4m0 0l-4-4m4 4V4"></path></svg>
                            Download Signed Document
                        </a>
                    </div>
                `;
            } else {
                const errData = await response.json();
                signatureError.textContent = errData.detail || "Failed to sign document.";
                signatureError.classList.remove('hidden');
                submitBtn.disabled = false;
                submitBtn.innerHTML = originalBtnText;
            }
        } catch (e) {
            console.error(e);
            signatureError.textContent = "Network error. Please try again.";
            signatureError.classList.remove('hidden');
            submitBtn.disabled = false;
            submitBtn.innerHTML = originalBtnText;
        }
    });
}