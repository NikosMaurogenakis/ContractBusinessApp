function getInitials(fullName) {
    if (!fullName) return 'U';
    const cleanName = fullName.replace(/[^a-zA-Zα-ωΑ-ΩάέήίόύώΆΈΉΊΌΎΏ\s]/g, '').trim();
    if (!cleanName) return 'U';
    const parts = cleanName.split(/\s+/);
    if (parts.length >= 2) return (parts[0][0] + parts[1][0]).toUpperCase();
    const capitalLetters = cleanName.match(/[A-ZΆΈΉΊΌΎΏΑ-Ω]/g);
    if (capitalLetters && capitalLetters.length >= 2) return (capitalLetters[0] + capitalLetters[1]).toUpperCase();
    if (cleanName.length >= 2) return cleanName.substring(0, 2).toUpperCase();
    return cleanName.toUpperCase() || 'U';
}

async function logout(redirectUrl = null) {
    await apiFetch('/api/auth/logout', { method: 'POST' });
    localStorage.removeItem('fastsign_logged_in');
    localStorage.removeItem('fastsign_user_name');
    if (redirectUrl) {
        window.location.href = redirectUrl;
    } else {
        window.location.reload();
    }
}

async function redirectToExpiredLogin(response) {
    let reason = null;
    try {
        const data = await response.json();
        if (data?.detail === 'session_max_age_exceeded') reason = 'max_age';
        else if (data?.detail === 'session_inactive_expired') reason = 'inactive';
    } catch (_) {}

    localStorage.removeItem('fastsign_logged_in');
    localStorage.removeItem('fastsign_user_name');
    window.location.replace(reason ? `login.html?expired=${reason}` : 'login.html');
}

async function checkAuthOptional() {
    const navSection = document.getElementById('nav-auth-section');
    const isLoggedIn = localStorage.getItem('fastsign_logged_in');

    if (isLoggedIn !== 'true') {
        document.documentElement.classList.remove('auth-pending');
        navSection?.classList.remove('invisible', 'opacity-0');
        return null;
    }

    const cachedName = localStorage.getItem('fastsign_user_name') || 'User';
    const initials = getInitials(cachedName);

    if (navSection) {
        navSection.innerHTML = `
            <a href="dashboard.html" class="text-sm font-semibold text-[#1A1A1A] hover:text-blue-600 transition mr-4">Dashboard</a>
            <div class="relative inline-block text-left" id="avatar-container">
                <button id="avatar-btn" class="flex items-center justify-center w-10 h-10 rounded-full bg-black text-[#F5F2EB] font-bold text-sm focus:outline-none hover:ring-2 hover:ring-offset-2 hover:ring-black transition shadow-sm" aria-expanded="false" aria-haspopup="true">
                </button>
                <div id="avatar-dropdown" class="hidden origin-top-right absolute right-0 mt-2 w-56 rounded-2xl shadow-lg bg-white border border-[#E8E4D9] ring-1 ring-black ring-opacity-5 focus:outline-none z-50 overflow-hidden transform transition-all">
                    <div class="px-4 py-3 bg-gray-50 border-b border-[#E8E4D9]">
                        <p id="dropdown-name" class="text-sm font-semibold text-[#1A1A1A] truncate"></p>
                        <p id="dropdown-email" class="text-xs text-[#5C5952] truncate mt-0.5">Loading...</p>
                    </div>
                    <div class="py-1">
                        <a href="settings.html" class="block px-4 py-2 text-sm text-[#5C5952] hover:bg-gray-50 hover:text-black transition">Settings</a>
                    </div>
                    <div class="border-t border-[#E8E4D9]"></div>
                    <div class="py-1">
                        <button id="logout-btn" class="w-full text-left block px-4 py-2 text-sm text-red-600 hover:bg-red-50 font-medium transition">Log out</button>
                    </div>
                </div>
            </div>
        `;

        // Values from localStorage are not trusted; write them as text.
        document.getElementById('dropdown-name').textContent = cachedName;
        document.getElementById('avatar-btn').textContent = initials;

        const avatarBtn = document.getElementById('avatar-btn');
        const dropdown = document.getElementById('avatar-dropdown');
        const logoutBtn = document.getElementById('logout-btn');

        avatarBtn.addEventListener('click', (e) => {
            e.stopPropagation();
            dropdown.classList.toggle('hidden');
        });

        document.addEventListener('click', (e) => {
            if (!avatarBtn.contains(e.target) && !dropdown.contains(e.target)) {
                dropdown.classList.add('hidden');
            }
        });
        
        requestAnimationFrame(() => {
            navSection.classList.remove('invisible', 'opacity-0');
        });

        logoutBtn.addEventListener('click', () => logout());
    }

    try {
        const response = await apiFetch('/api/auth/me');

        if (response.ok) {
            const user = await response.json();

            document.getElementById('dropdown-name').textContent = user.full_name;
            document.getElementById('dropdown-email').textContent = user.email;
            document.getElementById('avatar-btn').textContent = getInitials(user.full_name);

            if (user.is_admin && !document.getElementById('admin-menu-added')) {
                const adminLinkHTML = `
                    <div id="admin-menu-added">
                        <div class="border-t border-[#E8E4D9]"></div>
                        <div class="py-1">
                            <a href="admin-unlock.html" class="block px-4 py-2 text-sm font-bold text-blue-600 hover:bg-blue-50 transition">Admin Panel</a>
                        </div>
                    </div>
                `;
                const dropdownMenu = document.getElementById('avatar-dropdown');
                const settingsDiv = dropdownMenu.querySelector('.py-1');
                settingsDiv.insertAdjacentHTML('afterend', adminLinkHTML);
            }

            const emailInput = document.getElementById('email');
            if (emailInput) {
                emailInput.value = user.email;
                emailInput.readOnly = true;
                emailInput.classList.add('bg-gray-100', 'cursor-not-allowed', 'text-gray-500');
            }

            localStorage.setItem('fastsign_user_name', user.full_name);

            setTimeout(() => {
                document.documentElement.classList.remove('auth-pending');
            }, 0);

            return user;                           
        } else if (response.status === 401) {
            await redirectToExpiredLogin(response);
            return null;
        } else {
            console.warn('Authentication check temporarily failed:', response.status);
            document.documentElement.classList.remove('auth-pending');
            return null;
        }
    } catch (error) {
        console.error("Auth check failed:", error);
        return null;                                   
    }
}

async function requireAuth() {
    try {
        const response = await apiFetch('/api/auth/me');

        if (response.ok) {
            const data = await response.json();
            localStorage.setItem('fastsign_user_name', data.full_name);
            return data;
        }

        if (response.status === 401) {
            await redirectToExpiredLogin(response);
        } else {
            console.warn('Authentication check temporarily failed:', response.status);
        }
        return null;
    } catch (error) {
        console.error('Authentication check failed:', error);
        return null;
    }
}