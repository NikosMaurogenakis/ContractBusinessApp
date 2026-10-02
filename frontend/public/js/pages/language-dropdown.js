function initializeLanguageDropdowns() {
    const languages = window.FastSignLanguages || [];

    document
        .querySelectorAll('[data-language-dropdown]')
        .forEach(async host => {
            const mode =
                host.dataset.languageMode;

            const i18n =
                mode === 'legal'
                    ? window.FastSignLegalI18n
                    : window.FastSignI18n;

            if (!i18n || !languages.length) {
                return;
            }

            if (i18n.ready) {
                await i18n.ready;
            }

            host.innerHTML = `
                <div class="relative">
                    <button
                        type="button"
                        data-language-trigger
                        aria-haspopup="menu"
                        aria-expanded="false"
                        class="flex items-center gap-2 bg-white border border-gray-200 rounded-xl px-3 py-2 text-xs font-bold text-gray-600 outline-none focus:ring-2 focus:ring-black cursor-pointer hover:bg-gray-50 transition"
                    >
                        <svg
                            class="w-4 h-4 text-gray-400 flex-shrink-0"
                            fill="none"
                            stroke="currentColor"
                            viewBox="0 0 24 24"
                            aria-hidden="true"
                        >
                            <path
                                stroke-linecap="round"
                                stroke-linejoin="round"
                                stroke-width="2"
                                d="M12 21a9 9 0 100-18 9 9 0 000 18zm0 0c2.21 0 4-4.03 4-9s-1.79-9-4-9-4 4.03-4 9 1.79 9 4 9zM3.6 9h16.8M3.6 15h16.8"
                            ></path>
                        </svg>

                        <span data-language-label></span>

                        <svg
                            data-language-chevron
                            class="w-3.5 h-3.5 text-gray-400 transition-transform"
                            fill="none"
                            stroke="currentColor"
                            viewBox="0 0 24 24"
                            aria-hidden="true"
                        >
                            <path
                                stroke-linecap="round"
                                stroke-linejoin="round"
                                stroke-width="2"
                                d="M19 9l-7 7-7-7"
                            ></path>
                        </svg>
                    </button>

                    <div
                        data-language-menu
                        role="menu"
                        class="hidden absolute right-0 top-full mt-2 w-56 max-h-72 overflow-y-auto bg-white border border-gray-200 rounded-2xl shadow-xl z-[100] py-1"
                    ></div>
                </div>
            `;

            const trigger =
                host.querySelector(
                    '[data-language-trigger]'
                );

            const label =
                host.querySelector(
                    '[data-language-label]'
                );

            const menu =
                host.querySelector(
                    '[data-language-menu]'
                );

            const chevron =
                host.querySelector(
                    '[data-language-chevron]'
                );

            const getCurrentLanguage = () =>
                i18n.getLanguage?.() ||
                document.documentElement.lang ||
                'en';

            const updateUI = () => {
                const current =
                    getCurrentLanguage();

                const selected =
                    languages.find(
                        language =>
                            language.code === current
                    ) || languages[0];

                label.textContent =
                    selected.name;

                trigger.setAttribute(
                    'aria-label',
                    i18n.t?.('languageSelector') ||
                        'Language'
                );

                menu
                    .querySelectorAll(
                        '[data-language-value]'
                    )
                    .forEach(button => {
                        const active =
                            button.dataset
                                .languageValue ===
                            current;

                        button.classList.toggle(
                            'bg-gray-100',
                            active
                        );

                        button.classList.toggle(
                            'font-bold',
                            active
                        );

                        button.setAttribute(
                            'aria-checked',
                            String(active)
                        );
                    });
            };

            const closeMenu = () => {
                menu.classList.add('hidden');

                trigger.setAttribute(
                    'aria-expanded',
                    'false'
                );

                chevron.classList.remove(
                    'rotate-180'
                );
            };

            const openMenu = () => {
                menu.classList.remove('hidden');

                trigger.setAttribute(
                    'aria-expanded',
                    'true'
                );

                chevron.classList.add(
                    'rotate-180'
                );

                const active =
                    menu.querySelector(
                        '[aria-checked="true"]'
                    );

                active?.focus();
            };

            languages.forEach(language => {
                const button =
                    document.createElement(
                        'button'
                    );

                button.type = 'button';

                button.role =
                    'menuitemradio';

                button.dataset.languageValue =
                    language.code;

                button.textContent =
                    language.name;

                button.className =
                    'block w-full px-4 py-2.5 text-left text-sm text-gray-700 hover:bg-gray-50 transition-colors';

                button.addEventListener(
                    'click',
                    async () => {
                        await i18n.setLanguage(
                            language.code
                        );

                        updateUI();
                        closeMenu();
                        trigger.focus();
                    }
                );

                menu.appendChild(button);
            });

            trigger.addEventListener(
                'click',
                event => {
                    event.stopPropagation();

                    if (
                        menu.classList.contains(
                            'hidden'
                        )
                    ) {
                        openMenu();
                    } else {
                        closeMenu();
                    }
                }
            );

            menu.addEventListener(
                'keydown',
                event => {
                    const items = [
                        ...menu.querySelectorAll(
                            '[data-language-value]'
                        )
                    ];

                    const index =
                        items.indexOf(
                            document.activeElement
                        );

                    if (
                        event.key ===
                        'ArrowDown'
                    ) {
                        event.preventDefault();

                        items[
                            (index + 1) %
                                items.length
                        ]?.focus();
                    }

                    if (
                        event.key ===
                        'ArrowUp'
                    ) {
                        event.preventDefault();

                        items[
                            (index - 1 +
                                items.length) %
                                items.length
                        ]?.focus();
                    }

                    if (
                        event.key === 'Escape'
                    ) {
                        closeMenu();
                        trigger.focus();
                    }
                }
            );

            document.addEventListener(
                'click',
                event => {
                    if (
                        !host.contains(
                            event.target
                        )
                    ) {
                        closeMenu();
                    }
                }
            );

            updateUI();
        });
}

if (
    document.readyState === 'loading'
) {
    document.addEventListener(
        'DOMContentLoaded',
        initializeLanguageDropdowns,
        { once: true }
    );
} else {
    initializeLanguageDropdowns();
}