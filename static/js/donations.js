// Set today's date as default
window.addEventListener('DOMContentLoaded', () => {
    const dateInput = document.getElementById('donDate');
    if (dateInput) dateInput.value = new Date().toISOString().split('T')[0];
});

// ─── Autofill from donor select ───────────────────────────────────────────────
function autofillDonor() {
    const select = document.getElementById('donDonorId');
    const option = select.options[select.selectedIndex];
    const alertEl = document.getElementById('eligAlert');
    alertEl.style.display = 'none';
    if (option.value && option.dataset.eligible === '0') {
        alertEl.className = 'elig-alert elig-alert-no';
        alertEl.innerHTML = '<i class="fas fa-exclamation-triangle"></i> Not eligible: ' + option.dataset.reason;
        alertEl.style.display = 'block';
    } else if (option.value) {
        alertEl.className = 'elig-alert elig-alert-yes';
        alertEl.innerHTML = '<i class="fas fa-check-circle"></i> This donor is eligible to donate.';
        alertEl.style.display = 'block';
    }
    if (option.value) {
        document.getElementById('donName').value = option.dataset.name || '';
        document.getElementById('donBlood').value = option.dataset.blood || '';
    }
}

// ─── Filter donations table ───────────────────────────────────────────────────
function filterDonations() {
    const q = document.getElementById('searchInput').value.toLowerCase();
    document.querySelectorAll('#donationsBody tr[data-name]').forEach(row => {
        row.style.display = row.dataset.name.includes(q) ? '' : 'none';
    });
}

// ─── Save donation ────────────────────────────────────────────────────────────
async function saveDonation() {
    const donorIdEl = document.getElementById('donDonorId');
    const data = {
        donor_id: donorIdEl.value || null,
        donor_name: document.getElementById('donName').value.trim(),
        blood_group: document.getElementById('donBlood').value,
        units: parseInt(document.getElementById('donUnits').value) || 1,
        donation_date: document.getElementById('donDate').value,
        notes: document.getElementById('donNotes').value.trim()
    };

    if (!data.donor_name || !data.blood_group || !data.donation_date) {
        showToast('Please fill in all required fields.', true);
        return;
    }

    try {
        const res = await apiFetch('/api/donations', 'POST', data);
        if (res.success) {
            showToast(res.message + ' Downloading certificate...');
            closeModal('addDonationModal');
            if (res.donation_id) {
                const a = document.createElement('a');
                a.href = `/donations/${res.donation_id}/certificate`;
                a.click();   // attachment download - page stays put
            }
            setTimeout(() => location.reload(), 1500);
        } else {
            showToast(res.message, true);
        }
    } catch (e) {
        showToast('An error occurred.', true);
    }
}

// ─── Delete donation ──────────────────────────────────────────────────────────
async function deleteDonation(id) {
    if (!confirm('Delete this donation record? This will also reduce the blood stock.')) return;
    try {
        const res = await apiFetch(`/api/donations/${id}`, 'DELETE');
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
