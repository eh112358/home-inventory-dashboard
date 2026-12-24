// HTML escape helper to prevent XSS
function escapeHtml(text) {
    if (text === null || text === undefined) return '';
    const div = document.createElement('div');
    div.textContent = String(text);
    return div.innerHTML;
}

// API helper
async function api(endpoint, options = {}) {
    const response = await fetch(`/api${endpoint}`, {
        ...options,
        headers: {
            'Content-Type': 'application/json',
            ...options.headers
        },
        credentials: 'include'
    });

    if (response.status === 401) {
        showLogin();
        throw new Error('Unauthorized');
    }

    return response.json();
}

// State
let categories = [];
let consumables = [];
let currentView = 'home';
let inventoryTab = 'overview';
let collapsedCategories = JSON.parse(localStorage.getItem('collapsedCategories') || '{}');
let stockSetupComplete = true;
let householdMembers = [];
let currentMember = null;
let householdSetupComplete = true;
let homeWeatherTimer = null;
let homeScope = 'all';
let choresScope = 'all';
let scopeMemberId = null;
let latestChores = [];

const MODULE_VIEWS = new Set(['home', 'inventory', 'shopping', 'chores', 'pets']);
const HOME_WEATHER_REFRESH_MS = 30 * 60 * 1000;
const INVENTORY_TABS = new Set(['overview', 'stock', 'purchases']);

// Environment indicator
async function loadEnvironment() {
    try {
        const response = await fetch('/api/environment');
        const data = await response.json();
        const env = data.environment?.toLowerCase();

        if (env && env !== 'production') {
            // Update page title
            const envLabel = env.toUpperCase();
            document.title = `[${envLabel}] Family Home`;

            // Update header badge
            const badge = document.getElementById('env-badge');
            if (badge) {
                badge.textContent = envLabel;
                badge.classList.remove('hidden');
                badge.classList.add(`env-${env}`);
            }
        }
    } catch {
        // Silently ignore - environment indicator is non-critical
    }
}

// DOM Elements
const loginScreen = document.getElementById('login-screen');
const appScreen = document.getElementById('app-screen');
const loginForm = document.getElementById('login-form');
const loginError = document.getElementById('login-error');
const logoutBtn = document.getElementById('logout-btn');

// Initialize
document.addEventListener('DOMContentLoaded', async () => {
    // Load environment indicator (runs regardless of auth)
    loadEnvironment();

    try {
        const auth = await api('/auth/check');
        if (auth.authenticated) {
            currentMember = auth.member || null;
            householdSetupComplete = !!auth.household_setup_complete;
            showApp();
        } else {
            showLogin();
        }
    } catch {
        showLogin();
    }

    setupEventListeners();
});

function setupEventListeners() {
    // Login form
    loginForm.addEventListener('submit', handleLogin);
    const setupForm = document.getElementById('login-setup-form');
    if (setupForm) setupForm.addEventListener('submit', handleLoginSetup);
    logoutBtn.addEventListener('click', handleLogout);

    // Settings modal
    document.getElementById('settings-btn').addEventListener('click', openSettingsModal);
    document.getElementById('download-backup-btn').addEventListener('click', downloadBackup);
    document.getElementById('restore-backup-btn').addEventListener('click', triggerRestoreUpload);
    document.getElementById('restore-file-input').addEventListener('change', handleRestoreUpload);

    // Easter egg
    document.getElementById('easter-egg-trigger').addEventListener('click', triggerHeartsAnimation);

    // Module navigation (top + mobile + stub CTAs)
    document.querySelectorAll('[data-view]').forEach(btn => {
        if (btn.closest('.module-subnav')) return;
        btn.addEventListener('click', () => navigateTo(btn.dataset.view));
    });

    // Inventory sub-tabs
    document.querySelectorAll('[data-inventory-tab]').forEach(btn => {
        btn.addEventListener('click', () => {
            inventoryTab = btn.dataset.inventoryTab;
            syncPath();
            switchInventoryTab(inventoryTab);
        });
    });

    // Assignment scope toggles (Home & Chores)
    document.querySelectorAll('[data-home-scope]').forEach(btn => {
        btn.addEventListener('click', () => {
            const nextScope = btn.dataset.homeScope === 'mine' ? 'mine' : 'all';
            if (nextScope === homeScope) return;
            homeScope = nextScope;
            syncScopeToggle('[data-home-scope]', homeScope);
            loadHome();
        });
    });

    document.querySelectorAll('[data-chores-scope]').forEach(btn => {
        btn.addEventListener('click', () => {
            const nextScope = btn.dataset.choresScope === 'mine' ? 'mine' : 'all';
            if (nextScope === choresScope) return;
            choresScope = nextScope;
            syncScopeToggle('[data-chores-scope]', choresScope);
            renderChores(latestChores);
        });
    });

    // Compact header on scroll (desktop only)
    window.addEventListener('scroll', () => {
        const header = document.querySelector('header');
        if (window.scrollY > 50) {
            header.classList.add('compact');
        } else {
            header.classList.remove('compact');
        }
    });

    window.addEventListener('popstate', () => {
        applyRoute(parsePath());
    });

    // Category filters
    document.getElementById('dashboard-category-filter').addEventListener('change', loadDashboard);
    document.getElementById('inventory-category-filter').addEventListener('change', loadInventory);

    // Forms
    document.getElementById('purchase-form').addEventListener('submit', handleNewPurchase);
    document.getElementById('add-item-form').addEventListener('submit', handleAddItem);
    document.getElementById('edit-item-form').addEventListener('submit', handleEditItem);
    document.getElementById('quick-purchase-form').addEventListener('submit', handleQuickPurchase);
    document.getElementById('usage-form').addEventListener('submit', handleUsage);
    document.getElementById('delete-item-btn').addEventListener('click', handleDeleteItem);
    document.getElementById('stock-setup-save-btn').addEventListener('click', saveStockSetup);
    document.getElementById('stock-setup-empty-btn').addEventListener('click', markAllStockEmpty);

    // Modals
    document.querySelectorAll('.close-modal').forEach(btn => {
        btn.addEventListener('click', () => {
            document.querySelectorAll('.modal').forEach(m => m.classList.add('hidden'));
        });
    });

    // Close modal on outside click
    document.querySelectorAll('.modal').forEach(modal => {
        modal.addEventListener('click', (e) => {
            if (e.target === modal) modal.classList.add('hidden');
        });
    });

    // Set default purchase date to today
    document.getElementById('purchase-date').valueAsDate = new Date();

    // FAB (Floating Action Button)
    document.getElementById('fab-add').addEventListener('click', openFabPurchase);

    const addMemberForm = document.getElementById('add-member-form');
    if (addMemberForm) addMemberForm.addEventListener('submit', handleAddMember);
    const addChoreForm = document.getElementById('add-chore-form');
    if (addChoreForm) addChoreForm.addEventListener('submit', handleAddChore);
    const addPetForm = document.getElementById('add-pet-form');
    if (addPetForm) addPetForm.addEventListener('submit', handleAddPet);
    const shoppingPushBtn = document.getElementById('shopping-push-btn');
    if (shoppingPushBtn) shoppingPushBtn.addEventListener('click', handleShoppingPush);
    const changeCredentialForm = document.getElementById('change-credential-form');
    if (changeCredentialForm) changeCredentialForm.addEventListener('submit', handleChangeOwnCredential);
    const weatherLocationForm = document.getElementById('weather-location-form');
    if (weatherLocationForm) weatherLocationForm.addEventListener('submit', saveWeatherLocation);
    const householdSetupForm = document.getElementById('household-setup-form');
    if (householdSetupForm) householdSetupForm.addEventListener('submit', handleHouseholdSetupAdd);
    const householdSkip = document.getElementById('household-setup-skip-btn');
    if (householdSkip) householdSkip.addEventListener('click', () => finishHouseholdSetup());
    const householdDone = document.getElementById('household-setup-done-btn');
    if (householdDone) householdDone.addEventListener('click', () => finishHouseholdSetup());
}

// Auth functions
function isAdult() {
    return currentMember && currentMember.role === 'adult';
}

function defaultScopeForMember(member) {
    return member && member.role !== 'adult' ? 'mine' : 'all';
}

function syncDefaultScopesForMember() {
    const memberId = currentMember ? currentMember.id : null;
    if (memberId !== scopeMemberId) {
        const scope = defaultScopeForMember(currentMember);
        homeScope = scope;
        choresScope = scope;
        scopeMemberId = memberId;
    }
}

function isItemForCurrentMember(item) {
    if (!item) return false;
    const assigneeId = item.assignee_member_id;
    if (assigneeId === null || assigneeId === undefined || assigneeId === '') {
        return true;
    }
    if (!currentMember) return false;
    return Number(assigneeId) === Number(currentMember.id);
}

function syncScopeToggle(selector, activeScope) {
    document.querySelectorAll(selector).forEach(btn => {
        const scope = btn.dataset.homeScope || btn.dataset.choresScope;
        const isActive = scope === activeScope;
        btn.classList.toggle('active', isActive);
        btn.setAttribute('aria-pressed', isActive ? 'true' : 'false');
    });
}

function applyRoleUi() {
    document.querySelectorAll('.adult-only').forEach(el => {
        el.classList.toggle('hidden', !isAdult());
    });
    const fab = document.getElementById('fab-add');
    if (fab && currentView === 'inventory') {
        fab.classList.toggle('hidden', !isAdult());
    }
    const signedIn = document.getElementById('signed-in-as');
    if (signedIn) {
        signedIn.textContent = currentMember ? currentMember.name : '';
    }
    const settingsSignedIn = document.getElementById('settings-signed-in');
    if (settingsSignedIn && currentMember) {
        settingsSignedIn.textContent = `Signed in as ${currentMember.name} (${currentMember.role})`;
    }
    const actorText = currentMember ? `Marking done as ${currentMember.name}` : '';
    ['chore-actor-label', 'pet-actor-label'].forEach(id => {
        const el = document.getElementById(id);
        if (el) el.textContent = actorText;
    });
}

async function loadLoginHousehold() {
    const response = await fetch('/api/auth/household', { credentials: 'include' });
    const data = await response.json();
    const members = Array.isArray(data.members) ? data.members : [];
    const select = document.getElementById('login-member');
    const loginFormEl = document.getElementById('login-form');
    const setupForm = document.getElementById('login-setup-form');
    const lead = document.getElementById('login-lead');

    if (data.needs_setup) {
        if (lead) lead.textContent = 'Set the Admin login for this household';
        if (loginFormEl) loginFormEl.classList.add('hidden');
        if (setupForm) setupForm.classList.remove('hidden');
        return;
    }

    if (lead) lead.textContent = 'Choose your name and enter your PIN or password';
    if (setupForm) setupForm.classList.add('hidden');
    if (loginFormEl) loginFormEl.classList.remove('hidden');
    if (select) {
        select.innerHTML = members.map(m => {
            const disabled = m.has_credential ? '' : ' disabled';
            const suffix = m.has_credential ? '' : ' (no login yet)';
            return `<option value="${m.id}"${disabled}>${escapeHtml(m.name)}${suffix}</option>`;
        }).join('');
        const firstReady = members.find(m => m.has_credential);
        if (firstReady) select.value = String(firstReady.id);
    }
}

async function handleLoginSetup(e) {
    e.preventDefault();
    const setupError = document.getElementById('login-setup-error');
    const credential = document.getElementById('setup-credential-input').value;
    try {
        const response = await fetch('/api/auth/setup', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            credentials: 'include',
            body: JSON.stringify({ credential }),
        });
        const result = await response.json();
        if (!response.ok) {
            setupError.textContent = result.error || 'Could not save login';
            return;
        }
        currentMember = result.member;
        householdSetupComplete = false;
        showApp();
    } catch {
        setupError.textContent = 'Could not save login';
    }
}

async function handleLogin(e) {
    e.preventDefault();
    const password = document.getElementById('password-input').value;
    const memberId = document.getElementById('login-member').value;

    try {
        const result = await api('/auth/login', {
            method: 'POST',
            body: JSON.stringify({ member_id: Number(memberId), credential: password })
        });

        if (result.success) {
            currentMember = result.member;
            showApp();
        }
    } catch (err) {
        loginError.textContent = 'Invalid name or PIN/password';
    }
}

async function handleLogout() {
    await api('/auth/logout', { method: 'POST' });
    currentMember = null;
    scopeMemberId = null;
    showLogin();
}

function showLogin() {
    loginScreen.classList.remove('hidden');
    appScreen.classList.add('hidden');
    const fab = document.getElementById('fab-add');
    if (fab) fab.classList.add('hidden');
    document.getElementById('password-input').value = '';
    const setupInput = document.getElementById('setup-credential-input');
    if (setupInput) setupInput.value = '';
    loginError.textContent = '';
    const setupError = document.getElementById('login-setup-error');
    if (setupError) setupError.textContent = '';
    loadLoginHousehold();
}

async function showApp() {
    loginScreen.classList.add('hidden');
    appScreen.classList.remove('hidden');

    const auth = await api('/auth/check');
    if (auth.authenticated) {
        currentMember = auth.member;
        householdSetupComplete = !!auth.household_setup_complete;
    }
    syncDefaultScopesForMember();
    applyRoleUi();

    await loadCategories();
    await loadMembers();
    await checkStockSetup();
    await applyRoute(parsePath());
    maybeShowHouseholdSetup();
}

function parsePath() {
    const raw = (window.location.pathname || '/').replace(/^\/+|\/+$/g, '');
    if (!raw) {
        return { view: 'home', inventoryTab: 'overview' };
    }
    const parts = raw.split('/');
    const view = MODULE_VIEWS.has(parts[0]) ? parts[0] : 'home';
    let tab = 'overview';
    if (view === 'inventory' && parts[1] === 'manage') {
        tab = 'stock';
    } else if (view === 'inventory' && parts[1] && INVENTORY_TABS.has(parts[1])) {
        tab = parts[1];
    }
    return { view, inventoryTab: tab };
}

function syncPath() {
    let path = `/${currentView}`;
    if (currentView === 'inventory' && inventoryTab && inventoryTab !== 'overview') {
        path = `/inventory/${inventoryTab}`;
    } else if (currentView === 'home') {
        path = '/';
    }
    if (window.location.pathname !== path) {
        history.pushState({ view: currentView, inventoryTab }, '', path);
    }
}

function navigateTo(view, tab) {
    if (!MODULE_VIEWS.has(view)) return;
    currentView = view;
    if (view === 'inventory') {
        inventoryTab = tab && INVENTORY_TABS.has(tab) ? tab : inventoryTab || 'overview';
    }
    syncPath();
    switchView(view);
}

async function applyRoute(route) {
    currentView = route.view;
    inventoryTab = route.inventoryTab || 'overview';
    await switchView(currentView);
}

async function checkStockSetup() {
    try {
        const status = await api('/setup/status');
        stockSetupComplete = !!status.stock_setup_complete;
        if (status.needs_stock_setup && isAdult() && !shouldShowHouseholdSetup()) {
            await openStockSetupModal();
        }
    } catch {
        stockSetupComplete = true;
    }
}

// View switching
async function switchView(view) {
    currentView = view;

    document.querySelectorAll('.view').forEach(v => v.classList.add('hidden'));
    const viewEl = document.getElementById(`${view}-view`);
    if (viewEl) viewEl.classList.remove('hidden');

    document.body.classList.toggle('on-home', view === 'home');

    document.querySelectorAll('.nav-btn, .mobile-nav-btn').forEach(btn => {
        btn.classList.toggle('active', btn.dataset.view === view);
    });

    // FAB is inventory-oriented; keep home & purchases form calm
    const fab = document.getElementById('fab-add');
    if (fab) {
        fab.classList.toggle('hidden', view !== 'inventory' || inventoryTab === 'purchases' || !isAdult());
    }

    switch (view) {
        case 'home':
            await loadHome();
            break;
        case 'inventory':
            await switchInventoryTab(inventoryTab || 'overview');
            break;
        case 'shopping':
            await loadShopping();
            break;
        case 'chores':
            await loadChores();
            break;
        case 'pets':
            await loadPets();
            break;
    }
}

async function switchInventoryTab(tab) {
    inventoryTab = INVENTORY_TABS.has(tab) ? tab : 'overview';

    document.querySelectorAll('.inventory-tab').forEach(el => el.classList.add('hidden'));
    const tabEl = document.getElementById(`inventory-tab-${inventoryTab}`);
    if (tabEl) tabEl.classList.remove('hidden');

    document.querySelectorAll('[data-inventory-tab]').forEach(btn => {
        btn.classList.toggle('active', btn.dataset.inventoryTab === inventoryTab);
    });

    const fab = document.getElementById('fab-add');
    if (fab && currentView === 'inventory') {
        fab.classList.toggle('hidden', inventoryTab === 'purchases' || !isAdult());
    }

    switch (inventoryTab) {
        case 'overview':
            await loadDashboard();
            break;
        case 'stock':
            await loadInventory();
            break;
        case 'purchases':
            await loadPurchases();
            break;
    }
}

function homeKindLabel(kind) {
    if (kind === 'pet') return 'Pet care';
    if (kind === 'chore') return 'Chore';
    return 'Buy';
}

async function completeHomeAction(kind, id, row) {
    const path = kind === 'pet'
        ? `/pet-care-tasks/${id}/complete`
        : `/chores/${id}/complete`;
    if (row) row.classList.add('is-done');
    try {
        const result = await api(path, {
            method: 'POST',
            body: JSON.stringify({}),
        });
        if (result.error) {
            if (row) row.classList.remove('is-done');
            alert(result.error);
            return;
        }
        await loadHome();
    } catch (err) {
        if (row) row.classList.remove('is-done');
        alert(err.message);
    }
}

async function loadHome() {
    syncDefaultScopesForMember();
    syncScopeToggle('[data-home-scope]', homeScope);

    const data = await api(`/home?scope=${encodeURIComponent(homeScope)}`);
    stockSetupComplete = data.stock_setup_complete !== false;

    const greeting = document.getElementById('home-greeting');
    if (greeting) greeting.textContent = data.greeting || '';
    document.getElementById('home-headline').textContent = data.headline || 'Today';
    document.getElementById('home-supporting').textContent = data.supporting || '';
    renderHomeWeather(data.weather);

    const setupBtn = document.getElementById('home-stock-setup');
    if (setupBtn) setupBtn.classList.toggle('hidden', !data.needs_stock_setup);

    const countsByScope = data.counts_by_scope || {};
    const mineCountEl = document.getElementById('home-scope-mine-count');
    const allCountEl = document.getElementById('home-scope-all-count');
    const rawActions = Array.isArray(data.due_actions) ? data.due_actions : [];
    const actions = homeScope === 'mine'
        ? rawActions.filter(isItemForCurrentMember)
        : rawActions;

    if (mineCountEl) {
        const mineTotal = countsByScope.mine ? countsByScope.mine.total : rawActions.filter(isItemForCurrentMember).length;
        mineCountEl.textContent = String(mineTotal);
    }
    if (allCountEl) {
        const allTotal = countsByScope.all ? countsByScope.all.total : rawActions.length;
        allCountEl.textContent = String(allTotal);
    }

    const list = document.getElementById('home-due-list');
    const empty = document.getElementById('home-due-empty');
    const more = document.getElementById('home-due-more');

    list.innerHTML = actions.map((item, index) => {
        const canComplete = item.action === 'complete';
        const actionHtml = canComplete
            ? `<button type="button" class="btn btn-tonal btn-sm home-due-done" data-kind="${escapeHtml(item.kind)}" data-id="${escapeHtml(item.id)}">Done</button>`
            : `<button type="button" class="btn btn-secondary btn-sm home-due-open" data-module="${escapeHtml(item.module)}">Open</button>`;
        return `
            <li class="home-due-item home-due-${escapeHtml(item.kind)}" style="--due-delay: ${index * 40}ms">
                <span class="home-due-kind">${escapeHtml(homeKindLabel(item.kind))}</span>
                <span class="home-due-copy">
                    <span class="home-due-title">${escapeHtml(item.title)}</span>
                    <span class="home-due-detail">${escapeHtml(item.detail || '')}</span>
                </span>
                ${actionHtml}
            </li>
        `;
    }).join('');

    if (actions.length === 0) {
        if (homeScope === 'mine') {
            const otherChores = Number(data.other_chores_due || 0);
            if (otherChores > 0) {
                const phrase = otherChores === 1 ? '1 chore is' : `${otherChores} chores are`;
                empty.innerHTML = `Nothing due for you right now. ${escapeHtml(phrase)} assigned to others — <button type="button" class="inline-switch-btn" data-switch-home-scope="all">switch to Everyone</button>.`;
            } else {
                empty.innerHTML = 'Nothing due for you right now. You can <button type="button" class="inline-switch-btn" data-switch-home-scope="all">switch to Everyone</button> anytime to see the whole household.';
            }
            empty.querySelectorAll('[data-switch-home-scope]').forEach(btn => {
                btn.addEventListener('click', () => {
                    homeScope = 'all';
                    syncScopeToggle('[data-home-scope]', homeScope);
                    loadHome();
                });
            });
        } else {
            empty.textContent = 'Nothing needs a person right now.';
        }
    }

    empty.classList.toggle('hidden', actions.length > 0);
    list.classList.toggle('hidden', actions.length === 0);

    const leftover = data.due_more || {};
    const leftoverBits = [];
    if (leftover.pet) leftoverBits.push(`${leftover.pet} more pet care`);
    if (leftover.chore) leftoverBits.push(`${leftover.chore} more chore${leftover.chore === 1 ? '' : 's'}`);
    if (leftover.buy) leftoverBits.push(`${leftover.buy} more to buy`);
    if (leftoverBits.length) {
        more.textContent = leftoverBits.join(' · ');
        more.classList.remove('hidden');
    } else {
        more.textContent = '';
        more.classList.add('hidden');
    }

    list.querySelectorAll('.home-due-done').forEach(btn => {
        btn.addEventListener('click', () => {
            completeHomeAction(btn.dataset.kind, btn.dataset.id, btn.closest('.home-due-item'));
        });
    });
    list.querySelectorAll('.home-due-open').forEach(btn => {
        btn.addEventListener('click', () => navigateTo(btn.dataset.module || 'inventory'));
    });

    const glance = data.shopping_glance || {};
    const glanceEl = document.getElementById('home-shopping-glance');
    if (glanceEl) glanceEl.textContent = glance.line || '';

    const homeView = document.getElementById('home-view');
    homeView.classList.remove('home-enter');
    void homeView.offsetWidth;
    homeView.classList.add('home-enter');
    scheduleHomeWeatherRefresh();
}

function renderHomeWeather(weather) {
    const el = document.getElementById('home-weather');
    if (!el) return;
    if (!weather) {
        el.hidden = true;
        el.textContent = '';
        return;
    }
    const location = weather.location ? ` · ${weather.location}` : '';
    if (weather.available && weather.line) {
        el.hidden = false;
        el.textContent = `${weather.line}${location}`;
        el.classList.toggle('is-stale', Boolean(weather.stale));
        return;
    }
    el.hidden = false;
    el.textContent = weather.line || weather.message || 'Weather unavailable';
    el.classList.add('is-stale');
}

function scheduleHomeWeatherRefresh() {
    if (homeWeatherTimer) {
        clearInterval(homeWeatherTimer);
        homeWeatherTimer = null;
    }
    homeWeatherTimer = setInterval(() => {
        if (currentView === 'home' && currentMember) {
            loadHome().catch(() => {});
        }
    }, HOME_WEATHER_REFRESH_MS);
}

function cadenceLabel(cadence) {
    if (cadence === 'daily') return 'Daily';
    if (cadence === 'weekly') return 'Weekly';
    return 'As needed';
}

function memberOptionsHtml(includeAnyone) {
    const anyone = includeAnyone ? '<option value="">Anyone</option>' : '';
    return anyone + householdMembers.map(m =>
        `<option value="${m.id}">${escapeHtml(m.name)}</option>`
    ).join('');
}

function syncActorSelects() {
    const assignee = document.getElementById('new-chore-assignee');
    if (assignee) {
        const current = assignee.value;
        assignee.innerHTML = memberOptionsHtml(true);
        assignee.value = current;
    }
    applyRoleUi();
}

async function loadMembers() {
    householdMembers = await api('/members');
    if (!Array.isArray(householdMembers)) householdMembers = [];
    syncActorSelects();
    const chips = document.getElementById('household-members');
    if (chips) {
        chips.innerHTML = householdMembers.map(m => `
            <span class="member-chip member-chip-${escapeHtml(m.role)}">${escapeHtml(m.name)} <small>${escapeHtml(m.role)}</small></span>
        `).join('');
    }
    renderSettingsMembers();
    renderHouseholdSetupList();
}

function renderSettingsMembers() {
    const wrap = document.getElementById('settings-members');
    if (!wrap) return;
    if (!isAdult()) {
        wrap.innerHTML = '';
        return;
    }
    wrap.innerHTML = householdMembers.map(m => `
        <div class="settings-member-row" data-member-id="${m.id}">
            <span>${escapeHtml(m.name)} <small>${escapeHtml(m.role)}</small></span>
            <input type="password" class="member-credential-input" placeholder="New PIN or password">
            <button type="button" class="btn btn-secondary btn-sm set-member-credential">Set login</button>
        </div>
    `).join('');
    wrap.querySelectorAll('.set-member-credential').forEach(btn => {
        btn.addEventListener('click', () => {
            const row = btn.closest('.settings-member-row');
            updateMemberCredential(row.dataset.memberId, row.querySelector('.member-credential-input').value);
        });
    });
}

function renderHouseholdSetupList() {
    const list = document.getElementById('household-setup-list');
    if (!list) return;
    list.innerHTML = householdMembers.map(m => `
        <span class="member-chip member-chip-${escapeHtml(m.role)}">${escapeHtml(m.name)} <small>${escapeHtml(m.role)}</small></span>
    `).join('');
}

async function createHouseholdMember(name, role, credential) {
    const result = await api('/members', {
        method: 'POST',
        body: JSON.stringify({ name, role, credential }),
    });
    if (result.error) {
        throw new Error(result.error);
    }
    householdSetupComplete = true;
    await loadMembers();
    return result;
}

async function handleAddMember(e) {
    e.preventDefault();
    try {
        await createHouseholdMember(
            document.getElementById('new-member-name').value,
            document.getElementById('new-member-role').value,
            document.getElementById('new-member-credential').value,
        );
        e.target.reset();
    } catch (err) {
        alert(err.message);
    }
}

async function handleHouseholdSetupAdd(e) {
    e.preventDefault();
    try {
        await createHouseholdMember(
            document.getElementById('setup-member-name').value,
            document.getElementById('setup-member-role').value,
            document.getElementById('setup-member-credential').value,
        );
        e.target.reset();
        document.getElementById('setup-member-role').value = 'kid';
    } catch (err) {
        alert(err.message);
    }
}

async function finishHouseholdSetup() {
    try {
        await api('/household/setup', { method: 'POST', body: JSON.stringify({}) });
        householdSetupComplete = true;
    } catch (err) {
        alert(err.message);
        return;
    }
    document.getElementById('household-setup-modal').classList.add('hidden');
    if (!stockSetupComplete && isAdult()) {
        await openStockSetupModal();
    }
}

function shouldShowHouseholdSetup() {
    return isAdult() && !householdSetupComplete;
}

function maybeShowHouseholdSetup() {
    if (!shouldShowHouseholdSetup()) return;
    document.getElementById('household-setup-modal').classList.remove('hidden');
}

async function handleChangeOwnCredential(e) {
    e.preventDefault();
    if (!currentMember) return;
    try {
        await updateMemberCredential(
            currentMember.id,
            document.getElementById('own-credential').value,
        );
        e.target.reset();
        alert('Login updated');
    } catch (err) {
        alert(err.message);
    }
}

async function updateMemberCredential(memberId, credential) {
    const result = await api(`/members/${memberId}`, {
        method: 'PATCH',
        body: JSON.stringify({ credential }),
    });
    if (result.error) {
        throw new Error(result.error);
    }
    await loadMembers();
}

function renderTaskRow(item, kind) {
    const dueClass = item.is_due ? 'task-row due' : 'task-row';
    const metaBits = [cadenceLabel(item.cadence)];
    if (kind === 'chore') {
        const isMine = currentMember
            && item.assignee_member_id !== null
            && item.assignee_member_id !== undefined
            && Number(item.assignee_member_id) === Number(currentMember.id);
        if (isMine) {
            metaBits.push('You');
        } else if (item.assignee_name) {
            metaBits.push(item.assignee_name);
        } else {
            metaBits.push('Anyone');
        }
    }
    if (kind === 'pet' && item.pet_name) metaBits.push(item.pet_name);
    if (item.last_actor_name && item.last_completed_at) {
        metaBits.push(`Last: ${item.last_actor_name}`);
    }
    const doneAttr = kind === 'chore'
        ? `data-complete-chore="${item.id}"`
        : `data-complete-pet-task="${item.id}"`;
    const removeAttr = kind === 'chore'
        ? `data-delete-chore="${item.id}"`
        : `data-delete-pet-task="${item.id}"`;
    return `
        <div class="${dueClass}">
            <div class="task-main">
                <strong>${escapeHtml(item.title)}</strong>
                <span class="task-meta">${escapeHtml(metaBits.join(' · '))}</span>
            </div>
            <div class="task-actions">
                <button type="button" class="btn btn-tonal btn-sm btn-done" ${doneAttr}>Done</button>
                <button type="button" class="btn btn-ghost-danger btn-sm btn-text" ${removeAttr}>Remove</button>
            </div>
        </div>
    `;
}

function renderChores(chores) {
    syncDefaultScopesForMember();
    syncScopeToggle('[data-chores-scope]', choresScope);

    const allChores = Array.isArray(chores) ? chores : [];
    const forMeAll = allChores.filter(isItemForCurrentMember);
    const scopedAll = choresScope === 'mine' ? forMeAll : allChores;
    const allDue = allChores.filter(c => c.is_due);
    const forMeDue = forMeAll.filter(c => c.is_due);
    const scopedDue = choresScope === 'mine' ? forMeDue : allDue;
    const otherDueCount = allDue.length - forMeDue.length;
    const otherAllCount = allChores.length - forMeAll.length;

    const mineCountEl = document.getElementById('chores-scope-mine-count');
    const allCountEl = document.getElementById('chores-scope-all-count');
    const dueCountEl = document.getElementById('chores-due-count');
    const allSectionCountEl = document.getElementById('chores-all-count');
    const dueScopeNote = document.getElementById('chores-due-scope-note');
    const allScopeNote = document.getElementById('chores-all-scope-note');

    if (mineCountEl) mineCountEl.textContent = String(forMeAll.length);
    if (allCountEl) allCountEl.textContent = String(allChores.length);
    if (dueCountEl) dueCountEl.textContent = String(scopedDue.length);
    if (allSectionCountEl) allSectionCountEl.textContent = String(scopedAll.length);

    const scopeNoteText = choresScope === 'mine' ? 'For you & anyone' : 'Whole household';
    if (dueScopeNote) dueScopeNote.textContent = scopeNoteText;
    if (allScopeNote) allScopeNote.textContent = scopeNoteText;

    const dueList = document.getElementById('chores-due-list');
    const dueEmpty = document.getElementById('chores-due-empty');
    const allList = document.getElementById('chores-all-list');
    const allEmpty = document.getElementById('chores-all-empty');

    dueList.innerHTML = scopedDue.map(c => renderTaskRow(c, 'chore')).join('');
    allList.innerHTML = scopedAll.map(c => renderTaskRow(c, 'chore')).join('');

    if (scopedDue.length === 0) {
        if (choresScope === 'mine') {
            if (otherDueCount > 0) {
                const phrase = otherDueCount === 1 ? '1 due chore is' : `${otherDueCount} due chores are`;
                dueEmpty.innerHTML = `Nothing due for you right now. ${escapeHtml(phrase)} assigned to others — <button type="button" class="inline-switch-btn" data-switch-chores-scope="all">switch to Everyone</button>.`;
            } else {
                dueEmpty.innerHTML = 'Nothing due for you right now. Switch to <button type="button" class="inline-switch-btn" data-switch-chores-scope="all">Everyone</button> anytime to check the whole household.';
            }
        } else {
            dueEmpty.textContent = 'Nothing due — daily and weekly chores are caught up.';
        }
    }

    if (scopedAll.length === 0) {
        if (choresScope === 'mine' && otherAllCount > 0) {
            const phrase = otherAllCount === 1 ? '1 chore is' : `${otherAllCount} chores are`;
            allEmpty.innerHTML = `No chores assigned to you or anyone yet. ${escapeHtml(phrase)} assigned to others — <button type="button" class="inline-switch-btn" data-switch-chores-scope="all">switch to Everyone</button>.`;
        } else {
            allEmpty.textContent = 'No chores yet. Add one above.';
        }
    }

    dueEmpty.classList.toggle('hidden', scopedDue.length > 0);
    allEmpty.classList.toggle('hidden', scopedAll.length > 0);

    [dueEmpty, allEmpty].forEach(el => {
        el.querySelectorAll('[data-switch-chores-scope]').forEach(btn => {
            btn.addEventListener('click', () => {
                choresScope = 'all';
                syncScopeToggle('[data-chores-scope]', choresScope);
                renderChores(latestChores);
            });
        });
    });

    dueList.querySelectorAll('[data-complete-chore]').forEach(btn => {
        btn.addEventListener('click', () => completeChore(btn.dataset.completeChore));
    });
    allList.querySelectorAll('[data-complete-chore]').forEach(btn => {
        btn.addEventListener('click', () => completeChore(btn.dataset.completeChore));
    });
    dueList.querySelectorAll('[data-delete-chore]').forEach(btn => {
        btn.addEventListener('click', () => deleteChore(btn.dataset.deleteChore));
    });
    allList.querySelectorAll('[data-delete-chore]').forEach(btn => {
        btn.addEventListener('click', () => deleteChore(btn.dataset.deleteChore));
    });
}

async function loadChores() {
    await loadMembers();
    const chores = await api('/chores');
    if (!Array.isArray(chores)) return;
    latestChores = chores;
    renderChores(latestChores);
}

async function handleAddChore(e) {
    e.preventDefault();
    const assignee = document.getElementById('new-chore-assignee').value;
    try {
        const result = await api('/chores', {
            method: 'POST',
            body: JSON.stringify({
                title: document.getElementById('new-chore-title').value,
                cadence: document.getElementById('new-chore-cadence').value,
                assignee_member_id: assignee ? Number(assignee) : null,
            }),
        });
        if (result.error) {
            alert(result.error);
            return;
        }
        e.target.reset();
        document.getElementById('new-chore-cadence').value = 'as_needed';
        await loadChores();
    } catch (err) {
        alert(err.message);
    }
}

async function completeChore(id) {
    try {
        const result = await api(`/chores/${id}/complete`, {
            method: 'POST',
            body: JSON.stringify({}),
        });
        if (result.error) {
            alert(result.error);
            return;
        }
        await loadChores();
    } catch (err) {
        alert(err.message);
    }
}

async function deleteChore(id) {
    if (!confirm('Remove this chore? History is kept.')) return;
    try {
        const result = await api(`/chores/${id}`, { method: 'DELETE' });
        if (result.error) {
            alert(result.error);
            return;
        }
        await loadChores();
    } catch (err) {
        alert(err.message);
    }
}

async function loadPets() {
    await loadMembers();
    const pets = await api('/pets');
    if (!Array.isArray(pets)) return;
    const list = document.getElementById('pets-list');
    const empty = document.getElementById('pets-empty');
    empty.classList.toggle('hidden', pets.length > 0);

    list.innerHTML = pets.map(pet => {
        const tasks = (pet.tasks || []).map(t => renderTaskRow({
            ...t,
            pet_name: pet.name,
        }, 'pet')).join('') || '<p class="empty-note">No care routines yet.</p>';
        return `
            <article class="pet-card">
                <div class="pet-card-header">
                    <div>
                        <div class="pet-title-row">
                            <h3>${escapeHtml(pet.name)}</h3>
                            <span class="pet-species-pill">${escapeHtml(pet.species || 'Animal')}</span>
                            ${pet.due_count ? `<span class="pet-due-pill">${pet.due_count} due</span>` : ''}
                        </div>
                    </div>
                    <button type="button" class="btn btn-ghost-danger btn-sm btn-text" data-delete-pet="${pet.id}">Remove</button>
                </div>
                <form class="form-inline household-form add-pet-task-form" data-pet-id="${pet.id}">
                    <input type="text" name="title" placeholder="Routine (feed, walk, meds…)" maxlength="200" required>
                    <select name="cadence">
                        <option value="daily" selected>Daily</option>
                        <option value="weekly">Weekly</option>
                        <option value="as_needed">As needed</option>
                    </select>
                    <button type="submit" class="btn btn-secondary">Add routine</button>
                </form>
                <div class="task-list">${tasks}</div>
            </article>
        `;
    }).join('');

    list.querySelectorAll('.add-pet-task-form').forEach(form => {
        form.addEventListener('submit', handleAddPetTask);
    });
    list.querySelectorAll('[data-complete-pet-task]').forEach(btn => {
        btn.addEventListener('click', () => completePetTask(btn.dataset.completePetTask));
    });
    list.querySelectorAll('[data-delete-pet-task]').forEach(btn => {
        btn.addEventListener('click', () => deletePetTask(btn.dataset.deletePetTask));
    });
    list.querySelectorAll('[data-delete-pet]').forEach(btn => {
        btn.addEventListener('click', () => deletePet(btn.dataset.deletePet));
    });
}

async function handleAddPet(e) {
    e.preventDefault();
    try {
        const result = await api('/pets', {
            method: 'POST',
            body: JSON.stringify({
                name: document.getElementById('new-pet-name').value,
                species: document.getElementById('new-pet-species').value,
            }),
        });
        if (result.error) {
            alert(result.error);
            return;
        }
        e.target.reset();
        await loadPets();
    } catch (err) {
        alert(err.message);
    }
}

async function handleAddPetTask(e) {
    e.preventDefault();
    const form = e.target;
    const petId = form.dataset.petId;
    try {
        const result = await api(`/pets/${petId}/tasks`, {
            method: 'POST',
            body: JSON.stringify({
                title: form.elements.title.value,
                cadence: form.elements.cadence.value,
            }),
        });
        if (result.error) {
            alert(result.error);
            return;
        }
        await loadPets();
    } catch (err) {
        alert(err.message);
    }
}

async function completePetTask(id) {
    try {
        const result = await api(`/pet-care-tasks/${id}/complete`, {
            method: 'POST',
            body: JSON.stringify({}),
        });
        if (result.error) {
            alert(result.error);
            return;
        }
        await loadPets();
    } catch (err) {
        alert(err.message);
    }
}

async function deletePetTask(id) {
    if (!confirm('Remove this care routine? History is kept.')) return;
    try {
        const result = await api(`/pet-care-tasks/${id}`, { method: 'DELETE' });
        if (result.error) {
            alert(result.error);
            return;
        }
        await loadPets();
    } catch (err) {
        alert(err.message);
    }
}

async function deletePet(id) {
    if (!confirm('Remove this animal from the household list?')) return;
    try {
        const result = await api(`/pets/${id}`, { method: 'DELETE' });
        if (result.error) {
            alert(result.error);
            return;
        }
        await loadPets();
    } catch (err) {
        alert(err.message);
    }
}

async function loadShopping() {
    const data = await api('/shopping');
    const voice = document.getElementById('shopping-voice-note');
    if (voice && data.voice_note) voice.textContent = data.voice_note;

    const statusEl = document.getElementById('shopping-ha-status');
    const ha = data.ha || {};
    statusEl.textContent = ha.message || '';
    statusEl.classList.toggle('ha-ready', !!ha.configured);
    statusEl.classList.toggle('ha-missing', !ha.configured);

    const setupNote = document.getElementById('shopping-setup-note');
    setupNote.classList.toggle('hidden', !data.needs_stock_setup);

    const items = Array.isArray(data.need_to_buy) ? data.need_to_buy : [];
    const list = document.getElementById('shopping-need-list');
    const empty = document.getElementById('shopping-need-empty');
    empty.classList.toggle('hidden', items.length > 0 || data.needs_stock_setup);
    list.innerHTML = items.map(item => {
        const qty = item.current_quantity ?? 0;
        const unit = item.unit || '';
        const min = item.min_stock_level ?? 0;
        return `
            <div class="task-row due">
                <div class="task-main">
                    <strong>${escapeHtml(item.category_icon || '')} ${escapeHtml(item.name)}</strong>
                    <span class="task-meta">${escapeHtml(String(qty))} ${escapeHtml(unit)} on hand · min ${escapeHtml(String(min))}</span>
                </div>
            </div>
        `;
    }).join('');

    const pushBtn = document.getElementById('shopping-push-btn');
    const canPush = isAdult() && !!ha.configured && items.length > 0 && !data.needs_stock_setup;
    pushBtn.disabled = !canPush;
    pushBtn.title = canPush
        ? 'Push these names to Home Assistant, which writes them to AnyList'
        : (ha.configured ? 'Nothing to push' : (ha.message || 'Home Assistant is not configured'));

    document.querySelectorAll('#shopping-view [data-view]').forEach(btn => {
        btn.onclick = () => navigateTo(btn.dataset.view);
    });
}

async function handleShoppingPush() {
    const resultEl = document.getElementById('shopping-push-result');
    const pushBtn = document.getElementById('shopping-push-btn');
    pushBtn.disabled = true;
    resultEl.classList.remove('hidden', 'error');
    resultEl.textContent = 'Pushing…';
    try {
        const result = await api('/shopping/push', { method: 'POST', body: JSON.stringify({}) });
        resultEl.textContent = result.message || result.error || 'Push finished.';
        if (result.error || result.ok === false) {
            resultEl.classList.add('error');
        }
        await loadShopping();
        resultEl.classList.remove('hidden');
    } catch (err) {
        resultEl.textContent = err.message;
        resultEl.classList.add('error');
        resultEl.classList.remove('hidden');
        pushBtn.disabled = false;
    }
}

// Data loading functions
async function loadCategories() {
    categories = await api('/categories');
    populateCategorySelects();
}

function populateCategorySelects() {
    const selects = [
        'dashboard-category-filter',
        'inventory-category-filter',
        'new-item-category',
        'edit-item-category'
    ];

    selects.forEach(id => {
        const select = document.getElementById(id);
        const isFilter = id.includes('filter');

        select.innerHTML = '';

        if (isFilter) {
            const defaultOption = document.createElement('option');
            defaultOption.value = '';
            defaultOption.textContent = 'All Categories';
            select.appendChild(defaultOption);
        }

        categories.forEach(cat => {
            const option = document.createElement('option');
            option.value = cat.id;
            option.textContent = `${cat.icon} ${cat.name}`;
            select.appendChild(option);
        });
    });
}

async function loadDashboard() {
    const stats = await api('/stats');
    stockSetupComplete = stats.stock_setup_complete !== false;
    document.getElementById('stat-needs-purchase').textContent = stats.needs_purchase;
    document.getElementById('stat-total').textContent = stats.total_items;
    document.getElementById('stat-recent').textContent = stats.recent_purchases;

    renderStockSetupBanner(!!stats.needs_stock_setup);

    const items = await api('/dashboard');
    const categoryFilter = document.getElementById('dashboard-category-filter').value;

    const filteredItems = categoryFilter
        ? items.filter(i => i.category_id == categoryFilter)
        : items;

    const needsPurchase = filteredItems.filter(i => i.needs_purchase);
    const lowStock = filteredItems.filter(i => i.low_stock);

    renderItemsGridGrouped('needs-purchase-list', needsPurchase, true);
    renderItemsGridGrouped('low-stock-list', lowStock, false);
}

function renderStockSetupBanner(needsSetup) {
    const overview = document.getElementById('inventory-tab-overview');
    let banner = document.getElementById('stock-setup-banner');

    if (!needsSetup) {
        if (banner) banner.remove();
        return;
    }

    if (!banner && overview) {
        banner = document.createElement('div');
        banner.id = 'stock-setup-banner';
        banner.className = 'stock-setup-banner';
        banner.innerHTML = `
            <p>Finish setting current stock so Need-to-Buy is based on what you actually have.</p>
            <button type="button" id="stock-setup-banner-btn" class="btn btn-primary btn-sm">Set stock now</button>
        `;
        overview.insertBefore(banner, overview.firstChild);
        document.getElementById('stock-setup-banner-btn').addEventListener('click', openStockSetupModal);
    }
}

async function loadInventory() {
    const categoryFilter = document.getElementById('inventory-category-filter').value;
    const endpoint = categoryFilter ? `/consumables?category_id=${categoryFilter}` : '/consumables';
    consumables = await api(endpoint);
    renderInventoryList();
}

async function loadPurchases() {
    consumables = await api('/consumables');
    populatePurchaseSelect();

    const purchases = await api('/purchases');
    renderPurchasesTable(purchases);
}

// Render functions
function renderItemsGrid(containerId, items, showUrgent) {
    const container = document.getElementById(containerId);

    if (items.length === 0) {
        container.innerHTML = '<div class="empty-state"><p>No items to display</p></div>';
        return;
    }

    container.innerHTML = items.map(item => {
        const urgentClass = item.needs_purchase ? 'urgent' : (item.low_stock ? 'warning' : '');
        const daysClass = (item.days_until_empty === null || item.days_until_empty <= 0) ? 'urgent' : (item.days_until_empty <= 7 ? 'warning' : '');
        const daysText = item.days_until_empty === null ? 'N/A'
            : item.days_until_empty <= 0 ? 'Empty!'
            : `${item.days_until_empty}d left`;

        return `
            <div class="item-card ${urgentClass}">
                <div class="item-header">
                    <div>
                        <div class="item-name">${escapeHtml(item.name)}</div>
                        <div class="item-category">${escapeHtml(item.category_icon)} ${escapeHtml(item.category_name)}</div>
                    </div>
                </div>
                <div class="item-stats">
                    <div>
                        <span class="item-quantity">${item.current_quantity || 0}</span>
                        <span class="item-unit">${escapeHtml(item.unit)}</span>
                    </div>
                    <span class="item-days ${daysClass}">${daysText}</span>
                </div>
                <div class="item-actions">
                    ${isAdult() ? `<button type="button" class="btn btn-tonal btn-sm btn-purchase" data-id="${item.id}" data-name="${escapeHtml(item.name)}">
                        + Purchase
                    </button>
                    <button type="button" class="btn btn-ghost btn-sm btn-edit" data-id="${item.id}">Edit</button>` : ''}
                </div>
            </div>
        `;
    }).join('');

    // Add event listeners (safer than inline onclick)
    container.querySelectorAll('.btn-purchase').forEach(btn => {
        btn.addEventListener('click', () => openQuickPurchase(parseInt(btn.dataset.id), btn.dataset.name));
    });
    container.querySelectorAll('.btn-edit').forEach(btn => {
        btn.addEventListener('click', () => openEditModal(parseInt(btn.dataset.id)));
    });
}

function renderInventoryList() {
    const container = document.getElementById('inventory-list');

    if (consumables.length === 0) {
        container.innerHTML = '<div class="empty-state"><p>No items in inventory</p></div>';
        return;
    }

    container.innerHTML = consumables.map(item => {
        const usageRate = item.custom_usage_rate || item.default_usage_rate;
        return `
            <div class="list-item">
                <div class="list-item-row">
                    <div class="list-item-name">${escapeHtml(item.name)}</div>
                    <div class="list-item-quantity">${item.current_quantity || 0} ${escapeHtml(item.unit)}</div>
                </div>
                <div class="list-item-meta">
                    <span class="list-item-category">${escapeHtml(item.category_icon)} ${escapeHtml(item.category_name)}</span>
                    <span class="list-item-usage">${usageRate}/wk</span>
                    <span class="list-item-min">Min: ${item.min_stock_level}</span>
                    <div class="list-item-actions">
                        <button type="button" class="btn btn-secondary btn-sm btn-usage" data-id="${item.id}" data-name="${escapeHtml(item.name)}" data-unit="${escapeHtml(item.unit)}">Used</button>
                        ${isAdult() ? `<button type="button" class="btn btn-ghost btn-sm btn-edit" data-id="${item.id}">Edit</button>` : ''}
                    </div>
                </div>
            </div>
        `;
    }).join('');

    container.querySelectorAll('.btn-usage').forEach(btn => {
        btn.addEventListener('click', () => openUsageModal(
            parseInt(btn.dataset.id),
            btn.dataset.name,
            btn.dataset.unit
        ));
    });
    container.querySelectorAll('.btn-edit').forEach(btn => {
        btn.addEventListener('click', () => openEditModal(parseInt(btn.dataset.id)));
    });
}

function populatePurchaseSelect() {
    const select = document.getElementById('purchase-item');
    select.innerHTML = '<option value="">Select Item</option>';

    const grouped = {};
    consumables.forEach(item => {
        if (!grouped[item.category_name]) {
            grouped[item.category_name] = [];
        }
        grouped[item.category_name].push(item);
    });

    Object.entries(grouped).forEach(([category, items]) => {
        const optgroup = document.createElement('optgroup');
        optgroup.label = category;
        items.forEach(item => {
            const option = document.createElement('option');
            option.value = item.id;
            option.textContent = `${item.name} (${item.unit})`;
            optgroup.appendChild(option);
        });
        select.appendChild(optgroup);
    });
}

function renderPurchasesTable(purchases) {
    const container = document.getElementById('purchases-list');

    if (purchases.length === 0) {
        container.innerHTML = '<div class="empty-state"><p>No purchases recorded</p></div>';
        return;
    }

    // Render both table (desktop) and cards (mobile) - CSS controls visibility
    container.innerHTML = `
        <div class="purchases-table">
            <table>
                <thead>
                    <tr>
                        <th>Date</th>
                        <th>Item</th>
                        <th>Quantity</th>
                        <th>Price</th>
                        <th>By</th>
                        <th>Action</th>
                    </tr>
                </thead>
                <tbody>
                    ${purchases.map(p => `
                        <tr>
                            <td>${escapeHtml(p.purchase_date)}</td>
                            <td>${escapeHtml(p.consumable_name)}</td>
                            <td>${p.quantity} ${escapeHtml(p.unit)}</td>
                            <td>${(p.price !== null && p.price !== undefined) ? '$' + Number(p.price).toFixed(2) : '-'}</td>
                            <td>${escapeHtml(p.actor_name || '—')}</td>
                            <td>${isAdult() ? `<button type="button" class="btn btn-ghost-danger btn-sm btn-delete" data-id="${p.id}">Delete</button>` : ''}</td>
                        </tr>
                    `).join('')}
                </tbody>
            </table>
        </div>
        <div class="purchases-cards">
            ${renderPurchasesCards(purchases)}
        </div>
    `;

    container.querySelectorAll('.btn-delete').forEach(btn => {
        btn.addEventListener('click', () => deletePurchase(parseInt(btn.dataset.id)));
    });
}

// Form handlers
async function handleNewPurchase(e) {
    e.preventDefault();

    const data = {
        consumable_type_id: parseInt(document.getElementById('purchase-item').value),
        quantity: parseFloat(document.getElementById('purchase-quantity').value),
        purchase_date: document.getElementById('purchase-date').value,
        price: document.getElementById('purchase-price').value
            ? parseFloat(document.getElementById('purchase-price').value)
            : null
    };

    await api('/purchases', {
        method: 'POST',
        body: JSON.stringify(data)
    });

    // Reset form
    document.getElementById('purchase-form').reset();
    document.getElementById('purchase-date').valueAsDate = new Date();

    await loadPurchases();
}

async function handleAddItem(e) {
    e.preventDefault();

    const data = {
        category_id: parseInt(document.getElementById('new-item-category').value),
        name: document.getElementById('new-item-name').value,
        unit: document.getElementById('new-item-unit').value,
        default_usage_rate: parseFloat(document.getElementById('new-item-usage-rate').value),
        usage_rate_period: 'week',
        min_stock_level: parseFloat(document.getElementById('new-item-min-stock').value),
        notes: document.getElementById('new-item-notes').value
    };

    await api('/consumables', {
        method: 'POST',
        body: JSON.stringify(data)
    });

    document.getElementById('add-item-form').reset();
    await loadInventory();
}

async function handleEditItem(e) {
    e.preventDefault();

    const id = document.getElementById('edit-item-id').value;

    // Update consumable type
    const typeData = {
        category_id: parseInt(document.getElementById('edit-item-category').value),
        name: document.getElementById('edit-item-name').value,
        unit: document.getElementById('edit-item-unit').value,
        default_usage_rate: parseFloat(document.getElementById('edit-item-usage-rate').value),
        usage_rate_period: 'week',
        min_stock_level: parseFloat(document.getElementById('edit-item-min-stock').value),
        notes: document.getElementById('edit-item-notes').value
    };

    await api(`/consumables/${id}`, {
        method: 'PUT',
        body: JSON.stringify(typeData)
    });

    // Update inventory
    const customRate = document.getElementById('edit-item-custom-rate').value;
    const inventoryData = {
        current_quantity: parseFloat(document.getElementById('edit-item-quantity').value),
        custom_usage_rate: customRate ? parseFloat(customRate) : null
    };

    await api(`/inventory/${id}`, {
        method: 'PUT',
        body: JSON.stringify(inventoryData)
    });

    document.getElementById('edit-modal').classList.add('hidden');
    await switchView(currentView);
}

async function handleDeleteItem() {
    const id = document.getElementById('edit-item-id').value;
    const name = document.getElementById('edit-item-name').value;

    if (confirm(`Are you sure you want to delete "${name}"? This will also delete all purchase history for this item.`)) {
        await api(`/consumables/${id}`, { method: 'DELETE' });
        document.getElementById('edit-modal').classList.add('hidden');
        await switchView(currentView);
    }
}

function openUsageModal(id, name, unit) {
    document.getElementById('usage-item-id').value = id;
    document.getElementById('usage-item-name').textContent =
        `${name}${unit ? ` (${unit})` : ''}`;
    document.getElementById('usage-quantity').value = '1';
    document.getElementById('usage-modal').classList.remove('hidden');
    document.getElementById('usage-quantity').focus();
}

async function handleUsage(e) {
    e.preventDefault();
    const id = parseInt(document.getElementById('usage-item-id').value);
    const quantity = parseFloat(document.getElementById('usage-quantity').value);

    await api('/usage', {
        method: 'POST',
        body: JSON.stringify({
            consumable_type_id: id,
            quantity
        })
    });

    document.getElementById('usage-modal').classList.add('hidden');
    await switchView(currentView);
}

async function openStockSetupModal() {
    const items = await api('/consumables');
    const list = document.getElementById('stock-setup-list');

    if (!items.length) {
        return;
    }

    const grouped = {};
    items.forEach(item => {
        if (!grouped[item.category_name]) grouped[item.category_name] = [];
        grouped[item.category_name].push(item);
    });

    list.innerHTML = Object.entries(grouped).map(([category, catItems]) => `
        <div class="stock-setup-category">
            <strong>${escapeHtml(category)}</strong>
            ${catItems.map(item => `
                <div class="stock-setup-row">
                    <span class="item-name">${escapeHtml(item.name)}</span>
                    <span class="item-unit">${escapeHtml(item.unit)}</span>
                    <input type="number"
                           min="0"
                           step="0.1"
                           data-id="${item.id}"
                           value="${item.current_quantity || 0}"
                           aria-label="Quantity for ${escapeHtml(item.name)}">
                </div>
            `).join('')}
        </div>
    `).join('');

    document.getElementById('stock-setup-modal').classList.remove('hidden');
}

function collectStockSetupItems() {
    return Array.from(document.querySelectorAll('#stock-setup-list input[data-id]')).map(input => ({
        consumable_type_id: parseInt(input.dataset.id),
        current_quantity: parseFloat(input.value) || 0
    }));
}

async function saveStockSetup() {
    const items = collectStockSetupItems();
    await api('/setup/stock', {
        method: 'POST',
        body: JSON.stringify({ items })
    });
    stockSetupComplete = true;
    document.getElementById('stock-setup-modal').classList.add('hidden');
    await loadDashboard();
}

async function markAllStockEmpty() {
    if (!confirm('Mark every item as empty (quantity 0) and finish setup? Need-to-Buy will then show all low items.')) {
        return;
    }
    await api('/setup/stock', {
        method: 'POST',
        body: JSON.stringify({ items: [] })
    });
    stockSetupComplete = true;
    document.getElementById('stock-setup-modal').classList.add('hidden');
    await loadDashboard();
}

async function handleQuickPurchase(e) {
    e.preventDefault();

    const data = {
        consumable_type_id: parseInt(document.getElementById('quick-purchase-item-id').value),
        quantity: parseFloat(document.getElementById('quick-purchase-quantity').value),
        purchase_date: new Date().toISOString().split('T')[0]
    };

    await api('/purchases', {
        method: 'POST',
        body: JSON.stringify(data)
    });

    document.getElementById('quick-purchase-modal').classList.add('hidden');
    await switchView(currentView);
}

// Modal functions
async function openEditModal(id) {
    const items = await api('/consumables');
    const item = items.find(i => i.id === id);

    if (!item) return;

    document.getElementById('edit-item-id').value = item.id;
    document.getElementById('edit-item-category').value = item.category_id;
    document.getElementById('edit-item-name').value = item.name;
    document.getElementById('edit-item-unit').value = item.unit;
    document.getElementById('edit-item-usage-rate').value = item.default_usage_rate;
    document.getElementById('edit-item-custom-rate').value = item.custom_usage_rate || '';
    document.getElementById('edit-item-quantity').value = item.current_quantity || 0;
    document.getElementById('edit-item-min-stock').value = item.min_stock_level;
    document.getElementById('edit-item-notes').value = item.notes || '';

    document.getElementById('edit-modal').classList.remove('hidden');
}

function openQuickPurchase(id, name) {
    document.getElementById('quick-purchase-item-id').value = id;
    document.getElementById('quick-purchase-item-name').textContent = name;
    document.getElementById('quick-purchase-quantity').value = '';
    document.getElementById('quick-purchase-modal').classList.remove('hidden');
    document.getElementById('quick-purchase-quantity').focus();
}

async function deletePurchase(id) {
    if (confirm('Are you sure you want to delete this purchase? This will also update the inventory.')) {
        await api(`/purchases/${id}`, { method: 'DELETE' });
        await loadPurchases();
    }
}

// Settings modal functions
function openSettingsModal() {
    applyRoleUi();
    renderSettingsMembers();
    loadWeatherSettings();
    loadHaSettings();
    document.getElementById('settings-modal').classList.remove('hidden');
}

async function loadWeatherSettings() {
    if (!isAdult()) return;
    const status = document.getElementById('weather-location-status');
    try {
        const data = await api('/settings/weather');
        if (data.error) throw new Error(data.error);
        document.getElementById('weather-label').value = data.label || '';
        document.getElementById('weather-latitude').value = data.latitude;
        document.getElementById('weather-longitude').value = data.longitude;
        if (status) {
            status.hidden = true;
            status.textContent = '';
        }
    } catch (err) {
        if (status) {
            status.hidden = false;
            status.textContent = err.message || 'Could not load weather location';
        }
    }
}

async function saveWeatherLocation(event) {
    event.preventDefault();
    const status = document.getElementById('weather-location-status');
    try {
        const data = await api('/settings/weather', {
            method: 'PUT',
            body: JSON.stringify({
                label: document.getElementById('weather-label').value,
                latitude: document.getElementById('weather-latitude').value,
                longitude: document.getElementById('weather-longitude').value,
            }),
        });
        if (data.error) throw new Error(data.error);
        if (status) {
            status.hidden = false;
            status.textContent = 'Weather location saved.';
        }
        if (currentView === 'home') await loadHome();
    } catch (err) {
        if (status) {
            status.hidden = false;
            status.textContent = err.message || 'Could not save weather location';
        }
    }
}

async function loadHaSettings() {
    const status = document.getElementById('settings-ha-status');
    if (!status) return;
    try {
        const data = await api('/settings/ha');
        status.textContent = data.message || (data.connected ? 'Connected' : 'Not connected');
        status.classList.toggle('ha-ready', !!data.connected);
        status.classList.toggle('ha-missing', !data.connected);
    } catch (err) {
        status.textContent = err.message || 'Could not check Home Assistant';
        status.classList.remove('ha-ready');
        status.classList.add('ha-missing');
    }
}

async function downloadBackup() {
    try {
        const response = await fetch('/api/backup/download', { credentials: 'include' });

        if (response.status === 401) {
            showLogin();
            return;
        }

        if (!response.ok) {
            const error = await response.json();
            alert('Download failed: ' + (error.error || 'Unknown error'));
            return;
        }

        const blob = await response.blob();
        const url = window.URL.createObjectURL(blob);
        const a = document.createElement('a');
        a.href = url;
        a.download = `inventory_backup_${new Date().toISOString().slice(0, 10)}.db`;
        document.body.appendChild(a);
        a.click();
        document.body.removeChild(a);
        window.URL.revokeObjectURL(url);
    } catch (err) {
        alert('Download failed: ' + err.message);
    }
}

function triggerRestoreUpload() {
    if (confirm('Warning: This will replace ALL current data with the backup file. This cannot be undone. Continue?')) {
        document.getElementById('restore-file-input').click();
    }
}

async function handleRestoreUpload(e) {
    const file = e.target.files[0];
    if (!file) return;

    const formData = new FormData();
    formData.append('file', file);

    try {
        const response = await fetch('/api/backup/upload', {
            method: 'POST',
            credentials: 'include',
            body: formData
        });

        if (response.status === 401) {
            showLogin();
            return;
        }

        const result = await response.json();

        if (result.success) {
            alert(
                (result.message || 'Database restored successfully.') +
                '\n\nThe page will reload. If you run Docker Compose, also run: docker compose restart'
            );
            window.location.reload();
        } else {
            alert('Restore failed: ' + (result.error || 'Unknown error'));
        }
    } catch (err) {
        alert('Restore failed: ' + err.message);
    }

    // Reset file input
    e.target.value = '';
}

// FAB - Open purchase selector
async function openFabPurchase() {
    // Make sure we have items loaded
    if (consumables.length === 0) {
        consumables = await api('/consumables');
    }

    if (consumables.length === 0) {
        alert('No items available. Add items first in Inventory → Stock.');
        return;
    }

    navigateTo('inventory', 'purchases');
    // Focus on the item select
    setTimeout(() => {
        document.getElementById('purchase-item').focus();
    }, 100);
}

// Render purchases as cards (for mobile)
function renderPurchasesCards(purchases) {
    return purchases.map(p => `
        <div class="purchase-card">
            <div class="purchase-card-header">
                <span class="purchase-card-item">${escapeHtml(p.consumable_name)}</span>
                <span class="purchase-card-date">${escapeHtml(p.purchase_date)}</span>
            </div>
            <div class="purchase-card-details">
                <span class="purchase-card-quantity">${p.quantity} ${escapeHtml(p.unit)}</span>
                <span class="purchase-card-price">${(p.price !== null && p.price !== undefined) ? '$' + Number(p.price).toFixed(2) : ''}</span>
                <span class="purchase-card-actor">${escapeHtml(p.actor_name || '')}</span>
                ${isAdult() ? `<button type="button" class="btn btn-ghost-danger btn-sm btn-delete" data-id="${p.id}">Delete</button>` : ''}
            </div>
        </div>
    `).join('');
}

// Group items by category
function groupItemsByCategory(items) {
    const grouped = {};
    items.forEach(item => {
        const key = item.category_id;
        if (!grouped[key]) {
            grouped[key] = {
                id: item.category_id,
                name: item.category_name,
                icon: item.category_icon,
                items: []
            };
        }
        grouped[key].items.push(item);
    });
    return Object.values(grouped);
}

// Toggle category collapse state
function toggleCategory(categoryId, containerId) {
    const key = `${containerId}-${categoryId}`;
    collapsedCategories[key] = !collapsedCategories[key];
    localStorage.setItem('collapsedCategories', JSON.stringify(collapsedCategories));

    const header = document.querySelector(`[data-category-id="${categoryId}"][data-container="${containerId}"]`);
    const content = document.getElementById(`category-content-${containerId}-${categoryId}`);

    if (header && content) {
        if (collapsedCategories[key]) {
            header.classList.add('collapsed');
            content.classList.add('collapsed');
        } else {
            header.classList.remove('collapsed');
            content.classList.remove('collapsed');
            // Reset max-height for smooth animation
            content.style.maxHeight = content.scrollHeight + 'px';
        }
    }
}

// Check if mobile viewport
function isMobileView() {
    return window.innerWidth <= 768;
}

// Render items grid with category grouping (mobile) or flat (desktop)
function renderItemsGridGrouped(containerId, items, showUrgent) {
    const container = document.getElementById(containerId);

    if (items.length === 0) {
        container.innerHTML = '<div class="empty-state"><p>No items to display</p></div>';
        return;
    }

    // On mobile, group by category
    if (isMobileView()) {
        const grouped = groupItemsByCategory(items);

        container.innerHTML = grouped.map(group => {
            const key = `${containerId}-${group.id}`;
            const isCollapsed = collapsedCategories[key];
            const collapsedClass = isCollapsed ? 'collapsed' : '';

            return `
                <div class="category-group">
                    <div class="category-header ${collapsedClass}"
                         data-category-id="${group.id}"
                         data-container="${containerId}">
                        <span class="toggle-icon">▼</span>
                        <span class="category-title">${escapeHtml(group.icon)} ${escapeHtml(group.name)}</span>
                        <span class="category-count">${group.items.length}</span>
                    </div>
                    <div id="category-content-${containerId}-${group.id}"
                         class="category-content ${collapsedClass}"
                         style="${!isCollapsed ? 'max-height: 2000px;' : ''}">
                        <div class="items-grid">
                            ${renderItemCards(group.items, showUrgent)}
                        </div>
                    </div>
                </div>
            `;
        }).join('');

        // Add collapse toggle listeners
        container.querySelectorAll('.category-header').forEach(header => {
            header.addEventListener('click', () => {
                toggleCategory(header.dataset.categoryId, header.dataset.container);
            });
        });
    } else {
        // Desktop: render cards directly (container already has items-grid class)
        container.innerHTML = renderItemCards(items, showUrgent);
    }

    // Add event listeners for buttons
    container.querySelectorAll('.btn-purchase').forEach(btn => {
        btn.addEventListener('click', () => openQuickPurchase(parseInt(btn.dataset.id), btn.dataset.name));
    });
    container.querySelectorAll('.btn-usage').forEach(btn => {
        btn.addEventListener('click', () => openUsageModal(
            parseInt(btn.dataset.id),
            btn.dataset.name,
            btn.dataset.unit
        ));
    });
    container.querySelectorAll('.btn-edit').forEach(btn => {
        btn.addEventListener('click', () => openEditModal(parseInt(btn.dataset.id)));
    });
}

// Render individual item cards HTML
function renderItemCards(items, showUrgent) {
    return items.map(item => {
        const urgentClass = item.needs_purchase ? 'urgent' : (item.low_stock ? 'warning' : '');
        const daysClass = (item.days_until_empty === null || item.days_until_empty <= 0) ? 'urgent' : (item.days_until_empty <= 7 ? 'warning' : '');
        const daysText = item.days_until_empty === null ? 'N/A'
            : item.days_until_empty <= 0 ? 'Empty!'
            : `${item.days_until_empty}d left`;

        return `
            <div class="item-card ${urgentClass}">
                <div class="item-header">
                    <div>
                        <div class="item-name">${escapeHtml(item.name)}</div>
                        <div class="item-category">${escapeHtml(item.category_icon)} ${escapeHtml(item.category_name)}</div>
                    </div>
                </div>
                <div class="item-stats">
                    <div>
                        <span class="item-quantity">${item.current_quantity || 0}</span>
                        <span class="item-unit">${escapeHtml(item.unit)}</span>
                    </div>
                    <span class="item-days ${daysClass}">${daysText}</span>
                </div>
                <div class="item-actions">
                    <button type="button" class="btn btn-secondary btn-sm btn-usage" data-id="${item.id}" data-name="${escapeHtml(item.name)}" data-unit="${escapeHtml(item.unit)}">
                        Used
                    </button>
                    ${isAdult() ? `<button type="button" class="btn btn-tonal btn-sm btn-purchase" data-id="${item.id}" data-name="${escapeHtml(item.name)}">
                        + Purchase
                    </button>
                    <button type="button" class="btn btn-ghost btn-sm btn-edit" data-id="${item.id}">Edit</button>` : ''}
                </div>
            </div>
        `;
    }).join('');
}

// Easter egg - floating hearts animation
function triggerHeartsAnimation() {
    const container = document.getElementById('hearts-container');
    const heartColors = ['#ff6b6b', '#ee5a5a', '#ff8787', '#f06595', '#e64980', '#ff85a1'];
    const heartSymbols = ['♥', '❤', '💕', '💗', '💖'];

    // Close the settings modal
    document.getElementById('settings-modal').classList.add('hidden');

    // Create multiple hearts
    for (let i = 0; i < 30; i++) {
        setTimeout(() => {
            const heart = document.createElement('span');
            heart.className = 'floating-heart';
            heart.textContent = heartSymbols[Math.floor(Math.random() * heartSymbols.length)];
            heart.style.left = Math.random() * 100 + 'vw';
            heart.style.bottom = '-20px';
            heart.style.color = heartColors[Math.floor(Math.random() * heartColors.length)];
            heart.style.fontSize = (1 + Math.random() * 1.5) + 'rem';
            heart.style.animationDuration = (3 + Math.random() * 2) + 's';

            container.appendChild(heart);

            // Remove heart after animation
            setTimeout(() => heart.remove(), 5000);
        }, i * 100);
    }
}
