import { api, connectLiveSocket, hasToken, inr, setTokens } from './api.js';
import { BCP47_MAP, LANGUAGES, tr } from './i18n.js';

let currentUser = null;
let currentLang = localStorage.getItem('agri_lang') || 'kn';
let priceChart = null;
let mandiMap = null;
let lastBotReply = '';
let disconnectWs = null;

const $ = id => document.getElementById(id);

function showToast(msg, isErr = false) {
  const box = $('toast-box');
  box.textContent = msg;
  box.className = `alert ${isErr ? 'alert-danger' : 'alert-success'} shadow-sm`;
  box.classList.remove('d-none');
  setTimeout(() => box.classList.add('d-none'), 4000);
}

function initLanguagePicker() {
  const sel = $('global-lang');
  sel.innerHTML = LANGUAGES.map(([c, label]) => `<option value="${c}">${label}</option>`).join('');
  sel.value = currentLang;
  sel.addEventListener('change', async () => {
    currentLang = sel.value;
    localStorage.setItem('agri_lang', currentLang);
    applyTranslations();
    if (currentUser) {
      try { await api('/me', { method: 'PUT', body: { preferred_language: currentLang } }); } catch {}
    }
  });
}

function applyTranslations() {
  $('ui-brand').textContent = tr(currentLang, 'brand');
  $('ui-tagline').textContent = tr(currentLang, 'tagline');
  $('ui-login-title').textContent = tr(currentLang, 'loginTitle');
  $('btn-logout').textContent = tr(currentLang, 'logout');
  $('nav-farmer').textContent = tr(currentLang, 'navFarmer');
  $('nav-market').textContent = tr(currentLang, 'navMarket');
  $('nav-wallet').textContent = tr(currentLang, 'navWallet');
  $('nav-insights').textContent = tr(currentLang, 'navInsights');
  $('nav-assistant').textContent = tr(currentLang, 'navAssistant');
  $('nav-rewards').textContent = tr(currentLang, 'navRewards');
  $('nav-admin').textContent = tr(currentLang, 'navAdmin');
  $('ui-add-crop').textContent = tr(currentLang, 'addCrop');
}

function switchAuthTab(mode) {
  ['tab-otp-btn', 'tab-pw-btn', 'tab-reg-btn'].forEach(id => $(id).classList.remove('active'));
  ['form-otp', 'form-pw', 'form-reg'].forEach(id => $(id).classList.add('d-none'));
  $('auth-error').classList.add('d-none');
  if (mode === 'otp') { $('tab-otp-btn').classList.add('active'); $('form-otp').classList.remove('d-none'); }
  if (mode === 'pw') { $('tab-pw-btn').classList.add('active'); $('form-pw').classList.remove('d-none'); }
  if (mode === 'reg') { $('tab-reg-btn').classList.add('active'); $('form-reg').classList.remove('d-none'); }
}

function showAuthError(msg) {
  const el = $('auth-error');
  el.textContent = msg;
  el.classList.remove('d-none');
}

function activatePanel(panelId) {
  document.querySelectorAll('.app-panel').forEach(p => p.classList.add('d-none'));
  document.querySelectorAll('#main-tabs .nav-link').forEach(b => b.classList.remove('active'));
  const target = $(panelId);
  if (target) target.classList.remove('d-none');
  const btn = document.querySelector(`#main-tabs .nav-link[data-panel="${panelId}"]`);
  if (btn) btn.classList.add('active');

  if (panelId === 'panel-farmer') loadFarmerHub();
  if (panelId === 'panel-market') loadMarketplace();
  if (panelId === 'panel-wallet') loadWallet();
  if (panelId === 'panel-insights') loadInsights();
  if (panelId === 'panel-assistant') loadAssistant();
  if (panelId === 'panel-rewards') loadRewardsAndEquipment();
  if (panelId === 'panel-admin') loadAdmin();
}

function enterApp(user) {
  currentUser = user;
  if (user.preferred_language) {
    currentLang = user.preferred_language;
    $('global-lang').value = currentLang;
    applyTranslations();
  }
  $('auth-section').classList.add('d-none');
  $('app-section').classList.remove('d-none');
  $('btn-logout').classList.remove('d-none');
  $('btn-notif').classList.remove('d-none');
  $('user-badge').classList.remove('d-none');
  $('user-badge').textContent = `${user.name} (${user.role})`;

  const role = user.role;
  let firstPanel = 'panel-market';
  document.querySelectorAll('#main-tabs li').forEach(li => {
    const allowed = li.dataset.roles.split(',').includes(role);
    li.classList.toggle('d-none', !allowed);
  });
  if (role === 'farmer') firstPanel = 'panel-farmer';
  else if (role === 'buyer') firstPanel = 'panel-market';
  else if (role === 'admin') firstPanel = 'panel-admin';

  // Honor route query (?view=farmer) or folder path if navigated directly
  const pathHint = new URLSearchParams(location.search).get('view') || location.pathname.replace(/\//g, '');
  const mapPath = {
    farmer: 'panel-farmer', buyer: 'panel-market', marketplace: 'panel-market',
    bidding: 'panel-market', assistant: 'panel-assistant', rewards: 'panel-rewards',
    equipment: 'panel-rewards', admin: 'panel-admin',
  };
  if (mapPath[pathHint]) firstPanel = mapPath[pathHint];

  activatePanel(firstPanel);
  loadNotifications();
  if (!disconnectWs) {
    disconnectWs = connectLiveSocket(evt => {
      showToast(`Live update: ${evt.event.replace('_', ' ')}`);
      loadNotifications();
      if (!$('panel-farmer').classList.contains('d-none')) loadFarmerHub();
      if (!$('panel-market').classList.contains('d-none')) loadMarketplace();
    });
  }
}

async function loadNotifications() {
  try {
    const rows = await api('/notifications');
    const unread = rows.filter(r => !r.is_read).length;
    $('notif-badge').textContent = String(unread);
    $('notif-list').innerHTML = rows.length
      ? rows.map(n => `<div class="border-bottom pb-1"><strong>${n.title}</strong> <span class="text-muted">(${n.is_read ? 'read' : 'new'})</span><div>${n.message}</div></div>`).join('')
      : '<span class="text-muted">No notifications yet.</span>';
  } catch {}
}

async function loadFarmerHub() {
  try {
    const data = await api('/listings/mine');
    const s = data.stats;
    $('farmer-kpis').innerHTML = [
      ['Active Listings', s.active_listings],
      ['Total Bids Received', s.total_bids_received],
      ['Highest Live Bid', inr(s.highest_available_bid)],
      ['Completed Sales', s.completed_transactions],
      ['Loyalty Points', s.available_reward_points],
    ].map(([k, v]) => `<div class="col-6 col-md"><div class="card p-2 kpi-card"><span class="small text-muted">${k}</span><strong class="fs-5">${v}</strong></div></div>`).join('');

    if (currentUser?.farmer_profile) {
      const fp = currentUser.farmer_profile;
      $('fp-village').value = fp.village || '';
      $('fp-district').value = fp.district || '';
      $('fp-pin').value = fp.pin_code || '';
      $('fp-land').value = fp.land_area_acres || '';
      $('fp-crops').value = fp.primary_crops || '';
    }

    $('farmer-listings').innerHTML = data.listings.length ? data.listings.map(l => `
      <div class="border rounded p-3">
        <div class="d-flex justify-content-between align-items-center mb-1">
          <strong>${l.crop_name} ${l.crop_variety ? `(${l.crop_variety})` : ''} · ${l.quantity} ${l.unit} · Grade ${l.quality_grade}</strong>
          <span class="badge bg-${l.status === 'open' ? 'success' : 'secondary'}">${l.status}</span>
        </div>
        <div class="small text-muted mb-2">Min ${inr(l.min_acceptable_price)}/${l.unit} · Highest Bid: <strong>${l.highest_bid ? inr(l.highest_bid) : 'None yet'}</strong> · ${l.bid_count} bids</div>
        ${(l.bids || []).map(b => `
          <div class="d-flex justify-content-between align-items-center border-top py-2">
            <div class="small">
              <strong>${b.buyer_name}</strong>: ${inr(b.bid_price)}/${l.unit} (Total ${inr(b.bid_price * l.quantity)})
              <span class="badge bg-light text-dark border ms-1">${b.status}</span>
              ${b.delivery_terms ? `<div class="text-muted">${b.delivery_terms}</div>` : ''}
            </div>
            ${l.status === 'open' && (b.status === 'active' || b.status === 'outbid') ? `
              <div class="d-flex gap-1">
                <button type="button" class="btn btn-success btn-sm btn-accept-bid" data-bid="${b.id}">Accept</button>
                <button type="button" class="btn btn-outline-danger btn-sm btn-reject-bid" data-bid="${b.id}">Reject</button>
              </div>` : ''}
          </div>
        `).join('')}
      </div>
    `).join('') : '<span class="text-muted">No crop listings yet. Add your first harvest on the left.</span>';

    const txs = await api('/transactions/mine');
    $('farmer-transactions').innerHTML = txs.length ? `<table class="table table-sm mb-0"><thead><tr><th>Crop</th><th>Buyer</th><th>Qty</th><th>Total</th><th>Status</th></tr></thead><tbody>
      ${txs.map(t => `<tr><td>${t.crop_name}</td><td>${t.buyer_name}</td><td>${t.quantity}</td><td>${inr(t.total_amount)}</td><td><span class="badge bg-success">${t.status}</span></td></tr>`).join('')}
    </tbody></table>` : '<span class="text-muted small">No completed sales yet.</span>';

    document.querySelectorAll('.btn-accept-bid').forEach(btn => btn.addEventListener('click', async () => {
      try {
        const res = await api(`/bids/${btn.dataset.bid}/accept`, { method: 'POST' });
        showToast(`Sale completed for ${inr(res.transaction.total_amount)}! +${res.points_earned} points.`);
        loadFarmerHub();
      } catch (e) { showToast(e.message, true); }
    }));
    document.querySelectorAll('.btn-reject-bid').forEach(btn => btn.addEventListener('click', async () => {
      try {
        await api(`/bids/${btn.dataset.bid}/reject`, { method: 'POST' });
        showToast('Bid rejected.');
        loadFarmerHub();
      } catch (e) { showToast(e.message, true); }
    }));
  } catch (e) { showToast(e.message, true); }
}

async function loadMarketplace() {
  try {
    const params = new URLSearchParams();
    if ($('flt-crop').value) params.set('crop', $('flt-crop').value);
    if ($('flt-loc').value) params.set('location', $('flt-loc').value);
    if ($('flt-qual').value) params.set('quality', $('flt-qual').value);
    if ($('flt-sort').value) params.set('sort', $('flt-sort').value);

    const lots = await api('/listings?' + params.toString());
    const canBid = currentUser && (currentUser.role === 'buyer' || currentUser.role === 'admin');

    $('market-grid').innerHTML = lots.length ? lots.map(l => {
      const nextBid = l.highest_bid ? (Number(l.highest_bid) + 0.5) : Number(l.min_acceptable_price);
      return `
      <div class="col-md-6 col-lg-4">
        <div class="card p-3 h-100 d-flex flex-column justify-content-between">
          <div>
            <img src="${l.images[0]}" alt="${l.crop_name}" class="crop-thumb mb-2" />
            <div class="d-flex justify-content-between align-items-center">
              <h3 class="h6 fw-bold mb-0">${l.crop_name} · ${l.quantity} ${l.unit}</h3>
              <span class="badge bg-success">Grade ${l.quality_grade}</span>
            </div>
            <div class="small text-muted mb-2">${l.farmer_name} · ${l.location}</div>
            <div class="ticker-box small mb-2">
              <div>Min: <strong>${inr(l.min_acceptable_price)}/${l.unit}</strong> · Expected: ${inr(l.expected_price)}</div>
              <div>Highest Live Bid: <strong class="text-success">${l.highest_bid ? inr(l.highest_bid) : 'No bids yet'}</strong> (${l.bid_count} bids)</div>
            </div>
          </div>
          ${canBid ? `
            <form class="form-place-bid vstack gap-1" data-listing="${l.id}">
              <div class="input-group input-group-sm">
                <input id="bid-price-${l.id}" name="bid_price_${l.id}" type="number" step="0.5" min="${l.min_acceptable_price}" value="${nextBid}" class="form-control" required aria-label="Bid price" />
                <button type="submit" class="btn btn-warning fw-semibold">Place Bid</button>
              </div>
              <input id="bid-terms-${l.id}" name="bid_terms_${l.id}" class="form-control form-control-sm" placeholder="Delivery terms (optional)" />
            </form>` : ''}
        </div>
      </div>`;
    }).join('') : '<div class="col-12 text-muted">No open listings match your filter.</div>';

    document.querySelectorAll('.form-place-bid').forEach(form => form.addEventListener('submit', async e => {
      e.preventDefault();
      const lid = form.dataset.listing;
      const price = Number($(`bid-price-${lid}`).value);
      const terms = $(`bid-terms-${lid}`).value;
      try {
        await api(`/listings/${lid}/bids`, { method: 'POST', body: { bid_price: price, delivery_terms: terms || null } });
        showToast('Competitive bid placed!');
        loadMarketplace();
      } catch (err) { showToast(err.message, true); }
    }));

    if (canBid) {
      const bids = await api('/bids/mine');
      $('buyer-bids-table').innerHTML = bids.length ? `<table class="table table-sm mb-0"><thead><tr><th>Crop</th><th>Your Bid</th><th>Highest</th><th>Status</th><th></th></tr></thead><tbody>
        ${bids.map(b => `<tr><td>${b.crop_name}</td><td>${inr(b.bid_price)}</td><td>${b.highest_bid ? inr(b.highest_bid) : '-'}</td><td>${b.status}</td>
        <td>${['active', 'outbid'].includes(b.status) ? `<button type="button" class="btn btn-outline-danger btn-sm btn-cancel-bid" data-bid="${b.id}">Cancel</button>` : ''}</td></tr>`).join('')}
      </tbody></table>` : '<span class="text-muted small">No bids placed yet.</span>';

      document.querySelectorAll('.btn-cancel-bid').forEach(btn => btn.addEventListener('click', async () => {
        try { await api(`/bids/${btn.dataset.bid}/cancel`, { method: 'POST' }); showToast('Bid cancelled'); loadMarketplace(); }
        catch (err) { showToast(err.message, true); }
      }));

      const txs = await api('/transactions/mine');
      $('buyer-tx-table').innerHTML = txs.length ? `<table class="table table-sm mb-0"><thead><tr><th>Crop</th><th>Farmer</th><th>Total</th><th>Status</th></tr></thead><tbody>
        ${txs.map(t => `<tr><td>${t.crop_name}</td><td>${t.farmer_name}</td><td>${inr(t.total_amount)}</td><td>${t.status}</td></tr>`).join('')}
      </tbody></table>` : '<span class="text-muted small">No completed purchases yet.</span>';
    }
  } catch (e) { showToast(e.message, true); }
}

async function loadWallet() {
  try {
    const w = await api('/wallet');
    $('wallet-kpis').innerHTML = [
      ['Wallet Balance', inr(w.balance)],
      ['Held in Live Bids', inr(w.held)],
      ['Available to Bid', inr(w.available)],
    ].map(([k, v]) => `<div class="col-md-4"><div class="card p-3 kpi-card"><span class="small text-muted">${k}</span><strong class="fs-4">${v}</strong></div></div>`).join('');

    $('wallet-ledger').innerHTML = `<table class="table table-sm mb-0"><thead><tr><th>Kind</th><th>Amount</th><th>Balance After</th><th>Receipt</th><th>Note</th></tr></thead><tbody>
      ${w.ledger.map(r => `<tr><td>${r.kind}</td><td class="${r.amount >= 0 ? 'text-success' : 'text-danger'}">${inr(r.amount)}</td><td>${inr(r.balance_after)}</td><td><code>${r.reference_id || ''}</code></td><td class="small">${r.note || ''}</td></tr>`).join('')}
    </tbody></table>`;
  } catch (e) { showToast(e.message, true); }
}

async function doTopup(amount) {
  try {
    const key = `sbx-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
    const res = await api('/wallet/topup', { method: 'POST', body: { amount: Number(amount), idempotency_key: key } });
    showToast(`Sandbox payment verified! Receipt ${res.receipt}`);
    loadWallet();
  } catch (e) { showToast(e.message, true); }
}

async function loadInsights() {
  try {
    const crops = await api('/market/crops');
    const sel = $('intel-crop');
    if (!sel.options.length) {
      sel.innerHTML = crops.map(c => `<option value="${c}">${c}</option>`).join('');
    }
    const crop = sel.value || crops[0] || 'Tomato';
    const data = await api(`/market/analyze?crop=${encodeURIComponent(crop)}`);
    if (!data.found) return;

    $('intel-banner').innerHTML = `<strong>Best Market: ${data.best_market.market_name}</strong> (${inr(data.best_market.price_per_kg)}/kg · ~${data.best_market.distance_km} km) · 14-day ${data.winning_model} trend: <strong>${data.trend} (${data.forecast_change_pct >= 0 ? '+' : ''}${data.forecast_change_pct}%)</strong>`;
    $('intel-confidence').textContent = `${data.confidence_note} Sources: ${data.dataset_sources.join(', ')}.`;

    $('model-metrics-table').innerHTML = `<table class="table table-sm mb-0"><thead><tr><th>Model</th><th>MAE</th><th>RMSE</th><th>R²</th></tr></thead><tbody>
      ${data.model_comparison.map(m => `<tr class="${m.model === data.winning_model ? 'table-success' : ''}"><td>${m.model}</td><td>${m.mae}</td><td>${m.rmse}</td><td>${m.r2}</td></tr>`).join('')}
    </tbody></table>`;

    $('market-rank-table').innerHTML = `<table class="table table-sm mb-0"><thead><tr><th>Market</th><th>Price</th><th>Dist</th><th>Score</th></tr></thead><tbody>
      ${data.markets.map(m => `<tr><td>${m.market_name}</td><td>${inr(m.price_per_kg)}</td><td>${m.distance_km} km</td><td>${m.recommendation_score}</td></tr>`).join('')}
    </tbody></table>`;

    const hist = data.history.slice(-30);
    const fc = data.forecast;
    const labels = [...hist.map(p => p.date.slice(5)), ...fc.map(p => p.date.slice(5))];
    if (priceChart) priceChart.destroy();
    priceChart = new window.Chart($('price-chart'), {
      type: 'line',
      data: {
        labels,
        datasets: [
          { label: 'Historical ₹/kg', data: hist.map(p => p.price), borderColor: '#166534', tension: 0.3, pointRadius: 0 },
          { label: `${data.winning_model} Forecast ₹/kg`, data: [...hist.map(() => null), ...fc.map(p => p.predicted_price)], borderColor: '#ca8a04', borderDash: [6, 4], tension: 0.3, pointRadius: 0 },
        ],
      },
      options: { responsive: true, plugins: { legend: { position: 'bottom' } } },
    });

    const locs = await api('/market/locations');
    if (!mandiMap && window.L) {
      mandiMap = window.L.map('mandi-map').setView([14.2, 76.2], 6);
      window.L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', { attribution: '© OpenStreetMap' }).addTo(mandiMap);
      locs.forEach(loc => {
        window.L.marker([loc.latitude, loc.longitude]).addTo(mandiMap).bindPopup(`<strong>${loc.market_name}</strong><br/>${loc.district}, ${loc.state}`);
      });
    } else if (mandiMap) {
      setTimeout(() => mandiMap.invalidateSize(), 150);
    }
  } catch (e) { showToast(e.message, true); }
}

function speakText(text) {
  if (!$('chk-tts').checked || !window.speechSynthesis || !text) return;
  const utter = new SpeechSynthesisUtterance(text);
  utter.lang = BCP47_MAP[currentLang] || 'kn-IN';
  window.speechSynthesis.cancel();
  window.speechSynthesis.speak(utter);
}

async function loadAssistant() {
  try {
    const [caps, hist, logs] = await Promise.all([api('/voice/capabilities'), api('/agent/history'), api('/agent/logs')]);
    $('voice-matrix').innerHTML = caps.languages.map(l => `
      <div class="d-flex justify-content-between border-bottom py-1">
        <span>${l.native} (${l.name})</span>
        <span class="badge bg-${l.browser_stt === 'full' ? 'success' : l.browser_stt === 'partial' ? 'warning text-dark' : 'secondary'}">STT: ${l.browser_stt}</span>
      </div>`).join('');

    $('chat-log').innerHTML = hist.length
      ? hist.map(c => `<div class="chat-msg user">${c.user_message}</div><div class="chat-msg bot"><div class="small text-success fw-bold">${c.routed_agent}</div>${c.assistant_reply}</div>`).join('')
      : '<div class="chat-msg bot"><div class="small text-success fw-bold">Orchestrator Agent</div>ನಮಸ್ಕಾರ! ಬೆಳೆ ಬೆಲೆ, ಬಿಡ್‌ಗಳು, ಅಥವಾ ರಿವಾರ್ಡ್ ಪಾಯಿಂಟ್‌ಗಳ ಬಗ್ಗೆ ಕೇಳಿ. (Ask me about prices, bids, rewards, or equipment!)</div>';

    $('agent-trace').innerHTML = logs.length
      ? logs.slice(0, 6).map(l => `<div class="border-bottom pb-1"><strong>${l.selected_agent}</strong> (${l.latency_ms} ms)<div class="text-muted">Intent: ${l.intent} · Tools: ${l.tools_called || 'none'}</div></div>`).join('')
      : '<span class="text-muted">Send a message to inspect LangGraph execution trace.</span>';
  } catch (e) { showToast(e.message, true); }
}

async function loadRewardsAndEquipment() {
  try {
    const [rw, cats, prods, orders] = await Promise.all([
      api('/rewards'), api('/equipment/categories'), api('/equipment'), api('/equipment/orders/mine'),
    ]);
    $('rw-points').textContent = String(rw.points);
    $('rewards-disclaimer').textContent = rw.disclaimer;

    const catSel = $('eq-cat-filter');
    if (catSel.options.length <= 1) {
      cats.forEach(c => {
        const opt = document.createElement('option');
        opt.value = c.name; opt.textContent = c.name;
        catSel.appendChild(opt);
      });
    }
    const chosenCat = catSel.value;
    const filtered = chosenCat ? prods.filter(p => p.category_name === chosenCat) : prods;

    $('equipment-grid').innerHTML = filtered.map(p => `
      <div class="col-md-6 col-lg-3">
        <div class="card p-3 h-100 d-flex flex-column justify-content-between">
          <div>
            <img src="${p.image_url}" alt="${p.name}" class="crop-thumb mb-2" />
            <span class="badge bg-light text-dark border mb-1">${p.category_name}</span>
            <h3 class="h6 fw-bold">${p.name}</h3>
            <div class="small text-muted mb-1">${p.company_name} · Demo Inventory</div>
            <div class="fw-bold text-success mb-1">${inr(p.mrp)} <span class="small text-muted">(${p.farmer_discount_pct}% farmer off)</span></div>
            ${p.sponsored_deal_title ? `<div class="small text-warning-emphasis">${p.sponsored_deal_title}: ${p.sponsored_discount_pct}% off (${p.points_required} pts)</div>` : ''}
          </div>
          <div class="d-grid gap-1 mt-2">
            <button type="button" class="btn btn-success btn-sm btn-buy-eq" data-pid="${p.id}" data-redeem="0">Buy Now</button>
            ${p.points_required > 0 ? `<button type="button" class="btn btn-warning btn-sm btn-buy-eq" data-pid="${p.id}" data-redeem="1">Redeem ${p.points_required} pts</button>` : ''}
          </div>
        </div>
      </div>`).join('');

    document.querySelectorAll('.btn-buy-eq').forEach(btn => btn.addEventListener('click', async () => {
      try {
        const res = await api('/equipment/orders', { method: 'POST', body: { product_id: Number(btn.dataset.pid), qty: 1, redeem_deal: btn.dataset.redeem === '1' } });
        showToast(`Order placed for ${res.product_name}: ${inr(res.total_amount)}`);
        loadRewardsAndEquipment();
      } catch (err) { showToast(err.message, true); }
    }));

    $('eq-orders-list').innerHTML = orders.length ? `<table class="table table-sm mb-0"><thead><tr><th>Item</th><th>Total</th><th>Pts Used</th><th>Status</th></tr></thead><tbody>
      ${orders.map(o => `<tr><td>${o.product_name}</td><td>${inr(o.total_amount)}</td><td>${o.points_used}</td><td>${o.status}</td></tr>`).join('')}
    </tbody></table>` : '<span class="text-muted small">No equipment orders yet.</span>';

    $('rw-history-list').innerHTML = rw.history.length ? `<table class="table table-sm mb-0"><thead><tr><th>Reason</th><th>Points</th></tr></thead><tbody>
      ${rw.history.map(h => `<tr><td>${h.reason}</td><td class="${h.points >= 0 ? 'text-success' : 'text-danger'}">${h.points >= 0 ? '+' : ''}${h.points}</td></tr>`).join('')}
    </tbody></table>` : '<span class="text-muted small">No reward activity yet.</span>';
  } catch (e) { showToast(e.message, true); }
}

async function loadAdmin() {
  try {
    const [ov, users, txs, audits, agents] = await Promise.all([
      api('/admin/overview'), api('/admin/users'), api('/admin/transactions'), api('/admin/audit-logs'), api('/admin/agent-logs'),
    ]);
    $('admin-kpis').innerHTML = [
      ['Farmers', ov.total_farmers], ['Buyers', ov.total_buyers], ['Open Lots', ov.active_listings],
      ['Active Bids', ov.active_bids], ['Completed Tx', ov.completed_transactions], ['GMV', inr(ov.gmv_total)],
    ].map(([k, v]) => `<div class="col-6 col-md-2"><div class="card p-2 kpi-card"><span class="small text-muted">${k}</span><strong>${v}</strong></div></div>`).join('');

    $('admin-users-table').innerHTML = `<table class="table table-sm mb-0"><thead><tr><th>Name</th><th>Role</th><th>Verified</th><th>Active</th><th>Action</th></tr></thead><tbody>
      ${users.map(u => `<tr><td>${u.name}<div class="small text-muted">${u.phone}</div></td><td>${u.role}</td><td>${u.is_verified ? 'Yes' : 'No'}</td><td>${u.is_active ? 'Yes' : 'Suspended'}</td>
      <td><button type="button" class="btn btn-sm btn-outline-success btn-verify-user" data-uid="${u.id}" data-ver="${u.is_verified ? '0' : '1'}">${u.is_verified ? 'Unverify' : 'Verify'}</button>
      <button type="button" class="btn btn-sm btn-outline-danger btn-toggle-user" data-uid="${u.id}" data-act="${u.is_active ? '0' : '1'}">${u.is_active ? 'Suspend' : 'Restore'}</button></td></tr>`).join('')}
    </tbody></table>`;

    document.querySelectorAll('.btn-verify-user').forEach(b => b.addEventListener('click', async () => {
      await api(`/admin/users/${b.dataset.uid}`, { method: 'PATCH', body: { is_verified: b.dataset.ver === '1' } });
      loadAdmin();
    }));
    document.querySelectorAll('.btn-toggle-user').forEach(b => b.addEventListener('click', async () => {
      await api(`/admin/users/${b.dataset.uid}`, { method: 'PATCH', body: { is_active: b.dataset.act === '1' } });
      loadAdmin();
    }));

    $('admin-tx-table').innerHTML = txs.length ? `<table class="table table-sm mb-0"><thead><tr><th>#</th><th>Total</th><th>Status</th><th></th></tr></thead><tbody>
      ${txs.map(t => `<tr><td>${t.id}</td><td>${inr(t.total_amount)}</td><td>${t.status}</td>
      <td>${t.status !== 'refunded' ? `<button type="button" class="btn btn-sm btn-outline-warning btn-refund-tx" data-tx="${t.id}">Refund</button>` : ''}</td></tr>`).join('')}
    </tbody></table>` : '<span class="text-muted small">No transactions yet.</span>';

    document.querySelectorAll('.btn-refund-tx').forEach(b => b.addEventListener('click', async () => {
      await api(`/admin/transactions/${b.dataset.tx}/refund`, { method: 'POST' });
      showToast('Transaction refunded to buyer wallet.');
      loadAdmin();
    }));

    $('admin-audit-table').innerHTML = `<table class="table table-sm mb-0"><thead><tr><th>Action</th><th>Target</th><th>Details</th></tr></thead><tbody>
      ${audits.slice(0, 15).map(a => `<tr><td>${a.action}</td><td>${a.target_type} #${a.target_id || ''}</td><td class="small">${a.details || ''}</td></tr>`).join('')}
    </tbody></table>`;

    $('admin-agent-table').innerHTML = `<table class="table table-sm mb-0"><thead><tr><th>Agent</th><th>Intent</th><th>ms</th></tr></thead><tbody>
      ${agents.slice(0, 15).map(a => `<tr><td>${a.selected_agent}</td><td>${a.intent}</td><td>${a.latency_ms}</td></tr>`).join('')}
    </tbody></table>`;
  } catch (e) { showToast(e.message, true); }
}

document.addEventListener('DOMContentLoaded', async () => {
  initLanguagePicker();
  applyTranslations();
  $('list-date').value = new Date().toISOString().slice(0, 10);

  $('btn-theme').addEventListener('click', () => document.body.classList.toggle('dark-theme'));
  $('tab-otp-btn').addEventListener('click', () => switchAuthTab('otp'));
  $('tab-pw-btn').addEventListener('click', () => switchAuthTab('pw'));
  $('tab-reg-btn').addEventListener('click', () => switchAuthTab('reg'));

  let otpCountdownTimer = null;
  const requestFreshOtp = async () => {
    $('auth-error').classList.add('d-none');
    try {
      const r = await api('/auth/request-otp', { method: 'POST', body: { phone: $('otp-phone').value } });
      $('otp-step2').classList.remove('d-none');
      $('btn-verify-otp').classList.remove('d-none');
      $('btn-request-otp').textContent = 'Generate New OTP';
      $('otp-code').value = r.demo_otp || '';

      let remaining = Number(r.expires_in_seconds || 300);
      if (otpCountdownTimer) clearInterval(otpCountdownTimer);
      const renderBanner = () => {
        const mins = String(Math.floor(remaining / 60)).padStart(2, '0');
        const secs = String(remaining % 60).padStart(2, '0');
        $('otp-demo-banner').innerHTML = `Development Demo Mode: OTP is <strong>${r.demo_otp}</strong> · auto-rotates in <code>${mins}:${secs}</code>`;
      };
      renderBanner();
      otpCountdownTimer = setInterval(() => {
        remaining -= 1;
        if (remaining <= 0) {
          clearInterval(otpCountdownTimer);
          requestFreshOtp();
        } else {
          renderBanner();
        }
      }, 1000);
    } catch (e) { showAuthError(e.message); }
  };

  $('btn-request-otp').addEventListener('click', requestFreshOtp);

  $('form-otp').addEventListener('submit', async e => {
    e.preventDefault();
    try {
      const r = await api('/auth/verify-otp', { method: 'POST', body: { phone: $('otp-phone').value, otp: $('otp-code').value, preferred_language: currentLang } });
      if (otpCountdownTimer) { clearInterval(otpCountdownTimer); otpCountdownTimer = null; }
      setTokens(r.access_token, r.refresh_token);
      enterApp(r.user);
    } catch (err) { showAuthError(err.message === 'new_user' ? 'New mobile number — please use Free Registration tab.' : err.message); }
  });

  $('form-pw').addEventListener('submit', async e => {
    e.preventDefault();
    try {
      const r = await api('/auth/login', { method: 'POST', body: { phone: $('pw-phone').value, password: $('pw-pass').value } });
      setTokens(r.access_token, r.refresh_token);
      enterApp(r.user);
    } catch (err) { showAuthError(err.message); }
  });

  $('form-reg').addEventListener('submit', async e => {
    e.preventDefault();
    try {
      const r = await api('/auth/register', {
        method: 'POST',
        body: {
          name: $('reg-name').value, phone: $('reg-phone').value, role: $('reg-role').value,
          password: $('reg-pass').value, district: $('reg-district').value || null,
          email: $('reg-email').value || null, preferred_language: currentLang,
        },
      });
      setTokens(r.access_token, r.refresh_token);
      enterApp(r.user);
    } catch (err) { showAuthError(err.message); }
  });

  $('btn-logout').addEventListener('click', () => {
    setTokens('', '');
    currentUser = null;
    if (disconnectWs) { disconnectWs(); disconnectWs = null; }
    $('app-section').classList.add('d-none');
    $('auth-section').classList.remove('d-none');
    $('btn-logout').classList.add('d-none');
    $('btn-notif').classList.add('d-none');
    $('user-badge').classList.add('d-none');
  });

  document.querySelectorAll('#main-tabs .nav-link').forEach(btn => {
    btn.addEventListener('click', () => activatePanel(btn.dataset.panel));
  });

  $('btn-notif').addEventListener('click', () => $('notif-drawer').classList.toggle('d-none'));
  $('btn-read-notifs').addEventListener('click', async () => { await api('/notifications/read-all', { method: 'POST' }); loadNotifications(); });

  $('form-new-listing').addEventListener('submit', async e => {
    e.preventDefault();
    try {
      const created = await api('/listings', {
        method: 'POST',
        body: {
          crop_name: $('list-crop').value, crop_variety: $('list-variety').value || null,
          quantity: Number($('list-qty').value), unit: $('list-unit').value,
          quality_grade: $('list-grade').value, min_acceptable_price: Number($('list-min').value),
          expected_price: Number($('list-exp').value), harvest_date: $('list-date').value,
          location: $('list-loc').value, description: $('list-desc').value || null,
        },
      });
      const files = $('list-photos').files;
      if (files && files.length > 0) {
        const fd = new FormData();
        Array.from(files).slice(0, 5).forEach(f => fd.append('files', f));
        await api(`/listings/${created.id}/images`, { method: 'POST', body: fd, isForm: true });
      }
      showToast('Crop listed! +10 loyalty points credited.');
      $('form-new-listing').reset();
      $('list-date').value = new Date().toISOString().slice(0, 10);
      loadFarmerHub();
    } catch (err) { showToast(err.message, true); }
  });

  $('form-farmer-profile').addEventListener('submit', async e => {
    e.preventDefault();
    try {
      const updated = await api('/me', {
        method: 'PUT',
        body: {
          village: $('fp-village').value || null, district: $('fp-district').value || null,
          pin_code: $('fp-pin').value || null, primary_crops: $('fp-crops').value || null,
          land_area_acres: $('fp-land').value ? Number($('fp-land').value) : null,
        },
      });
      currentUser = updated;
      showToast(`Profile saved (${updated.farmer_profile?.profile_completion_pct || 100}% complete).`);
      loadFarmerHub();
    } catch (err) { showToast(err.message, true); }
  });

  $('form-market-filter').addEventListener('submit', e => { e.preventDefault(); loadMarketplace(); });
  document.querySelectorAll('.quick-topup').forEach(b => b.addEventListener('click', () => doTopup(b.dataset.amt)));
  $('form-topup').addEventListener('submit', e => { e.preventDefault(); doTopup($('topup-amt').value); $('topup-amt').value = ''; });
  $('intel-crop').addEventListener('change', loadInsights);
  $('eq-cat-filter').addEventListener('change', loadRewardsAndEquipment);

  $('form-chat').addEventListener('submit', async e => {
    e.preventDefault();
    const msg = $('chat-input').value.trim();
    if (!msg) return;
    $('chat-input').value = '';
    $('chat-log').insertAdjacentHTML('beforeend', `<div class="chat-msg user">${msg}</div>`);
    try {
      const res = await api('/agent/chat', { method: 'POST', body: { message: msg, language: currentLang } });
      lastBotReply = res.reply;
      $('chat-log').insertAdjacentHTML('beforeend', `<div class="chat-msg bot"><div class="small text-success fw-bold">${res.routed_agent}</div>${res.reply}</div>`);
      $('chat-log').scrollTop = $('chat-log').scrollHeight;
      speakText(res.reply);
      loadAssistant();
    } catch (err) { showToast(err.message, true); }
  });

  const startVoiceRecognition = () => {
    const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (!SR) {
      showToast('Browser Web Speech API not available; please type your question.', true);
      return;
    }
    const rec = new SR();
    rec.lang = BCP47_MAP[currentLang] || 'kn-IN';
    $('voice-status-badge').textContent = 'Listening...';
    $('voice-status-badge').className = 'badge bg-danger';
    rec.onresult = ev => {
      $('chat-input').value = ev.results[0][0].transcript;
      $('form-chat').dispatchEvent(new Event('submit'));
    };
    rec.onend = () => { $('voice-status-badge').textContent = 'Voice Ready'; $('voice-status-badge').className = 'badge bg-secondary'; };
    rec.onerror = () => { $('voice-status-badge').textContent = 'Voice Retry Needed'; $('voice-status-badge').className = 'badge bg-warning text-dark'; };
    rec.start();
  };

  $('btn-mic').addEventListener('click', startVoiceRecognition);
  $('btn-retry-voice').addEventListener('click', startVoiceRecognition);
  $('btn-replay-tts').addEventListener('click', () => speakText(lastBotReply));

  if (hasToken()) {
    try {
      const u = await api('/me');
      enterApp(u);
    } catch {
      setTokens('', '');
    }
  }
});
