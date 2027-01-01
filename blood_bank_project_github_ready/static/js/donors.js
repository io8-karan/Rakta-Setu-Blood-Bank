// ─── Filter donors table ──────────────────────────────────────────────────────
function filterDonors() {
    const q = document.getElementById('searchInput').value.toLowerCase();
    const bg = document.getElementById('bloodFilter').value;
    const el = document.getElementById('eligFilter').value;
    document.querySelectorAll('#donorsBody tr[data-name]').forEach(row => {
        const name = row.dataset.name || '';
        const blood = row.dataset.blood || '';
        const matchQ = name.includes(q);
        const matchBG = !bg || blood === bg;
        const matchEL = !el || row.dataset.elig === el;
        row.style.display = (matchQ && matchBG && matchEL) ? '' : 'none';
    });
}

// ─── Save donor (add or update) ───────────────────────────────────────────────
async function saveDonor() {
    const id = document.getElementById('donorId').value;
    const data = {
        name: document.getElementById('donorName').value.trim(),
        age: parseInt(document.getElementById('donorAge').value),
        weight: parseFloat(document.getElementById('donorWeight').value) || null,
        blood_group: document.getElementById('donorBlood').value,
        gender: document.getElementById('donorGender').value,
        phone: document.getElementById('donorPhone').value.trim(),
        email: document.getElementById('donorEmail').value.trim(),
        address: document.getElementById('donorAddress').value.trim(),
        last_donation: document.getElementById('donorLastDonation').value || null,
        total_donations: parseInt(document.getElementById('donorTotalDonations').value) || 0
    };

    if (data.age < 18 || data.age > 65) {
        showToast('Donor age must be between 18 and 65.', true);
        return;
    }
    if (data.weight !== null && data.weight < 45) {
        showToast('Donor must weigh at least 45 kg.', true);
        return;
    }
    if (!data.name || !data.age || !data.blood_group || !data.gender || !data.phone) {
        showToast('Please fill in all required fields.', true);
        return;
    }

    const url = id ? `/api/donors/${id}` : '/api/donors';
    const method = id ? 'PUT' : 'POST';

    try {
        const res = await apiFetch(url, method, data);
        if (res.success) {
            showToast(res.message);
            closeModal('addDonorModal');
            setTimeout(() => location.reload(), 800);
        } else {
            showToast(res.message, true);
        }
    } catch (e) {
        showToast('An error occurred. Please try again.', true);
    }
}

// ─── Edit donor ───────────────────────────────────────────────────────────────
async function editDonor(id) {
    try {
        const donor = await apiFetch(`/api/donors/${id}`);
        document.getElementById('donorId').value = id;
        document.getElementById('donorName').value = donor.name;
        document.getElementById('donorAge').value = donor.age;
        document.getElementById('donorWeight').value = donor.weight || '';
        document.getElementById('donorBlood').value = donor.blood_group;
        document.getElementById('donorGender').value = donor.gender;
        document.getElementById('donorPhone').value = donor.phone;
        document.getElementById('donorEmail').value = donor.email || '';
        document.getElementById('donorAddress').value = donor.address || '';
        document.getElementById('donorLastDonation').value = donor.last_donation || '';
        document.getElementById('donorTotalDonations').value = donor.total_donations || 0;
        document.getElementById('donorModalTitle').textContent = 'Edit Donor';
        openModal('addDonorModal');
    } catch (e) {
        showToast('Failed to load donor data.', true);
    }
}

// ─── Delete donor ─────────────────────────────────────────────────────────────
async function deleteDonor(id, name) {
    if (!confirm(`Delete donor "${name}"? This action cannot be undone.`)) return;
    try {
        const res = await apiFetch(`/api/donors/${id}`, 'DELETE');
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

// Reset form when opening Add modal
document.querySelector('[onclick="openModal(\'addDonorModal\')"]')?.addEventListener('click', () => {
    document.getElementById('donorId').value = '';
    document.getElementById('donorModalTitle').textContent = 'Add New Donor';
    ['donorName','donorAge','donorWeight','donorBlood','donorGender','donorPhone','donorEmail','donorAddress','donorLastDonation'].forEach(id => {
        document.getElementById(id).value = '';
    });
    document.getElementById('donorTotalDonations').value = 0;
});

// ─── Masked phone: click the eye to reveal / hide ─────────────────────────────
async function togglePhone(id, btn) {
    const span = document.getElementById('ph-' + id);
    if (span.dataset.shown === '1') {
        span.textContent = span.dataset.masked;
        span.dataset.shown = '0';
        btn.innerHTML = '<i class="fas fa-eye"></i>';
        return;
    }
    try {
        const donor = await apiFetch(`/api/donors/${id}`);
        span.dataset.masked = span.textContent;
        span.textContent = donor.phone;
        span.dataset.shown = '1';
        btn.innerHTML = '<i class="fas fa-eye-slash"></i>';
    } catch (e) {
        showToast('Could not load phone number.', true);
    }
}

// ─── Availability toggle ──────────────────────────────────────────────────────
async function toggleAvailability(id, box) {
    try {
        const res = await apiFetch(`/api/donors/${id}/availability`, 'PUT', { available: box.checked });
        showToast(res.message);
    } catch (e) {
        box.checked = !box.checked;
        showToast('Failed to update availability.', true);
    }
}
