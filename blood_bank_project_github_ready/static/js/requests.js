// ─── Filter requests ──────────────────────────────────────────────────────────
function filterRequests() {
    const q = document.getElementById('searchInput').value.toLowerCase();
    const status = document.getElementById('statusFilter').value.toLowerCase();
    document.querySelectorAll('#requestsBody tr[data-name]').forEach(row => {
        const name = row.dataset.name || '';
        const hospital = row.dataset.hospital || '';
        const rowStatus = row.dataset.status || '';
        const matchQ = name.includes(q) || hospital.includes(q);
        const matchS = !status || rowStatus === status;
        row.style.display = (matchQ && matchS) ? '' : 'none';
    });
}

// ─── Submit new request ───────────────────────────────────────────────────────
async function submitRequest() {
    const data = {
        patient_name: document.getElementById('reqPatient').value.trim(),
        blood_group: document.getElementById('reqBlood').value,
        units_required: parseInt(document.getElementById('reqUnits').value),
        hospital_name: document.getElementById('reqHospital').value.trim(),
        contact_number: document.getElementById('reqContact').value.trim(),
        urgency: document.getElementById('reqUrgency').value
    };

    if (!data.patient_name || !data.blood_group || !data.units_required || !data.hospital_name || !data.contact_number) {
        showToast('Please fill in all required fields.', true);
        return;
    }

    try {
        const res = await apiFetch('/api/requests', 'POST', data);
        if (res.success) {
            showToast(res.message);
            closeModal('addRequestModal');
            setTimeout(() => location.reload(), 800);
        } else {
            showToast(res.message, true);
        }
    } catch (e) {
        showToast('An error occurred.', true);
    }
}

// ─── Update request status ────────────────────────────────────────────────────
async function updateStatus(id, status) {
    try {
        const res = await apiFetch(`/api/requests/${id}/status`, 'PUT', { status });
        if (res.success) {
            showToast(`Status updated to "${status}"`);
        } else {
            showToast(res.message, true);
        }
    } catch (e) {
        showToast('Failed to update status.', true);
    }
}

// ─── Delete request ───────────────────────────────────────────────────────────
async function deleteRequest(id) {
    if (!confirm('Delete this blood request?')) return;
    try {
        const res = await apiFetch(`/api/requests/${id}`, 'DELETE');
        if (res.success) {
            showToast(res.message);
            setTimeout(() => location.reload(), 800);
        } else {
            showToast(res.message, true);
        }
    } catch (e) {
        showToast('An error occurred.', true);
    }
}

// ─── Find matching donors + send alert ────────────────────────────────────────
let currentMatchId = null;

function esc(t) {
    const d = document.createElement('div');
    d.textContent = t == null ? '' : t;
    return d.innerHTML;
}

async function findDonors(id) {
    const row = document.querySelector(`#requestsBody tr[data-id="${id}"]`);
    const r = row.dataset;
    currentMatchId = id;
    document.getElementById('matchTitle').textContent = `${r.track || '#' + id} (${r.group}, ${r.units} unit${r.units == 1 ? '' : 's'})`;
    const body = document.getElementById('matchBody');
    body.innerHTML = '<tr><td colspan="4" class="empty-row">Searching...</td></tr>';
    openModal('matchModal');
    try {
        const m = await apiFetch(`/api/requests/${id}/matches`);
        const st = document.getElementById('matchStock');
        st.className = 'elig-alert ' + (m.stock_sufficient ? 'elig-alert-yes' : 'elig-alert-no');
        st.innerHTML = m.stock_sufficient
            ? `<i class="fas fa-check-circle"></i> Stock available: ${m.stock_units} unit(s) of ${esc(r.group)} (need ${m.units_required}).`
            : `<i class="fas fa-exclamation-triangle"></i> Only ${m.stock_units} unit(s) of ${esc(r.group)} in stock (need ${m.units_required}). Contact donors below.`;
        if (!m.donors.length) {
            body.innerHTML = '<tr><td colspan="4" class="empty-row">No eligible, available donors for this blood group.</td></tr>';
            return;
        }
        const msg = `URGENT: ${r.units} unit(s) of ${r.group} blood needed at ${r.hosp}. Contact: ${r.contact}. Request ID: ${r.track}. If you can donate, please call or reply. - Rakta Setu`;
        body.innerHTML = m.donors.map(d => {
            const digits = String(d.phone || '').replace(/\D/g, '').slice(-10);
            return `<tr>
                <td><strong>${esc(d.name)}</strong> <span class="blood-badge">${esc(d.blood_group)}</span></td>
                <td>${esc(d.phone)}</td>
                <td>${esc(d.last_donation || 'Never')}</td>
                <td><div class="action-btns">
                    <a class="btn btn-secondary btn-sm" href="tel:${digits}"><i class="fas fa-phone"></i> Call</a>
                    <a class="btn btn-primary btn-sm" target="_blank" rel="noopener"
                       href="https://wa.me/91${digits}?text=${encodeURIComponent(msg)}"><i class="fab fa-whatsapp"></i> WhatsApp</a>
                </div></td></tr>`;
        }).join('');
    } catch (e) {
        body.innerHTML = '<tr><td colspan="4" class="empty-row">Could not load matches.</td></tr>';
    }
}

async function markMatched() {
    if (!currentMatchId) return;
    await updateStatus(currentMatchId, 'Matched');
    closeModal('matchModal');
    setTimeout(() => location.reload(), 600);
}
