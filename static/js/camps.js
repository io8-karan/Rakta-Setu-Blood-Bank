function reloadSoon() { setTimeout(() => location.reload(), 800); }
function escHtml(t) { const d = document.createElement('div'); d.textContent = t == null ? '' : t; return d.innerHTML; }

async function saveCamp() {
    const data = {
        title: document.getElementById('campTitle').value.trim(),
        camp_date: document.getElementById('campDate').value,
        venue: document.getElementById('campVenue').value.trim(),
        organizer: document.getElementById('campOrganizer').value.trim(),
        contact: document.getElementById('campContact').value.trim(),
        target_units: parseInt(document.getElementById('campTarget').value) || 0
    };
    if (!data.title || !data.camp_date || !data.venue) { showToast('Title, date and venue are required.', true); return; }
    try {
        const res = await apiFetch('/api/camps', 'POST', data);
        showToast(res.message, !res.success);
        if (res.success) { closeModal('addCampModal'); reloadSoon(); }
    } catch (e) { showToast('An error occurred.', true); }
}

function openRegister(id, title) {
    document.getElementById('registerCampId').value = id;
    document.getElementById('registerTitle').textContent = title;
    document.getElementById('registerDonor').value = '';
    openModal('registerModal');
}

async function registerDonor() {
    const campId = document.getElementById('registerCampId').value;
    const donorId = document.getElementById('registerDonor').value;
    if (!donorId) { showToast('Please select a donor.', true); return; }
    try {
        const res = await apiFetch(`/api/camps/${campId}/register`, 'POST', { donor_id: parseInt(donorId) });
        showToast(res.message, !res.success);
        if (res.success) { closeModal('registerModal'); reloadSoon(); }
    } catch (e) { showToast('An error occurred.', true); }
}

let activeCampId = null;
async function openRegistrations(id, title, status) {
    activeCampId = id;
    document.getElementById('regsTitle').textContent = title;
    const list = document.getElementById('regsList');
    const canComplete = CAN_MANAGE && status === 'Upcoming';
    const btn = document.getElementById('completeBtn');
    if (btn) btn.style.display = canComplete ? '' : 'none';
    document.getElementById('regsHint').textContent = canComplete
        ? 'Tick the donors who actually donated. Each ticked donor adds 1 unit to stock (with a new batch).'
        : '';
    list.innerHTML = 'Loading...';
    openModal('regsModal');
    try {
        const regs = await apiFetch(`/api/camps/${id}/registrations`);
        if (!regs.length) { list.innerHTML = '<div class="empty-row">No donors registered yet.</div>'; return; }
        list.innerHTML = regs.map(r => `
            <label class="reg-row">
                ${canComplete ? `<input type="checkbox" class="reg-check" value="${r.id}" checked>` : ''}
                <strong>${escHtml(r.donor_name)}</strong>
                <span class="blood-badge">${escHtml(r.blood_group)}</span>
            </label>`).join('');
    } catch (e) { list.innerHTML = 'Could not load registrants.'; }
}

async function completeCamp() {
    const attended = [...document.querySelectorAll('.reg-check:checked')].map(x => parseInt(x.value));
    if (!confirm(`Complete this camp with ${attended.length} donor(s)? This adds blood to stock and cannot be undone.`)) return;
    try {
        const res = await apiFetch(`/api/camps/${activeCampId}/complete`, 'POST', { attended });
        showToast(res.message, !res.success);
        if (res.success) { closeModal('regsModal'); reloadSoon(); }
    } catch (e) { showToast('An error occurred.', true); }
}

async function cancelCamp(id) {
    if (!confirm('Cancel this camp?')) return;
    const res = await apiFetch(`/api/camps/${id}/cancel`, 'PUT');
    showToast(res.message, !res.success);
    if (res.success) reloadSoon();
}

async function deleteCamp(id) {
    if (!confirm('Delete this camp and its registrations? (Blood already added to stock stays.)')) return;
    const res = await apiFetch(`/api/camps/${id}`, 'DELETE');
    showToast(res.message, !res.success);
    if (res.success) reloadSoon();
}
