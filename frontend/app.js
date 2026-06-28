/**
 * FitFuel AI — App Logic
 * API: http://localhost:8000
 * All schemas verified against actual FastAPI router code.
 */

'use strict';

const API = 'http://localhost:8000';
let uid = null;   // active user_id
let starVal = 0;  // current star rating

// ═══════════════════════════════════════════════════════════
//  NAVIGATION
// ═══════════════════════════════════════════════════════════

function nav(id) {
  document.querySelectorAll('.section').forEach(s => s.classList.remove('active'));
  document.querySelectorAll('.nav-links a').forEach(a => a.classList.remove('active'));
  const s = document.getElementById('s-' + id);
  if (s) s.classList.add('active');
  const a = document.querySelector(`.nav-links a[data-s="${id}"]`);
  if (a) a.classList.add('active');
  window.scrollTo({ top: 0, behavior: 'smooth' });
}

// ═══════════════════════════════════════════════════════════
//  TOAST
// ═══════════════════════════════════════════════════════════

function toast(msg, type = 'ok', ms = 3500) {
  const c = document.getElementById('toast-container');
  const el = document.createElement('div');
  el.className = `toast ${type}`;
  const ico = { ok: '✅', err: '❌', inf: 'ℹ️' };
  el.innerHTML = `<span>${ico[type] || '💬'}</span><span>${msg}</span>`;
  c.appendChild(el);
  setTimeout(() => {
    el.style.opacity = '0';
    el.style.transition = '.3s';
    setTimeout(() => el.remove(), 320);
  }, ms);
}

// ═══════════════════════════════════════════════════════════
//  BUTTON LOADING
// ═══════════════════════════════════════════════════════════

function setLoading(btn, on) {
  if (!btn) return;
  btn.disabled = on;
  btn.classList.toggle('loading', on);
}

// ═══════════════════════════════════════════════════════════
//  API FETCH HELPER
// ═══════════════════════════════════════════════════════════

async function api(path, opts = {}) {
  const res = await fetch(API + path, {
    headers: { 'Content-Type': 'application/json', ...opts.headers },
    ...opts,
  });
  let data;
  try { data = await res.json(); } catch { data = {}; }
  if (!res.ok) {
    if (Array.isArray(data.detail)) {
      throw new Error(data.detail.map(e => e.msg || e.message).join('; '));
    }
    throw new Error(data.detail || data.error || `HTTP ${res.status}`);
  }
  return data;
}

function esc(str) {
  return String(str || '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/\n/g, '<br/>');
}

// ═══════════════════════════════════════════════════════════
//  STATUS CHECK + DASHBOARD
// ═══════════════════════════════════════════════════════════

async function checkStatus() {
  const dot = document.getElementById('status-dot');
  const lbl = document.getElementById('status-label');
  try {
    await api('/health');
    dot.className = 'status-dot on';
    lbl.textContent = 'API Online';
    loadDashboard();
  } catch {
    dot.className = 'status-dot off';
    lbl.textContent = 'API Offline';
  }
}

async function loadDashboard() {
  try {
    const d = await api('/');
    const pick = (str) => (str || '').split(' ')[0] || '—';
    document.getElementById('d-foods').textContent   = pick(d.models?.nutrition_db);
    document.getElementById('d-medical').textContent = pick(d.models?.medical_db);
    document.getElementById('d-multi').textContent   = pick(d.models?.multicountry_db);
    document.getElementById('d-version').textContent = d.version || '—';
    document.getElementById('d-embed').textContent   = d.models?.embedding || '—';
    document.getElementById('d-llm').textContent     = d.models?.llm || '—';
  } catch (e) { console.warn('Dashboard:', e.message); }
}

function buildEndpoints() {
  const eps = [
    ['GET',  '/',                        'var(--neon)',   'Health check'],
    ['GET',  '/health',                  'var(--neon)',   'Liveness probe'],
    ['POST', '/profile',                 'var(--blue)',   'Create profile'],
    ['GET',  '/profile/{id}',            'var(--blue)',   'Get profile'],
    ['PATCH','/profile/{id}',            'var(--blue)',   'Update profile'],
    ['DELETE','/profile/{id}',           'var(--red)',    'Delete profile'],
    ['POST', '/profile/{id}/rate',       'var(--orange)', 'Rate a food'],
    ['GET',  '/profile/{id}/recommendations','var(--purple)','CF recommendations'],
    ['POST', '/chat',                    'var(--neon)',   'AI conversation'],
    ['GET',  '/chat/history/{id}',       'var(--t2)',     'Get chat history'],
    ['DELETE','/chat/history/{id}',      'var(--red)',    'Clear history'],
    ['POST', '/meal-plan',               'var(--orange)', 'Generate meal plan'],
    ['POST', '/nutrition-info/search',   'var(--purple)', 'Semantic food search'],
    ['GET',  '/nutrition-info',          'var(--purple)', 'Quick search'],
    ['GET',  '/nutrition-info/{name}',   'var(--purple)', 'USDA food lookup'],
  ];
  const g = document.getElementById('endpoints-grid');
  if (!g) return;
  g.innerHTML = eps.map(([method, path, color, desc]) => `
    <div class="ep-card">
      <div class="ep-method" style="color:${color}">${method}</div>
      <div class="ep-path">${path}</div>
      <div class="ep-desc">${desc}</div>
    </div>`).join('');
}

function buildMedicalPills() {
  const conds = ['diabetes','hypertension','heart_disease','obesity','kidney_disease','celiac','ibs'];
  const el = document.getElementById('pills-medical');
  if (!el) return;
  el.innerHTML = conds.map(c => `
    <span class="pill" data-v="${c}" onclick="togglePill(this)">🩺 ${c.replace('_',' ')}</span>`
  ).join('');
}

function buildDietPills() {
  const prefs = ['vegetarian','vegan','gluten_free','halal','kosher','low_carb','keto','paleo'];
  const el = document.getElementById('pills-diet');
  if (!el) return;
  el.innerHTML = prefs.map(p => `
    <span class="pill" data-v="${p}" onclick="togglePill(this)">🥗 ${p.replace('_',' ')}</span>`
  ).join('');
}

function buildChatSuggestions() {
  const suggestions = [
    'What foods are good for diabetes?',
    'Low sodium meals for hypertension',
    'High protein vegetarian options',
    'Egyptian breakfast ideas',
    'ما هي الأطعمة المناسبة للسكري؟',
    'मधुमेह के लिए अच्छे खाद्य पदार्थ',
  ];
  const el = document.getElementById('chat-suggestions');
  if (!el) return;
  el.innerHTML = suggestions.map(s => `
    <button class="sugg-btn" onclick="useSuggestion(this)">${s}</button>`
  ).join('');
}

function buildQuickPills() {
  const terms = ['High Protein','Low Carb','Vegetarian','Diabetic friendly','Egyptian foods','Indian dishes','Nuts and Seeds','Dairy','Vegan'];
  const el = document.getElementById('quick-pills');
  if (!el) return;
  el.innerHTML = terms.map(t => `
    <span class="qpill" onclick="quickSearch('${t}')">${t}</span>`
  ).join('');
}

function togglePill(el) { el.classList.toggle('on'); }

function useSuggestion(btn) {
  document.getElementById('chat-input').value = btn.textContent;
}

// ═══════════════════════════════════════════════════════════
//  PROFILE — CREATE
// ═══════════════════════════════════════════════════════════

function switchTab(t) {
  document.querySelectorAll('.tab-btn').forEach(b => b.classList.remove('active'));
  document.getElementById('tab-' + t).classList.add('active');
  document.getElementById('panel-create').style.display = t === 'create' ? 'block' : 'none';
  document.getElementById('panel-load').style.display   = t === 'load'   ? 'block' : 'none';
}

async function createProfile() {
  const btn  = document.getElementById('btn-create');
  const name = document.getElementById('pf-name').value.trim();
  const age  = parseInt(document.getElementById('pf-age').value);
  if (!name) { toast('Enter your name', 'err'); return; }
  if (!age || age < 1 || age > 120) { toast('Enter a valid age (1–120)', 'err'); return; }

  const weight = parseFloat(document.getElementById('pf-weight').value) || undefined;
  const height = parseFloat(document.getElementById('pf-height').value) || undefined;
  const country  = document.getElementById('pf-country').value;
  const language = document.getElementById('pf-lang').value;
  const conditions = [...document.querySelectorAll('#pills-medical .pill.on')].map(p => p.dataset.v);
  const prefs      = [...document.querySelectorAll('#pills-diet .pill.on')].map(p => p.dataset.v);
  const allergies  = document.getElementById('pf-allergies').value.split(',').map(s => s.trim()).filter(Boolean);

  setLoading(btn, true);
  try {
    const body = { name, age, country, language, medical_conditions: conditions, dietary_preferences: prefs, allergies };
    if (weight) body.weight_kg = weight;
    if (height) body.height_cm = height;

    const data = await api('/profile', { method: 'POST', body: JSON.stringify(body) });
    setActiveUser(data.user_id);
    showProfileCard(data);
    toast(`Welcome, ${data.name}! Profile created 💪`, 'ok');
  } catch(e) {
    toast('Create failed: ' + e.message, 'err');
    console.error(e);
  } finally { setLoading(btn, false); }
}

// ═══════════════════════════════════════════════════════════
//  PROFILE — LOAD
// ═══════════════════════════════════════════════════════════

async function loadProfile() {
  const btn = document.getElementById('btn-load');
  const id  = document.getElementById('pf-uid-load').value.trim();
  if (!id) { toast('Enter a User ID', 'err'); return; }
  setLoading(btn, true);
  try {
    const data = await api(`/profile/${id}`);
    setActiveUser(data.user_id);
    showProfileCard(data);
    toast(`Profile loaded: ${data.name}`, 'inf');
  } catch(e) {
    toast('Load failed: ' + e.message, 'err');
  } finally { setLoading(btn, false); }
}

// ═══════════════════════════════════════════════════════════
//  PROFILE — DISPLAY
// ═══════════════════════════════════════════════════════════

const FLAGS = { US:'🇺🇸', GB:'🇬🇧', IN:'🇮🇳', EG:'🇪🇬' };

function setActiveUser(id) {
  uid = id;
  // Auto-fill user ID fields across all sections
  ['chat-uid', 'mp-uid'].forEach(elId => {
    const el = document.getElementById(elId);
    if (el) el.value = id;
  });
  const badge = document.getElementById('chat-uid-badge');
  if (badge) { badge.textContent = id; badge.style.display = 'block'; }
  document.getElementById('rating-card').style.display = 'block';
  document.getElementById('reco-card').style.display   = 'block';
}

function showProfileCard(d) {
  const el = document.getElementById('profile-card');
  const flag = FLAGS[d.country] || '🌍';
  const meds = (d.medical_conditions || []).map(c =>
    `<span class="ptag ptag-med">🩺 ${c.replace('_',' ')}</span>`).join('');
  const diets = (d.dietary_preferences || []).map(p =>
    `<span class="ptag ptag-diet">🥗 ${p.replace('_',' ')}</span>`).join('');
  const allergies = (d.allergies || []).map(a =>
    `<span class="ptag ptag-med">⚠️ ${a}</span>`).join('');

  el.innerHTML = `
    <div class="p-avatar">${flag}</div>
    <div class="p-name">${esc(d.name)}</div>
    <div class="p-uid">ID: ${d.user_id}</div>
    <div style="margin-bottom:10px;">
      <span class="ptag ptag-info">📍 ${d.country}</span>
      <span class="ptag ptag-info">🗣️ ${(d.language||'en').toUpperCase()}</span>
      ${d.age ? `<span class="ptag ptag-info">🎂 Age ${d.age}</span>` : ''}
      ${d.weight_kg ? `<span class="ptag ptag-info">⚖️ ${d.weight_kg}kg</span>` : ''}
    </div>
    ${meds ? `<div style="margin-bottom:8px;">${meds}</div>` : ''}
    ${diets ? `<div style="margin-bottom:8px;">${diets}</div>` : ''}
    ${allergies ? `<div style="margin-bottom:8px;">${allergies}</div>` : ''}
    <div style="margin-top:8px;font-size:12px;color:var(--t3);">
      Queries: ${d.total_queries || 0} &nbsp;·&nbsp;
      Created: ${d.created_at ? d.created_at.split('T')[0] : '—'}
    </div>
    <div class="uid-copy-btn" onclick="copyUID('${d.user_id}')">
      📋 Copy User ID &nbsp;<code style="font-size:10px;opacity:.65">${d.user_id}</code>
    </div>`;
}

function copyUID(id) {
  navigator.clipboard.writeText(id)
    .then(() => toast('User ID copied!', 'ok'))
    .catch(() => toast('Copy failed. ID: ' + id, 'inf', 6000));
}

// ═══════════════════════════════════════════════════════════
//  PROFILE — RATE A FOOD
// ═══════════════════════════════════════════════════════════

function setStar(v) {
  starVal = v;
  document.getElementById('rate-val').value = v;
  document.querySelectorAll('.star').forEach((s, i) => {
    s.classList.toggle('lit', i < v);
  });
}

async function rateFood() {
  const btn = document.getElementById('btn-rate');
  const id  = uid;
  if (!id) { toast('Load a profile first', 'err'); return; }
  const food  = document.getElementById('rate-food').value.trim();
  const group = document.getElementById('rate-group').value.trim() || 'General';
  const rating = starVal;
  if (!food) { toast('Enter a food name', 'err'); return; }
  if (rating < 1) { toast('Select a star rating', 'err'); return; }

  setLoading(btn, true);
  try {
    const data = await api(`/profile/${id}/rate`, {
      method: 'POST',
      body: JSON.stringify({ food_name: food, rating, food_group: group }),
    });
    toast(`Rated "${food}" ${data.data?.stars || rating + '★'} — recommendation engine updated!`, 'ok');
    document.getElementById('rate-food').value = '';
    setStar(0);
  } catch(e) {
    toast('Rating failed: ' + e.message, 'err');
  } finally { setLoading(btn, false); }
}

// ═══════════════════════════════════════════════════════════
//  PROFILE — CF RECOMMENDATIONS
// ═══════════════════════════════════════════════════════════

async function getRecommendations() {
  const btn = document.getElementById('btn-reco');
  const id  = uid;
  if (!id) { toast('Load a profile first', 'err'); return; }
  setLoading(btn, true);
  try {
    const data = await api(`/profile/${id}/recommendations`);
    const recs = data.data?.recommendations || [];
    const el = document.getElementById('reco-list');
    if (!recs.length) {
      el.innerHTML = `<p style="font-size:13px;color:var(--t3);">${data.message || 'Rate more foods to get recommendations.'}</p>`;
    } else {
      el.innerHTML = recs.map(r => `
        <div class="reco-item">
          <div class="reco-name">🍽️ ${esc(r.food || r)}</div>
          ${r.score ? `<div class="reco-score">${(r.score*100).toFixed(0)}% match</div>` : ''}
        </div>`).join('');
    }
  } catch(e) {
    toast('Recs failed: ' + e.message, 'err');
  } finally { setLoading(btn, false); }
}

// ═══════════════════════════════════════════════════════════
//  CHAT
// ═══════════════════════════════════════════════════════════

async function sendChat() {
  const btn   = document.getElementById('btn-send');
  const input = document.getElementById('chat-input');
  const chatUid = document.getElementById('chat-uid').value.trim() || uid;
  const msg   = input.value.trim();

  if (!chatUid) { toast('Enter a User ID in the sidebar, or create a profile first', 'err'); return; }
  if (!msg)     { toast('Type a message first', 'err'); return; }

  addBubble('user', esc(msg));
  input.value = '';
  input.style.height = 'auto';
  showTyping(true);
  setLoading(btn, true);

  try {
    const data = await api('/chat', {
      method: 'POST',
      body: JSON.stringify({ user_id: chatUid, message: msg }),
    });
    showTyping(false);

    // Build AI response with extras
    let html = esc(data.answer || 'No response received.');

    // Confidence badge
    if (data.confidence_score != null) {
      const pct = Math.round(data.confidence_score * 100);
      const color = pct >= 80 ? 'var(--neon)' : pct >= 55 ? 'var(--blue)' : 'var(--orange)';
      html += `<div class="conf-badge" style="color:${color};">⚡ Confidence: ${pct}% (${data.confidence_level || ''})</div>`;
    }

    // Language detected
    if (data.detected_language && data.detected_language !== 'en') {
      html += `<div style="font-size:11px;color:var(--t3);margin-top:4px;">🌐 Language: ${data.detected_language}</div>`;
    }

    // Foods used
    if (data.foods_used?.length) {
      html += `<div style="margin-top:10px;font-size:12px;color:var(--t2);margin-bottom:4px;">📋 Referenced foods:</div>`;
      html += data.foods_used.map(f =>
        `<span class="food-ref-badge">🥗 ${esc(f.name)} ${f.calories ? `· ${Math.round(f.calories)} kcal` : ''}</span>`
      ).join('');
    }

    addBubble('ai', html);
  } catch(e) {
    showTyping(false);
    addBubble('ai', `❌ Error: ${esc(e.message)}`);
  } finally { setLoading(btn, false); }
}

function addBubble(role, html) {
  const msgs   = document.getElementById('chat-messages');
  const typing = document.getElementById('chat-typing');
  const div    = document.createElement('div');
  div.className = `bubble ${role}`;
  const now = new Date().toLocaleTimeString([], { hour:'2-digit', minute:'2-digit' });
  div.innerHTML = `
    <div class="bubble-body">${html}</div>
    <div class="bubble-meta">${role === 'ai' ? '🤖 FitFuel AI' : '👤 You'} · ${now}</div>`;
  msgs.insertBefore(div, typing);
  msgs.scrollTop = msgs.scrollHeight;
}

function showTyping(on) {
  const el = document.getElementById('chat-typing');
  el.classList.toggle('on', on);
  document.getElementById('chat-messages').scrollTop = 99999;
}

// Chat history
async function loadHistory() {
  const btn = document.getElementById('btn-load-history');
  const chatUid = document.getElementById('chat-uid').value.trim() || uid;
  if (!chatUid) { toast('Enter a User ID first', 'err'); return; }
  setLoading(btn, true);
  try {
    const data = await api(`/chat/history/${chatUid}`);
    const history = data.data?.history || [];
    if (!history.length) {
      toast('No conversation history found', 'inf');
    } else {
      // Clear and replay history
      const msgs = document.getElementById('chat-messages');
      const typing = document.getElementById('chat-typing');
      // Remove existing bubbles (keep typing indicator)
      [...msgs.querySelectorAll('.bubble')].forEach(b => b.remove());
      history.forEach(turn => {
        addBubble(turn.role === 'user' ? 'user' : 'ai', esc(turn.content));
      });
      toast(`Loaded ${history.length} turns`, 'ok');
    }
  } catch(e) {
    toast('History failed: ' + e.message, 'err');
  } finally { setLoading(btn, false); }
}

async function clearHistory() {
  const btn = document.getElementById('btn-clear-history');
  const chatUid = document.getElementById('chat-uid').value.trim() || uid;
  if (!chatUid) { toast('Enter a User ID first', 'err'); return; }
  setLoading(btn, true);
  try {
    await api(`/chat/history/${chatUid}`, { method: 'DELETE' });
    // Clear UI bubbles
    const msgs = document.getElementById('chat-messages');
    [...msgs.querySelectorAll('.bubble')].forEach(b => b.remove());
    toast('Conversation history cleared', 'ok');
  } catch(e) {
    toast('Clear failed: ' + e.message, 'err');
  } finally { setLoading(btn, false); }
}

// ═══════════════════════════════════════════════════════════
//  MEAL PLAN
// ═══════════════════════════════════════════════════════════

async function generateMealPlan() {
  const btn   = document.getElementById('btn-genplan');
  const mpUid = document.getElementById('mp-uid').value.trim() || uid;
  const days  = parseInt(document.getElementById('mp-days').value) || 3;
  const kcal  = parseInt(document.getElementById('mp-kcal').value) || 2000;
  const snacks = document.getElementById('mp-snacks').checked;

  if (!mpUid) { toast('Enter a User ID or create a profile first', 'err'); return; }
  if (kcal < 800 || kcal > 5000) { toast('Calorie target must be 800–5000', 'err'); return; }

  setLoading(btn, true);
  document.getElementById('meal-results').innerHTML = skeletonDays(days);
  document.getElementById('plan-summary').style.display = 'none';

  try {
    const data = await api('/meal-plan', {
      method: 'POST',
      body: JSON.stringify({ user_id: mpUid, days, calorie_target: kcal, include_snacks: snacks }),
    });
    renderMealPlan(data);
    toast(`${days}-day meal plan ready! 🥗`, 'ok');
  } catch(e) {
    document.getElementById('meal-results').innerHTML = `
      <div class="empty-state">
        <div class="empty-icon">⚠️</div>
        <div class="empty-title">Generation Failed</div>
        <div class="empty-desc">${esc(e.message)}</div>
      </div>`;
    toast('Meal plan error: ' + e.message, 'err');
    console.error(e);
  } finally { setLoading(btn, false); }
}

function skeletonDays(n) {
  return Array.from({ length: n }, () => `
    <div class="day-card">
      <div class="day-hdr">
        <div class="skel" style="width:80px;height:26px;border-radius:5px;"></div>
        <div class="skel" style="width:130px;height:18px;border-radius:5px;"></div>
      </div>
      <div style="padding:18px 22px;">
        ${Array.from({ length: 3 }, () =>
          `<div class="skel" style="height:13px;margin-bottom:10px;border-radius:4px;"></div>`
        ).join('')}
      </div>
    </div>`).join('');
}

const MEAL_EMOJIS = { breakfast:'🌅', lunch:'☀️', dinner:'🌙', snack:'🍎' };
const MEAL_CLASS  = { breakfast:'mb-breakfast', lunch:'mb-lunch', dinner:'mb-dinner', snack:'mb-snack' };

function renderMealPlan(data) {
  const el = document.getElementById('meal-results');
  if (!data.days?.length) {
    el.innerHTML = `<div class="empty-state"><div class="empty-icon">📋</div><div class="empty-title">No Plan Generated</div></div>`;
    return;
  }

  el.innerHTML = data.days.map(day => {
    const meals = day.meals || [];
    const mealsHTML = meals.map(meal => {
      const type  = (meal.meal_type || 'lunch').toLowerCase();
      const emoji = MEAL_EMOJIS[type] || '🍽️';
      const cls   = MEAL_CLASS[type]  || 'mb-lunch';
      const foods = (meal.foods || []).map(f => {
        const name  = f.name || f.name_local || '?';
        const kcal  = f.calories ? `<small>· ${Math.round(f.calories)} kcal/100g</small>` : '';
        return `<div class="mfood">${esc(name)} ${kcal}</div>`;
      }).join('') || `<div class="mfood">Balanced meal</div>`;

      return `
        <div class="meal-row">
          <div><div class="meal-badge ${cls}">${emoji} ${type}</div></div>
          <div class="meal-foods-list">${foods}</div>
          <div class="meal-kcal-lbl">${meal.total_kcal ? Math.round(meal.total_kcal)+' kcal' : ''}</div>
        </div>`;
    }).join('');

    const macros = day.macros ? Object.entries(day.macros).map(([k,v]) =>
      `<div class="macro-chip"><strong>${Math.round(v)}g</strong>${k.replace(/_g$/,'').replace('_',' ')}</div>`
    ).join('') : '';

    return `
      <div class="day-card">
        <div class="day-hdr" onclick="this.closest('.day-card').classList.toggle('collapsed')">
          <div>
            <div class="day-title">Day ${day.day}</div>
            <div class="day-date">${day.date_label || ''}</div>
          </div>
          <div class="day-kcal">
            <div class="val">${Math.round(day.total_kcal || 0)}</div>
            <div class="lbl">kcal total</div>
          </div>
        </div>
        <div class="day-body">
          ${mealsHTML}
          ${macros ? `<div class="macros-row">${macros}</div>` : ''}
        </div>
      </div>`;
  }).join('');

  // Summary card
  const summary = document.getElementById('plan-summary');
  const sc = document.getElementById('plan-summary-content');
  sc.innerHTML = `
    <div class="summary-row"><span class="sk">Days planned</span><span class="sv">${data.days.length}</span></div>
    <div class="summary-row"><span class="sk">Avg daily kcal</span><span class="sv">${data.avg_daily_kcal} kcal</span></div>
    ${data.notes ? `<div style="font-size:12px;color:var(--t2);margin-top:12px;line-height:1.55;">${esc(data.notes)}</div>` : ''}`;
  summary.style.display = 'block';
}

// ═══════════════════════════════════════════════════════════
//  NUTRITION SEARCH
// ═══════════════════════════════════════════════════════════

async function searchNutrition() {
  const btn   = document.getElementById('btn-search');
  const query = document.getElementById('nutr-q').value.trim();
  if (!query) { toast('Type something to search', 'err'); return; }

  setLoading(btn, true);
  document.getElementById('foods-grid').innerHTML =
    Array.from({ length: 8 }, () =>
      `<div class="food-card skel" style="height:230px;"></div>`).join('');

  try {
    // POST /nutrition-info/search → { query, results: [NutritionInfoResponse], count }
    const data = await api('/nutrition-info/search', {
      method: 'POST',
      body: JSON.stringify({ query, top_k: 9 }),
    });
    renderFoods(data.results || []);
  } catch(e) {
    document.getElementById('foods-grid').innerHTML = `
      <div class="empty-state" style="grid-column:1/-1;">
        <div class="empty-icon">⚠️</div>
        <div class="empty-title">Search Failed</div>
        <div class="empty-desc">${esc(e.message)}</div>
      </div>`;
    toast('Search error: ' + e.message, 'err');
  } finally { setLoading(btn, false); }
}

function quickSearch(term) {
  document.getElementById('nutr-q').value = term;
  searchNutrition();
}

function foodEmoji(name, group) {
  const n = ((name || '') + ' ' + (group || '')).toLowerCase();
  if (/fish|salmon|tuna|tilapia|cod/.test(n)) return '🐟';
  if (/chicken|turkey|poultry/.test(n))       return '🍗';
  if (/beef|pork|lamb|kofta|meat/.test(n))    return '🥩';
  if (/egg/.test(n))                           return '🥚';
  if (/milk|cheese|yogurt|kefir|dairy/.test(n)) return '🥛';
  if (/bread|pita|roti|bagel|baladi|tortilla/.test(n)) return '🍞';
  if (/rice|quinoa|oat|barley|bulgur|couscous|millet/.test(n)) return '🌾';
  if (/apple|banana|berry|orange|fruit|mango/.test(n)) return '🍎';
  if (/nut|almond|pistachio|peanut|cashew|pecan|walnut/.test(n)) return '🥜';
  if (/oil|butter|ghee|tahini/.test(n))        return '🫙';
  if (/bean|lentil|dal|hummus|fava|ful|chana|legume/.test(n)) return '🫘';
  if (/vegetable|tomato|spinach|broccoli|molokhia|pea/.test(n)) return '🥦';
  if (/chocolate|candy|sugar|honey|maple|basbousa/.test(n)) return '🍯';
  if (/coffee|tea|juice|beverage|soymilk|kefir/.test(n)) return '🍵';
  if (/seed|chia|flax|sesame|hemp|sunflower|pumpkin/.test(n)) return '🌻';
  return '🥗';
}

function renderFoods(foods) {
  const el = document.getElementById('foods-grid');
  if (!foods.length) {
    el.innerHTML = `
      <div class="empty-state" style="grid-column:1/-1;">
        <div class="empty-icon">🔍</div>
        <div class="empty-title">No Results</div>
        <div class="empty-desc">Try different keywords like "high protein" or "Egyptian foods"</div>
      </div>`;
    return;
  }

  el.innerHTML = foods.map(f => {
    // NutritionInfoResponse: name, name_local, country, food_group,
    // calories, protein_g, carbs_g, fat_g, fiber_g, sodium_mg, sugar_g,
    // is_vegetarian, is_vegan, is_gluten_free, data_source, similarity
    const kcal    = f.calories  != null ? Math.round(f.calories)            : '—';
    const protein = f.protein_g != null ? (Math.round(f.protein_g * 10)/10) : '—';
    const carbs   = f.carbs_g   != null ? (Math.round(f.carbs_g   * 10)/10) : '—';
    const fat     = f.fat_g     != null ? (Math.round(f.fat_g     * 10)/10) : '—';
    const fiber   = f.fiber_g   != null ? (Math.round(f.fiber_g   * 10)/10) : '—';
    const sim     = f.similarity != null ? Math.round(f.similarity * 100)   : null;
    const emoji   = foodEmoji(f.name, f.food_group);

    const badges = [
      f.is_vegetarian ? `<span class="fbadge fbadge-veg">🥬 Vegetarian</span>` : '',
      f.is_vegan      ? `<span class="fbadge fbadge-veg">🌱 Vegan</span>`      : '',
      f.is_gluten_free? `<span class="fbadge fbadge-gf">✓ Gluten-free</span>` : '',
      f.country       ? `<span class="fbadge fbadge-ctry">${f.country}</span>` : '',
    ].filter(Boolean).join('');

    return `
      <div class="food-card">
        <span class="food-emoji">${emoji}</span>
        <div class="food-name">${esc(f.name || '?')}</div>
        ${f.name_local ? `<div class="food-local">${esc(f.name_local)}</div>` : ''}
        <div class="food-group">${esc(f.food_group || 'Food')}</div>
        ${badges ? `<div class="food-badges">${badges}</div>` : ''}
        <div class="kcal-row">
          <span class="kcal-num">${kcal}</span>
          <span class="kcal-unit">kcal/100g</span>
        </div>
        <div class="macro-grid">
          <div class="macro-item">
            <div class="macro-val" style="color:var(--blue)">${protein}</div>
            <div class="macro-lbl">Protein g</div>
          </div>
          <div class="macro-item">
            <div class="macro-val" style="color:var(--neon)">${carbs}</div>
            <div class="macro-lbl">Carbs g</div>
          </div>
          <div class="macro-item">
            <div class="macro-val" style="color:var(--orange)">${fat}</div>
            <div class="macro-lbl">Fat g</div>
          </div>
          <div class="macro-item">
            <div class="macro-val" style="color:var(--purple)">${fiber}</div>
            <div class="macro-lbl">Fiber g</div>
          </div>
        </div>
        ${sim != null ? `
          <div class="relevance-row">
            <div class="rel-header"><span>Relevance</span><span>${sim}%</span></div>
            <div class="rel-bar"><div class="rel-fill" style="width:${sim}%"></div></div>
          </div>` : ''}
      </div>`;
  }).join('');
}

// ═══════════════════════════════════════════════════════════
//  INIT
// ═══════════════════════════════════════════════════════════

document.addEventListener('DOMContentLoaded', () => {
  // Build dynamic content
  buildEndpoints();
  buildMedicalPills();
  buildDietPills();
  buildChatSuggestions();
  buildQuickPills();

  // Chat: Enter to send, auto-resize
  const chatInput = document.getElementById('chat-input');
  chatInput.addEventListener('keydown', e => {
    if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); sendChat(); }
  });
  chatInput.addEventListener('input', function() {
    this.style.height = 'auto';
    this.style.height = Math.min(this.scrollHeight, 110) + 'px';
  });

  // Nutrition: Enter to search
  document.getElementById('nutr-q').addEventListener('keydown', e => {
    if (e.key === 'Enter') searchNutrition();
  });

  // Status check
  checkStatus();
  setInterval(checkStatus, 30000);

  // Default section
  nav('home');
});
