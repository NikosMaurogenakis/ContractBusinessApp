(() => {
            const select = document.getElementById('recipient-field-type');
            const trigger = document.getElementById('recipient-field-type-trigger');
            const label = document.getElementById('recipient-field-type-label');
            const menu = document.getElementById('recipient-field-type-menu');
            const form = document.getElementById('recipient-field-form');

            if (!select || !trigger || !label || !menu || !form) return;

            document.body.appendChild(menu);

            const isOpen = () => !menu.classList.contains('hidden');

            const close = () => {
                menu.classList.add('hidden');
                trigger.setAttribute('aria-expanded', 'false');
            };

            const sync = () => {
                label.textContent = select.selectedOptions[0]?.textContent || 'Select type';
                menu.querySelectorAll('[data-value]').forEach(button => {
                    button.setAttribute('aria-selected', String(button.dataset.value === select.value));
                });
            };

            const render = () => {
                menu.replaceChildren();

                Array.from(select.options).forEach(option => {
                    const button = document.createElement('button');
                    button.type = 'button';
                    button.setAttribute('role', 'option');
                    button.dataset.value = option.value;
                    button.textContent = option.textContent;
                    button.disabled = option.disabled;
                    menu.appendChild(button);
                });

                sync();
            };

            const position = () => {
                const rect = trigger.getBoundingClientRect();
                const available = Math.max(32, window.innerHeight - rect.bottom - 14);

                menu.style.left = `${rect.left}px`;
                menu.style.top = `${rect.bottom + 6}px`;
                menu.style.width = `${rect.width}px`;
                menu.style.maxHeight = `${Math.min(240, available)}px`;
            };

            const open = () => {
                render();
                position();
                menu.classList.remove('hidden');
                trigger.setAttribute('aria-expanded', 'true');
            };

            trigger.addEventListener('click', () => isOpen() ? close() : open());

            trigger.addEventListener('keydown', event => {
                if (!['ArrowDown', 'ArrowUp'].includes(event.key)) return;
                event.preventDefault();
                if (!isOpen()) open();

                const options = Array.from(menu.querySelectorAll('button:not(:disabled)'));
                const selected = options.findIndex(button => button.dataset.value === select.value);
                const index = event.key === 'ArrowDown'
                    ? Math.min(selected + 1, options.length - 1)
                    : Math.max(selected - 1, 0);

                options[index]?.focus();
            });

            menu.addEventListener('click', event => {
                const button = event.target.closest('button[data-value]');
                if (!button || button.disabled) return;

                select.value = button.dataset.value;
                select.dispatchEvent(new Event('change', { bubbles: true }));
                close();
                trigger.focus();
            });

            menu.addEventListener('keydown', event => {
                const options = Array.from(menu.querySelectorAll('button:not(:disabled)'));
                const index = options.indexOf(document.activeElement);

                if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
                    event.preventDefault();
                    const step = event.key === 'ArrowDown' ? 1 : -1;
                    options[(index + step + options.length) % options.length]?.focus();
                } else if (event.key === 'Home') {
                    event.preventDefault();
                    options[0]?.focus();
                } else if (event.key === 'End') {
                    event.preventDefault();
                    options[options.length - 1]?.focus();
                }
            });

            document.addEventListener('keydown', event => {
                if (event.key === 'Escape' && isOpen()) {
                    event.preventDefault();
                    close();
                    trigger.focus();
                }
            });

            document.addEventListener('pointerdown', event => {
                if (isOpen() && !trigger.contains(event.target) && !menu.contains(event.target)) close();
            });

            document.addEventListener('scroll', event => {
                if (isOpen() && event.target !== menu && !menu.contains(event.target)) close();
            }, true);

            window.addEventListener('resize', () => {
                if (isOpen()) position();
            });

            new MutationObserver(() => {
                if (form.classList.contains('hidden')) close();
                sync();
            }).observe(form, { attributes: true, attributeFilter: ['class'] });

            select.addEventListener('change', sync);
            render();
        })();
