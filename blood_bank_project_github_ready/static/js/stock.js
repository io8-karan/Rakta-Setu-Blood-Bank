function openStockEdit(group, current) {
    document.getElementById('stockGroup').value = group;
    document.getElementById('stockModalGroup').textContent = group;
    document.getElementById('stockUnits').value = current;
    openModal('stockModal');
}

async function updateStock() {
    const group = document.getElementById('stockGroup').value;
    const units = parseInt(document.getElementById('stockUnits').value);

    if (isNaN(units) || units < 0) {
        showToast('Please enter a valid unit count (0 or more).', true);
        return;
    }

    try {
        const res = await apiFetch(`/api/stock/${group}`, 'PUT', { units });
        if (res.success) {
            showToast(res.message);
            closeModal('stockModal');
            setTimeout(() => location.reload(), 800);
        } else {
            showToast(res.message, true);
        }
    } catch (e) {
        showToast('An error occurred.', true);
    }
}

// ─── Batch discard (expired / damaged) ────────────────────────────────────────
async function discardBatch(id) {
    if (!confirm('Discard this batch? Its units will be removed from stock.')) return;
    try {
        const res = await apiFetch(`/api/batches/${id}/discard`, 'POST');
        showToast(res.message, !res.success);
        if (res.success) setTimeout(() => location.reload(), 800);
    } catch (e) { showToast('An error occurred.', true); }
}

async function discardExpired() {
    if (!confirm('Discard ALL expired batches and remove their units from stock?')) return;
    try {
        const res = await apiFetch('/api/batches/discard-expired', 'POST');
        showToast(res.message, !res.success);
        if (res.success) setTimeout(() => location.reload(), 800);
    } catch (e) { showToast('An error occurred.', true); }
}
