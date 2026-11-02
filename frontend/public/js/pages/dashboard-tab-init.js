(() => {
    if (localStorage.getItem('fastsign_logged_in') !== 'true') return;

    const name = localStorage.getItem('fastsign_user_name')?.trim();
    if (!name) return;

    const clean = name.replace(/[^a-zA-Zα-ωΑ-ΩάέήίόύώΆΈΉΊΌΎΏ\s]/g, '').trim();
    const parts = clean.split(/\s+/);
    const capitals = clean.match(/[A-ZΆΈΉΊΌΎΏΑ-Ω]/g);
    const initials = parts.length > 1 ? (parts[0][0] + parts[1][0]).toUpperCase()
        : capitals?.length >= 2 ? (capitals[0] + capitals[1]).toUpperCase()
        : clean.slice(0, 2).toUpperCase() || 'U';

    document.getElementById('welcome-message').textContent = `Welcome, ${name}`;
    document.getElementById('dropdown-name').textContent = name;

    const avatar = document.getElementById('avatar-btn');
    avatar.textContent = initials;
    avatar.style.pointerEvents = '';
})();

(() => {
                        const params = new URLSearchParams(window.location.search);

                        const tab =
                            ['agreements', 'templates'].includes(params.get('tab'))
                                ? params.get('tab')
                                : 'agreements';

                        const activeClass =
                            'text-xl font-bold text-[#1A1A1A] border-b-2 border-[#1A1A1A] pb-1 transition';

                        const inactiveClass =
                            'text-xl font-bold text-gray-400 hover:text-[#1A1A1A] border-b-2 border-transparent pb-1 transition';

                        document.getElementById('tab-agreements').className = inactiveClass;
                        document.getElementById('tab-templates').className = inactiveClass;
                        document.getElementById(`tab-${tab}`).className = activeClass;
                    })();
