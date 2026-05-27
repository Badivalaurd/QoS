/**
 * QoS OMBOOST — Dashboard JS
 * Polling, mise à jour du tableau, alerte vocale française
 */

"use strict";

(function () {
  /* ═══ Configuration ═══════════════════════════════════════════════════ */
  const CFG = window.QOS_CONFIG || {};
  const POLL_MS   = 60_000;  // interroge l'API toutes les 60 secondes
  const LANG      = 'fr-FR';

  /* ═══ État ════════════════════════════════════════════════════════════ */
  let lastExtractionId = CFG.lastExtractionId ?? null;
  let soundEnabled     = true;
  let pollTimer        = null;
  let dataTable        = null;

  /* ═══ Bootstrap helpers ════════════════════════════════════════════════ */
  const toastEl    = document.getElementById('toast-alert');
  const toastBody  = document.getElementById('toast-body');
  const bsToast    = toastEl ? new bootstrap.Toast(toastEl, { delay: 7000 }) : null;
  const modalEl    = document.getElementById('modal-running');
  const bsModal    = modalEl ? new bootstrap.Modal(modalEl) : null;

  /* ═══ Horloge live ═════════════════════════════════════════════════════ */
  function updateClock() {
    const el = document.getElementById('live-clock');
    if (!el) return;
    const now = new Date();
    el.textContent = now.toLocaleTimeString('fr-FR', { hour: '2-digit', minute: '2-digit', second: '2-digit' });
  }
  updateClock();
  setInterval(updateClock, 1000);

  /* ═══ Alerte vocale (Web Speech API) ════════════════════════════════════
   * Texte prononcé : "Extraction terminée à 14h30, prochaine extraction
   *   dans 1h00, 5 comptes de clients ayant totalement remboursés
   *   mais restés bloqués trouvés."
   */
  function speakAlert(count, finishedAt, nextAt) {
    if (!soundEnabled) return;
    if (!('speechSynthesis' in window)) return;

    const fmtTime = (iso) => {
      if (!iso) return null;
      const d = new Date(iso);
      const h = String(d.getHours()).padStart(2, '0');
      const m = String(d.getMinutes()).padStart(2, '0');
      return `${h} heure${h !== '01' ? 's' : ''} ${m}`;
    };

    const fmtDelta = (finIso, nextIso) => {
      if (!finIso || !nextIso) return null;
      const diff = Math.round((new Date(nextIso) - new Date(finIso)) / 60000);
      const h = Math.floor(diff / 60);
      const m = diff % 60;
      if (h > 0 && m > 0) return `${h} heure${h > 1 ? 's' : ''} et ${m} minute${m > 1 ? 's' : ''}`;
      if (h > 0) return `${h} heure${h > 1 ? 's' : ''}`;
      return `${m} minute${m > 1 ? 's' : ''}`;
    };

    const heureExtraction = fmtTime(finishedAt) ?? 'une heure inconnue';
    const delaiProchain   = fmtDelta(finishedAt, nextAt) ?? `${CFG.intervalMinutes ?? 60} minutes`;

    let texte;
    if (count === 0) {
      texte = `Extraction terminée à ${heureExtraction}. Prochaine extraction dans ${delaiProchain}. Aucun compte bloqué remboursé trouvé.`;
    } else {
      texte = `Extraction terminée à ${heureExtraction}. Prochaine extraction dans ${delaiProchain}. ${count} compte${count > 1 ? 's' : ''} de client${count > 1 ? 's' : ''} ayant totalement remboursé${count > 1 ? 's' : ''} mais resté${count > 1 ? 's' : ''} bloqué${count > 1 ? 's' : ''} trouvé${count > 1 ? 's' : ''}.`;
    }

    window.speechSynthesis.cancel();
    const utterance  = new SpeechSynthesisUtterance(texte);
    utterance.lang   = LANG;
    utterance.rate   = 0.95;
    utterance.pitch  = 1.0;
    utterance.volume = 1.0;

    // Préférer une voix française si disponible
    const voices = window.speechSynthesis.getVoices();
    const frVoice = voices.find(v => v.lang.startsWith('fr'));
    if (frVoice) utterance.voice = frVoice;

    window.speechSynthesis.speak(utterance);
  }

  /* ═══ Toast ════════════════════════════════════════════════════════════ */
  function showToast(msg, type = 'success') {
    if (!bsToast) return;
    toastEl.className = `toast align-items-center text-white border-0 bg-${type}`;
    toastBody.innerHTML = msg;
    bsToast.show();
  }

  /* ═══ DataTable ════════════════════════════════════════════════════════ */
  function initDataTable() {
    if (!$.fn.DataTable) return;
    if (dataTable) { dataTable.destroy(); dataTable = null; }
    dataTable = $('#tbl-clients').DataTable({
      language: {
        url: 'https://cdn.datatables.net/plug-ins/1.13.8/i18n/fr-FR.json',
      },
      order:        [[7, 'asc']],
      pageLength:   25,
      dom: '<"row mb-2"<"col-sm-6"l><"col-sm-6"f>>rt<"row mt-2"<"col-sm-6"i><"col-sm-6"p>>',
      columnDefs: [{ orderable: false, targets: [0] }],
    });
  }

  /* ═══ Mise à jour du tableau depuis l'API ══════════════════════════════ */
  function renderClients(clients, extraction) {
    const tbody = document.getElementById('tbody-clients');
    if (!tbody) return;

    if (!clients || clients.length === 0) {
      tbody.innerHTML = `
        <tr>
          <td colspan="10" class="text-center text-muted py-5">
            <i class="bi bi-check-circle-fill text-success fs-3 d-block mb-2"></i>
            Aucun compte bloqué-remboursé détecté lors de cette extraction.
          </td>
        </tr>`;
      if (dataTable) { dataTable.destroy(); dataTable = null; }
      return;
    }

    const rows = clients.map((c, i) => {
      const blockedOn   = c.blocked_on  ? new Date(c.blocked_on)   : null;
      const dueDate     = c.latest_duedate ? new Date(c.latest_duedate) : null;
      const now         = new Date();
      const daysBlocked = blockedOn ? Math.floor((now - blockedOn) / 86400000) : 0;
      const badgeCls    = daysBlocked > 7 ? 'bg-danger' : daysBlocked > 3 ? 'bg-warning text-dark' : 'bg-secondary';

      const fmt = (v) => v ? Math.round(v).toLocaleString('fr-FR') : '0';
      const fmtDt = (d) => d ? d.toLocaleString('fr-FR', { day:'2-digit', month:'2-digit', year:'numeric', hour:'2-digit', minute:'2-digit' }) : '—';

      return `<tr>
        <td class="text-muted small">${i + 1}</td>
        <td><span class="font-monospace fw-bold text-warning">${c.msisdn || '—'}</span></td>
        <td>${c.full_name || '—'}</td>
        <td class="text-muted small">${c.tango_id || '—'}</td>
        <td class="text-end font-monospace">${fmt(c.total_due)}</td>
        <td class="text-end font-monospace text-success">${fmt(c.total_repaid)}</td>
        <td class="text-end font-monospace text-info">${fmt(c.surplus)}</td>
        <td class="small">${fmtDt(blockedOn)}</td>
        <td class="text-center"><span class="badge ${badgeCls}">${daysBlocked} j</span></td>
        <td class="small text-muted">${dueDate ? dueDate.toLocaleDateString('fr-FR') : '—'}</td>
      </tr>`;
    });

    tbody.innerHTML = rows.join('');
    initDataTable();
  }

  /* ═══ Mise à jour des compteurs ════════════════════════════════════════ */
  function updateStats(data) {
    const elCount    = document.getElementById('stat-count');
    const elBadge    = document.getElementById('badge-count');
    const elLastTime = document.getElementById('stat-last-time');
    const elNextTime = document.getElementById('stat-next-time');

    if (elCount)    elCount.textContent    = data.clients_count ?? 0;
    if (elBadge)    elBadge.textContent    = data.clients_count ?? 0;
    if (elLastTime && data.finished_at) {
      elLastTime.textContent = new Date(data.finished_at).toLocaleString('fr-FR', {
        day:'2-digit', month:'2-digit', year:'numeric', hour:'2-digit', minute:'2-digit'
      });
    }
    if (elNextTime && data.next_extraction_at) {
      elNextTime.textContent = new Date(data.next_extraction_at).toLocaleString('fr-FR', {
        day:'2-digit', month:'2-digit', year:'numeric', hour:'2-digit', minute:'2-digit'
      });
    }
  }

  /* ═══ Polling API ══════════════════════════════════════════════════════ */
  function pollLatest() {
    if (!CFG.apiLatestUrl) return;

    fetch(CFG.apiLatestUrl)
      .then(r => r.json())
      .then(data => {
        const newId = data.extraction_id;

        if (newId && newId !== lastExtractionId) {
          // Nouvelle extraction détectée
          lastExtractionId = newId;
          updateStats(data);
          renderClients(data.clients, data);

          // Alerte vocale
          speakAlert(data.clients_count, data.finished_at, data.next_extraction_at);

          // Toast visuel
          const icon = data.clients_count > 0
            ? '<i class="bi bi-exclamation-triangle-fill me-2 text-warning"></i>'
            : '<i class="bi bi-check-circle-fill me-2 text-success"></i>';
          const msg = data.clients_count > 0
            ? `${icon}<strong>${data.clients_count} compte(s) bloqué(s) remboursé(s)</strong> détecté(s)`
            : `${icon}Extraction terminée — aucun compte en anomalie`;
          showToast(msg, data.clients_count > 0 ? 'warning' : 'success');
        }
      })
      .catch(err => console.warn('[QoS] Erreur polling :', err));
  }

  /* ═══ Extraction manuelle ══════════════════════════════════════════════ */
  document.getElementById('btn-trigger')?.addEventListener('click', () => {
    if (!CFG.apiTriggerUrl) return;
    if (bsModal) bsModal.show();

    fetch(CFG.apiTriggerUrl, {
      method: 'POST',
      headers: { 'X-CSRFToken': CFG.csrfToken, 'Content-Type': 'application/json' },
    })
      .then(r => r.json())
      .then(data => {
        if (bsModal) bsModal.hide();
        if (data.ok) {
          lastExtractionId = null; // Force la mise à jour au prochain poll
          pollLatest();
        } else {
          showToast(`<i class="bi bi-x-circle me-2"></i>Erreur : ${data.error}`, 'danger');
        }
      })
      .catch(err => {
        if (bsModal) bsModal.hide();
        showToast(`<i class="bi bi-x-circle me-2"></i>Erreur réseau : ${err}`, 'danger');
      });
  });

  /* ═══ Rafraîchissement manuel ══════════════════════════════════════════ */
  document.getElementById('btn-refresh')?.addEventListener('click', () => {
    lastExtractionId = null;
    pollLatest();
    showToast('<i class="bi bi-arrow-clockwise me-2"></i>Actualisation…', 'secondary');
  });

  /* ═══ Bouton son ═══════════════════════════════════════════════════════ */
  const btnSound = document.getElementById('btn-toggle-sound');
  btnSound?.addEventListener('click', () => {
    soundEnabled = !soundEnabled;
    btnSound.innerHTML = soundEnabled
      ? '<i class="bi bi-volume-up-fill"></i>'
      : '<i class="bi bi-volume-mute-fill"></i>';
    btnSound.classList.toggle('btn-outline-warning',  soundEnabled);
    btnSound.classList.toggle('btn-outline-secondary', !soundEnabled);
    showToast(
      soundEnabled
        ? '<i class="bi bi-volume-up-fill me-2"></i>Alertes vocales activées'
        : '<i class="bi bi-volume-mute-fill me-2"></i>Alertes vocales désactivées',
      soundEnabled ? 'success' : 'secondary'
    );
  });

  /* ═══ Export CSV ═══════════════════════════════════════════════════════ */
  document.getElementById('btn-export')?.addEventListener('click', () => {
    fetch(CFG.apiLatestUrl)
      .then(r => r.json())
      .then(data => {
        if (!data.clients?.length) {
          showToast('<i class="bi bi-info-circle me-2"></i>Aucune donnée à exporter.', 'secondary');
          return;
        }
        const header = ['MSISDN', 'Nom complet', 'Tango ID', 'Nb prêts',
                         'Total dû (FCFA)', 'Total remboursé (FCFA)', 'Surplus (FCFA)',
                         'Date blocage', 'Date échéance'];
        const rows = data.clients.map(c => [
          c.msisdn, `"${(c.full_name || '').replace(/"/g, '""')}"`,
          c.tango_id, c.total_loans,
          Math.round(c.total_due), Math.round(c.total_repaid), Math.round(c.surplus),
          c.blocked_on ? new Date(c.blocked_on).toLocaleString('fr-FR') : '',
          c.latest_duedate ? new Date(c.latest_duedate).toLocaleDateString('fr-FR') : '',
        ]);
        const csv  = [header, ...rows].map(r => r.join(';')).join('\n');
        const blob = new Blob(['﻿' + csv], { type: 'text/csv;charset=utf-8;' });
        const url  = URL.createObjectURL(blob);
        const a    = document.createElement('a');
        const ts   = new Date().toISOString().slice(0, 16).replace('T', '_').replace(':', 'h');
        a.href     = url;
        a.download = `omboost_bloques_rembourses_${ts}.csv`;
        a.click();
        URL.revokeObjectURL(url);
      });
  });

  /* ═══ Initialisation ═══════════════════════════════════════════════════ */
  // DataTable sur les données initiales (rendues par Django)
  initDataTable();

  // Voix disponibles (chargement asynchrone dans certains navigateurs)
  if ('speechSynthesis' in window) {
    window.speechSynthesis.getVoices();
    window.speechSynthesis.onvoiceschanged = () => window.speechSynthesis.getVoices();
  }

  // Démarrage du polling
  pollLatest();
  pollTimer = setInterval(pollLatest, POLL_MS);

  console.log(`[QoS OMBOOST] Tableau de bord actif — polling toutes les ${POLL_MS / 1000}s`);
})();
