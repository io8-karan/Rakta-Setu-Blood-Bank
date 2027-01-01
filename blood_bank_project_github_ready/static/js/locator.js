// ─── Blood Bank Locator ───────────────────────────────────────────────────────
let map, userPos = null, userMarker = null, banks = [], markers = {};
let googlePlaces = [], googleMarkers = [];
let pickMode = null;          // 'user' | 'bank' | null
let pickReturnToModal = false;

const dropIcon = (cls, label) => L.divIcon({
    className: '',
    html: `<div class="bank-pin ${cls}"><span>${label}</span></div>`,
    iconSize: [30, 38], iconAnchor: [15, 36], popupAnchor: [0, -32]
});

function esc(v) {
    return String(v ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
}

window.addEventListener('DOMContentLoaded', () => {
    map = L.map('map').setView([30.9, 75.6], 7);
    L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {
        maxZoom: 19,
        attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors'
    }).addTo(map);
    map.on('click', onMapClick);
    loadBanks(true);
});

async function loadBanks(fit = false) {
    const url = userPos ? `/api/blood-banks?lat=${userPos.lat}&lng=${userPos.lng}` : '/api/blood-banks';
    try {
        banks = await apiFetch(url);
    } catch (e) {
        document.getElementById('bankList').innerHTML = '<div class="empty-row">Could not load blood banks.</div>';
        return;
    }
    renderBanks();
    if (fit) fitView();
}

function renderBanks() {
    Object.values(markers).forEach(m => map.removeLayer(m));
    markers = {};
    const list = document.getElementById('bankList');
    if (!banks.length) {
        list.innerHTML = '<div class="empty-row">No blood banks added yet.</div>';
        return;
    }
    document.getElementById('seedNote').style.display = banks.some(b => b.source === 'seed') ? 'block' : 'none';

    list.innerHTML = (userPos ? '<div class="list-head">Nearest to your location</div>' : '') + banks.map((b, i) => {
        const near = userPos && i < 3;
        return `
        <div class="bank-item ${near ? 'bank-near' : ''}" onclick="focusBank(${b.id})">
            <div class="bank-item-top">
                <strong>${near ? `<span class="rank">${i + 1}</span>` : ''}${esc(b.name)}</strong>
                ${b.distance_km !== undefined ? `<span class="dist">${b.distance_km} km</span>` : ''}
            </div>
            <div class="bank-meta"><i class="fas fa-map-marker-alt"></i> ${esc(b.address || '—')}${b.city ? ', ' + esc(b.city) : ''}</div>
            ${b.phone ? `<div class="bank-meta"><i class="fas fa-phone"></i> <a href="tel:${esc(b.phone)}" onclick="event.stopPropagation()">${esc(b.phone)}</a></div>` : ''}
            <div class="bank-links">
                <a href="https://www.google.com/maps/dir/?api=1&destination=${b.latitude},${b.longitude}" target="_blank" rel="noopener" onclick="event.stopPropagation()"><i class="fas fa-route"></i> Directions</a>
                ${b.source === 'seed' ? '<span class="status-badge status-pending">Sample</span>' : ''}
                ${LOCATOR.canManage ? `<button class="btn-icon" title="Edit" onclick="event.stopPropagation(); openBankModal(${b.id})"><i class="fas fa-pen"></i></button>` : ''}
                ${LOCATOR.isAdmin ? `<button class="btn-icon btn-delete" title="Delete" onclick="event.stopPropagation(); deleteBank(${b.id})"><i class="fas fa-trash"></i></button>` : ''}
            </div>
        </div>`;
    }).join('');

    renderGoogle();
    banks.forEach((b, i) => {
        const near = userPos && i < 3;
        const m = L.marker([b.latitude, b.longitude], { icon: dropIcon(near ? 'near' : '', near ? i + 1 : '') }).addTo(map);
        m.bindPopup(`<b>${esc(b.name)}</b><br>${esc(b.address || '')}${b.city ? ', ' + esc(b.city) : ''}` +
            (b.distance_km !== undefined ? `<br>${b.distance_km} km away` : '') +
            `<br><a href="https://www.google.com/maps/dir/?api=1&destination=${b.latitude},${b.longitude}" target="_blank" rel="noopener">Get directions</a>`);
        markers[b.id] = m;
    });
}

function fitView() {
    const pts = [];
    if (userPos) {
        pts.push([userPos.lat, userPos.lng]);
        banks.slice(0, 3).forEach(b => pts.push([b.latitude, b.longitude]));
    } else {
        banks.forEach(b => pts.push([b.latitude, b.longitude]));
    }
    if (pts.length > 1) map.fitBounds(pts, { padding: [40, 40], maxZoom: 13 });
    else if (pts.length === 1) map.setView(pts[0], 13);
}

function focusBank(id) {
    const b = banks.find(x => x.id === id);
    if (!b) return;
    map.flyTo([b.latitude, b.longitude], 15);
    markers[id].openPopup();
}

// ─── User location ────────────────────────────────────────────────────────────
function setUserPos(lat, lng) {
    userPos = { lat, lng };
    if (userMarker) map.removeLayer(userMarker);
    userMarker = L.circleMarker([lat, lng], { radius: 9, color: '#fff', weight: 3, fillColor: '#3498DB', fillOpacity: 1 })
        .addTo(map).bindPopup('You are here');
    loadBanks(true);
}

function useMyLocation() {
    if (!navigator.geolocation) { showToast('Geolocation is not supported by this browser.', true); return; }
    showToast('Getting your location...');
    navigator.geolocation.getCurrentPosition(
        pos => setUserPos(pos.coords.latitude, pos.coords.longitude),
        () => showToast('Could not get your location. Use "Pick on map" instead.', true),
        { enableHighAccuracy: true, timeout: 10000 }
    );
}

// ─── Pick a point on the map ──────────────────────────────────────────────────
function startPick(mode) {
    pickMode = mode;
    pickReturnToModal = mode === 'bank';
    if (pickReturnToModal) closeModal('bankModal');
    document.getElementById('pickText').textContent =
        mode === 'user' ? 'Click on the map to set your location' : 'Click on the map to set the blood bank location';
    document.getElementById('pickBanner').style.display = 'flex';
    map.getContainer().style.cursor = 'crosshair';
}

function cancelPick() {
    endPick();
    if (pickReturnToModal) openModal('bankModal');
    pickReturnToModal = false;
}

function endPick() {
    pickMode = null;
    document.getElementById('pickBanner').style.display = 'none';
    map.getContainer().style.cursor = '';
}

function onMapClick(e) {
    if (!pickMode) return;
    const { lat, lng } = e.latlng;
    const mode = pickMode;
    endPick();
    if (mode === 'user') {
        setUserPos(lat, lng);
    } else {
        document.getElementById('bankLat').value = lat.toFixed(6);
        document.getElementById('bankLng').value = lng.toFixed(6);
        pickReturnToModal = false;
        openModal('bankModal');
    }
}

// ─── Add / edit / delete (admin & doctor) ─────────────────────────────────────
function openBankModal(id) {
    const b = id ? banks.find(x => x.id === id) : null;
    document.getElementById('bankModalTitle').textContent = b ? 'Edit Blood Bank' : 'Add Blood Bank';
    document.getElementById('bankId').value = b ? b.id : '';
    document.getElementById('bankName').value = b ? b.name : '';
    document.getElementById('bankCity').value = b ? (b.city || '') : '';
    document.getElementById('bankPhone').value = b ? (b.phone || '') : '';
    document.getElementById('bankAddress').value = b ? (b.address || '') : '';
    document.getElementById('bankLat').value = b ? b.latitude : '';
    document.getElementById('bankLng').value = b ? b.longitude : '';
    openModal('bankModal');
}

async function saveBank() {
    const id = document.getElementById('bankId').value;
    const data = {
        name: document.getElementById('bankName').value.trim(),
        city: document.getElementById('bankCity').value.trim(),
        phone: document.getElementById('bankPhone').value.trim(),
        address: document.getElementById('bankAddress').value.trim(),
        latitude: document.getElementById('bankLat').value,
        longitude: document.getElementById('bankLng').value
    };
    if (!data.name || data.latitude === '' || data.longitude === '') {
        showToast('Name and location (lat/lng) are required.', true);
        return;
    }
    try {
        const res = await apiFetch(id ? `/api/blood-banks/${id}` : '/api/blood-banks', id ? 'PUT' : 'POST', data);
        showToast(res.message, !res.success);
        if (res.success) { closeModal('bankModal'); loadBanks(!userPos); }
    } catch (e) {
        showToast('An error occurred.', true);
    }
}

async function deleteBank(id) {
    if (!confirm('Delete this blood bank?')) return;
    try {
        const res = await apiFetch(`/api/blood-banks/${id}`, 'DELETE');
        showToast(res.message, !res.success);
        if (res.success) loadBanks();
    } catch (e) {
        showToast('An error occurred.', true);
    }
}

// ─── Google Places (optional, live nearby search) ─────────────────────────────
async function loadGoogleNearby() {
    if (!userPos) { showToast('First click "Use my location" or "Pick on map".', true); return; }
    showToast('Searching Google...');
    try {
        const res = await apiFetch(`/api/google-nearby?lat=${userPos.lat}&lng=${userPos.lng}`);
        if (!res.success) { showToast(res.message, true); return; }
        googlePlaces = res.places;
        if (!googlePlaces.length) showToast('Google found no blood banks nearby.', true);
        renderBanks();
    } catch (e) {
        showToast('Google search failed.', true);
    }
}

function renderGoogle() {
    googleMarkers.forEach(m => map.removeLayer(m));
    googleMarkers = [];
    document.getElementById('googleSection')?.remove();
    if (!googlePlaces.length) return;
    const html = '<div id="googleSection"><div class="list-head">Live from Google (call to confirm stock)</div>' +
        googlePlaces.map((g, i) => `
        <div class="bank-item" onclick="focusGoogle(${i})">
            <div class="bank-item-top"><strong>${esc(g.name)}</strong><span class="dist">${g.distance_km} km</span></div>
            <div class="bank-meta"><i class="fas fa-map-marker-alt"></i> ${esc(g.address)}</div>
            ${g.phone ? `<div class="bank-meta"><i class="fas fa-phone"></i> <a href="tel:${esc(g.phone)}" onclick="event.stopPropagation()">${esc(g.phone)}</a></div>` : ''}
            <div class="bank-links"><a href="https://www.google.com/maps/dir/?api=1&destination=${g.latitude},${g.longitude}" target="_blank" rel="noopener" onclick="event.stopPropagation()"><i class="fas fa-route"></i> Directions</a>
            <span class="status-badge status-fulfilled">Google</span></div>
        </div>`).join('') + '</div>';
    document.getElementById('bankList').insertAdjacentHTML('beforeend', html);
    googlePlaces.forEach(g => {
        const m = L.marker([g.latitude, g.longitude], { icon: dropIcon('google', '') }).addTo(map);
        m.bindPopup(`<b>${esc(g.name)}</b><br>${esc(g.address)}<br>${g.distance_km} km away`);
        googleMarkers.push(m);
    });
}

function focusGoogle(i) {
    const g = googlePlaces[i];
    map.flyTo([g.latitude, g.longitude], 15);
    googleMarkers[i].openPopup();
}
