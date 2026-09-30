const SIGN_LANGUAGES = [
    'en', 'de', 'el', 'fr', 'es', 'it', 'pt', 'nl', 'pl',
    'zh', 'ja', 'ko', 'tr', 'id', 'sv', 'da', 'no', 'cs', 'ro', 'uk'
];

const SIGN_LOCALE_PATH = 'js/pages/locales';

window.FastSignLocales = window.FastSignLocales || {};

const localePromises = {};

function getSavedSignerLanguage() {
    try {
        return localStorage.getItem('fastsign_signer_language');
    } catch {
        return null;
    }
}

function saveSignerLanguage(language) {
    try {
        localStorage.setItem(
            'fastsign_signer_language',
            language
        );
    } catch {
        // Ignore storage restrictions
    }
}

function getInitialSignerLanguage() {
    const saved =
        getSavedSignerLanguage();

    if (
        saved &&
        SIGN_LANGUAGES.includes(saved)
    ) {
        return saved;
    }

    let browserLanguage =
        (navigator.language || 'en').split('-')[0].toLowerCase();

    if (browserLanguage === 'nb' || browserLanguage === 'nn') {
        browserLanguage = 'no';
    }

    return SIGN_LANGUAGES.includes(
        browserLanguage
    )
        ? browserLanguage
        : 'en';
}

function loadSignerLocale(language) {
    const lang =
        SIGN_LANGUAGES.includes(language)
            ? language
            : 'en';

    if (window.FastSignLocales[lang]) {
        return Promise.resolve(lang);
    }

    if (localePromises[lang]) {
        return localePromises[lang];
    }

    localePromises[lang] =
        new Promise((resolve, reject) => {
            const script =
                document.createElement('script');

            script.src =
                `${SIGN_LOCALE_PATH}/${lang}.js`;

            script.onload = () => {
                if (
                    window.FastSignLocales[lang]
                ) {
                    resolve(lang);
                } else {
                    delete localePromises[lang];

                    reject(
                        new Error(
                            `Locale "${lang}" did not register correctly.`
                        )
                    );
                }
            };

            script.onerror = () => {
                delete localePromises[lang];
                script.remove();

                reject(
                    new Error(
                        `Failed to load locale "${lang}".`
                    )
                );
            };

            document.head.appendChild(
                script
            );
        });

    return localePromises[lang];
}

function waitForDocumentReady() {
    if (
        document.readyState !== 'loading'
    ) {
        return Promise.resolve();
    }

    return new Promise(resolve => {
        document.addEventListener(
            'DOMContentLoaded',
            resolve,
            { once: true }
        );
    });
}

function getSignerTranslations(language) {
    return (
        window.FastSignLocales[language] ||
        window.FastSignLocales.en ||
        {}
    );
}

function applySignerLanguage(language) {
    const lang =
        SIGN_LANGUAGES.includes(language)
            ? language
            : 'en';

    const translations =
        getSignerTranslations(lang);

    const english =
        window.FastSignLocales.en || {};

    document.documentElement.lang =
        lang;

    const pageTitleKey =
        document.documentElement
            .dataset.i18nTitleKey ||
        'pageTitle';

    document.title =
        translations[pageTitleKey] ??
        english[pageTitleKey] ??
        document.title;

    document
        .querySelectorAll('[data-i18n]')
        .forEach(element => {
            const key =
                element.dataset.i18n;

            const value =
                translations[key] ??
                english[key];

            if (value !== undefined) {
                element.textContent =
                    value;
            }
        });

    document
        .querySelectorAll('[data-i18n-html]')
        .forEach(element => {
            const key =
                element.dataset.i18nHtml;

            const value =
                translations[key] ??
                english[key];

            if (value !== undefined) {
                element.innerHTML =
                    value;
            }
        });

    document
        .querySelectorAll(
            '[data-i18n-placeholder]'
        )
        .forEach(element => {
            const key =
                element.dataset
                    .i18nPlaceholder;

            const value =
                translations[key] ??
                english[key];

            if (value !== undefined) {
                element.placeholder =
                    value;
            }
        });

    document
        .querySelectorAll(
            '[data-i18n-title]'
        )
        .forEach(element => {
            const key =
                element.dataset.i18nTitle;

            const value =
                translations[key] ??
                english[key];

            if (value !== undefined) {
                element.title =
                    value;
            }
        });

    document
        .querySelectorAll(
            '[data-i18n-aria-label]'
        )
        .forEach(element => {
            const key =
                element.dataset
                    .i18nAriaLabel;

            const value =
                translations[key] ??
                english[key];

            if (value !== undefined) {
                element.setAttribute(
                    'aria-label',
                    value
                );
            }
        });

    document
        .querySelectorAll(
            '[data-i18n-alt]'
        )
        .forEach(element => {
            const key =
                element.dataset.i18nAlt;

            const value =
                translations[key] ??
                english[key];

            if (value !== undefined) {
                element.alt = value;
            }
        });

    const selector =
        document.getElementById(
            'sign-language-select'
        );

    if (selector) {
        selector.value = lang;
    }

    document.documentElement
        .classList.remove(
            'i18n-pending'
        );
}

async function setSignerLanguage(language) {
    if (
        !SIGN_LANGUAGES.includes(language)
    ) {
        return;
    }

    try {
        await loadSignerLocale(language);

        saveSignerLanguage(language);
        applySignerLanguage(language);

    } catch (error) {
        console.error(error);

        await loadSignerLocale('en');

        saveSignerLanguage('en');
        applySignerLanguage('en');
    }
}

function signT(key) {
    const lang =
        document.documentElement.lang ||
        'en';

    const translations =
        getSignerTranslations(lang);

    const english =
        window.FastSignLocales.en || {};

    return (
        translations[key] ??
        english[key] ??
        key
    );
}

async function initializeSignerI18n() {
    const language =
        getInitialSignerLanguage();

    document.documentElement.lang =
        language;

    if (language !== 'en') {
        document.documentElement
            .classList.add(
                'i18n-pending'
            );
    }

    try {
        const loaders = [
            waitForDocumentReady(),
            loadSignerLocale('en')
        ];

        if (language !== 'en') {
            loaders.push(
                loadSignerLocale(language)
            );
        }

        await Promise.all(loaders);

        applySignerLanguage(language);

        document
            .getElementById(
                'sign-language-select'
            )
            ?.addEventListener(
                'change',
                event => {
                    setSignerLanguage(
                        event.target.value
                    );
                }
            );

        return language;

    } catch (error) {
        console.error(error);

        await Promise.all([
            waitForDocumentReady(),
            loadSignerLocale('en')
        ]);

        applySignerLanguage('en');

        return 'en';
    }
}

window.FastSignI18n = {
    t: signT,
    setLanguage: setSignerLanguage,
    getLanguage: () =>
        document.documentElement.lang ||
        'en',
    ready: null
};

window.FastSignI18n.ready =
    initializeSignerI18n();