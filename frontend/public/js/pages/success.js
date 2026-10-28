// Never allow a stored browser value to turn the signed-document link into
// a navigation to an attacker-controlled URL. Only our document endpoint is valid.
function safeSignedDownloadUrl(candidate, documentToken) {
    if (!candidate || !documentToken) return null;
    try {
        const allowedBase = new URL(API_URL);
        const parsed = new URL(candidate, allowedBase);
        const expectedPath = `/documents/view-signed/${encodeURIComponent(documentToken)}`;
        if (parsed.origin !== allowedBase.origin || parsed.pathname !== expectedPath ||
            parsed.username || parsed.password || parsed.hash) {
            return null;
        }
        return parsed.href;
    } catch (_) {
        return null;
    }
}

document.addEventListener('DOMContentLoaded', async () => {
    await window.FastSignI18n?.ready;
    const urlParams = new URLSearchParams(window.location.search);

    const token = urlParams.get('token');
    const signerId = urlParams.get('signer');

    const successAllowed = sessionStorage.getItem('fastsign_success_allowed') === 'true';

    sessionStorage.removeItem('fastsign_success_allowed');

    if (!successAllowed) {
        const params = new URLSearchParams();

        if (token) {
            params.set('token', token);
        }

        if (signerId) {
            params.set('signer', signerId);
        }

        window.location.replace(
            `sign.html?${params.toString()}`
        );

        return;
    }

    const brandEl = document.getElementById('success-brand');
    const titleEl = document.getElementById('success-document-title');
    const downloadBtn = document.getElementById('download-signed-btn');

    const revealBrand = () => {
        if (!brandEl) return;

        requestAnimationFrame(() => {
            brandEl.style.opacity = '1';
        });
    };

    // Restore download URL saved by sign.js
    if (token && downloadBtn) {
        const storedDownloadUrl = sessionStorage.getItem(
            `fastsign_download_${token}`
        );

        const safeDownload = safeSignedDownloadUrl(storedDownloadUrl, token);
        if (safeDownload) {
            downloadBtn.href = safeDownload;
        } else if (signerId) {
            // Multi-signer documents can use the signer id
            downloadBtn.href =
                `${API_URL}/documents/view-signed/${encodeURIComponent(token)}?signer=${encodeURIComponent(signerId)}`;
        } else {
            // Don't display a button that doesn't work
            downloadBtn.classList.add('hidden');
        }
    }

    if (!token) {
        revealBrand();
        return;
    }

    try {
        let statusPath = `/documents/${encodeURIComponent(token)}/status`;

        if (signerId) {
            statusPath += `?signer=${encodeURIComponent(signerId)}`;
        }

        const response = await apiFetch(statusPath);

        if (!response.ok) {
            revealBrand();
            return;
        }

        const data = await response.json();

        // Document title
        if (titleEl) {
            if (data.title) {
                titleEl.textContent =
                    data.title;

                titleEl.removeAttribute(
                    'data-i18n'
                );
            } else {
                titleEl.dataset.i18n =
                    'yourDocument';

                titleEl.textContent =
                    signT('yourDocument');
            }
        }

        // Company branding
        if (brandEl && (data.company_name || data.company_logo_url)) {
            brandEl.textContent = '';

            const wrapper = document.createElement('div');
            wrapper.style.display = 'flex';
            wrapper.style.alignItems = 'center';
            wrapper.style.gap = '8px';

            let logo = null;

            if (data.company_logo_url) {
                logo = document.createElement('img');
                logo.src = data.company_logo_url;
                logo.alt = data.company_name || signT('companyLogo');
                if (!data.company_name) {
                    logo.dataset.i18nAlt =
                        'companyLogo';
                }
                logo.style.height = '28px';
                logo.style.width = 'auto';
                logo.style.maxWidth = '120px';
                logo.style.objectFit = 'contain';

                wrapper.appendChild(logo);
            }

            if (data.company_name) {
                const name = document.createElement('span');

                name.textContent = data.company_name;
                name.style.fontWeight = '800';
                name.style.fontSize = '1.1rem';
                name.style.color = '#1A1A1A';
                name.style.letterSpacing = '-0.01em';

                wrapper.appendChild(name);
            }

            brandEl.appendChild(wrapper);

            if (logo && !logo.complete) {
                logo.addEventListener('load', revealBrand, { once: true });
                logo.addEventListener('error', revealBrand, { once: true });
            } else {
                revealBrand();
            }
        } else {
            // No custom branding -> show FastSign.
            revealBrand();
        }

    } catch (error) {
        console.error('Failed to load success page data:', error);

        // Keep FastSign as fallback
        revealBrand();
    }
});