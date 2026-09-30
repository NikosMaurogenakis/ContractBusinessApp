const LEGAL_LANGUAGES = [
    'en', 'de', 'el', 'fr', 'es', 'it', 'pt', 'nl', 'pl',
    'zh', 'ja', 'ko', 'tr', 'id', 'sv', 'da', 'no', 'cs', 'ro', 'uk'
];

const LEGAL_LOCALE_PATH =
    'js/pages/legal-locales';

window.FastSignLegalLocales =
    window.FastSignLegalLocales || {};

const legalLocalePromises = {};

function getSavedLegalLanguage() {
    try {
        return localStorage.getItem(
            'fastsign_signer_language'
        );
    } catch {
        return null;
    }
}

function saveLegalLanguage(language) {
    try {
        localStorage.setItem(
            'fastsign_signer_language',
            language
        );
    } catch {}
}

function getInitialLegalLanguage() {
    const saved =
        getSavedLegalLanguage();

    if (
        saved &&
        LEGAL_LANGUAGES.includes(saved)
    ) {
        return saved;
    }

    let browserLanguage =
    (navigator.language || 'en').split('-')[0].toLowerCase();

    if (browserLanguage === 'nb' || browserLanguage === 'nn') {
        browserLanguage = 'no';
    }

    return LEGAL_LANGUAGES.includes(
        browserLanguage
    )
        ? browserLanguage
        : 'en';
}

function loadLegalLocale(language) {
    const lang =
        LEGAL_LANGUAGES.includes(language)
            ? language
            : 'en';

    if (
        window.FastSignLegalLocales[lang]
    ) {
        return Promise.resolve(lang);
    }

    if (legalLocalePromises[lang]) {
        return legalLocalePromises[lang];
    }

    legalLocalePromises[lang] =
        new Promise((resolve, reject) => {
            const script =
                document.createElement('script');

            script.src =
                `${LEGAL_LOCALE_PATH}/${lang}.js`;

            script.onload = () => {
                if (
                    window.FastSignLegalLocales[
                        lang
                    ]
                ) {
                    resolve(lang);
                } else {
                    delete legalLocalePromises[
                        lang
                    ];

                    reject(
                        new Error(
                            `Legal locale "${lang}" did not register correctly.`
                        )
                    );
                }
            };

            script.onerror = () => {
                delete legalLocalePromises[
                    lang
                ];

                script.remove();

                reject(
                    new Error(
                        `Failed to load legal locale "${lang}".`
                    )
                );
            };

            document.head.appendChild(
                script
            );
        });

    return legalLocalePromises[lang];
}

function waitForLegalDocumentReady() {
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

function getLegalTranslations(language) {
    return (
        window.FastSignLegalLocales[
            language
        ] ||
        window.FastSignLegalLocales.en ||
        {}
    );
}

function applyLegalLanguage(language) {
    const lang =
        LEGAL_LANGUAGES.includes(language)
            ? language
            : 'en';

    const translations =
        getLegalTranslations(lang);

    const english =
        window.FastSignLegalLocales.en ||
        {};

    const page =
        document.documentElement
            .dataset.legalPage;

    document.documentElement.lang =
        lang;

    const titleKey =
        page === 'privacy'
            ? 'privacyPageTitle'
            : 'termsPageTitle';

    document.title =
        translations[titleKey] ??
        english[titleKey] ??
        document.title;

    document
        .querySelectorAll(
            '[data-legal-i18n]'
        )
        .forEach(element => {
            const key =
                element.dataset.legalI18n;

            const value =
                translations[key] ??
                english[key];

            if (value !== undefined) {
                element.textContent =
                    value;
            }
        });

    document
        .querySelectorAll(
            '[data-legal-i18n-aria-label]'
        )
        .forEach(element => {
            const key =
                element.dataset
                    .legalI18nAriaLabel;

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
            '[data-legal-i18n-html]'
        )
        .forEach(element => {
            const key =
                element.dataset
                    .legalI18nHtml;

            const value =
                translations[key] ??
                english[key];

            if (value !== undefined) {
                element.innerHTML =
                    value;
            }
        });

    const selector =
        document.getElementById(
            'legal-language-select'
        );

    if (selector) {
        selector.value = lang;
    }

    document.documentElement
        .classList.remove(
            'legal-i18n-pending'
        );
}

async function setLegalLanguage(
    language
) {
    if (
        !LEGAL_LANGUAGES.includes(
            language
        )
    ) {
        return;
    }

    try {
        await loadLegalLocale(language);

        saveLegalLanguage(language);
        applyLegalLanguage(language);

        if (
            typeof translateLegalAuthNavigation ===
            'function'
        ) {
            translateLegalAuthNavigation();
        }
    } catch (error) {
        console.error(error);

        await loadLegalLocale('en');

        saveLegalLanguage('en');
        applyLegalLanguage('en');
    }
}

function legalT(key) {
    const lang =
        document.documentElement.lang ||
        'en';

    const translations =
        getLegalTranslations(lang);

    const english =
        window.FastSignLegalLocales.en ||
        {};

    return (
        translations[key] ??
        english[key] ??
        key
    );
}

async function initializeLegalI18n() {
    const language =
        getInitialLegalLanguage();

    document.documentElement.lang =
        language;

    if (language !== 'en') {
        document.documentElement
            .classList.add(
                'legal-i18n-pending'
            );
    }

    try {
        const loaders = [
            waitForLegalDocumentReady(),
            loadLegalLocale('en')
        ];

        if (language !== 'en') {
            loaders.push(
                loadLegalLocale(language)
            );
        }

        await Promise.all(loaders);

        applyLegalLanguage(language);

        document
            .getElementById(
                'legal-language-select'
            )
            ?.addEventListener(
                'change',
                event => {
                    setLegalLanguage(
                        event.target.value
                    );
                }
            );

    } catch (error) {
        console.error(error);

        await Promise.all([
            waitForLegalDocumentReady(),
            loadLegalLocale('en')
        ]);

        applyLegalLanguage('en');
    }
}

window.FastSignLegalI18n = {
    t: legalT,
    setLanguage: setLegalLanguage,
    ready: null
};

window.FastSignLegalI18n.ready =
    initializeLegalI18n();