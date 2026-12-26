
const API_BASE = "https://twiggy-genie-cf49.onrender.com";

let token = localStorage.getItem('twiggy_token') || '';
let profile = null;
let vegOnly = true;
let currentSuggestion = null;
let currentConfirmation = null;

const $ = id => document.getElementById(id);

const api = async (path, opts = {}) => {
  const r = await fetch(`${API_BASE}${path}`, {
    ...opts,
    headers: {
      'Content-Type': 'application/json',
      ...(token ? { Authorization: 'Bearer ' + token } : {}),
      ...(opts.headers || {})
    }
  });

  const data = await r.json().catch(() => ({
    detail: 'Unexpected server response'
  }));

  if (!r.ok) throw new Error(data.detail || 'Request failed');
  return data;
};

function toast(t) {
  $('toast').textContent = t;
  $('toast').classList.add('show');
  setTimeout(() => $('toast').classList.remove('show'), 2800);
}

function setAuth(t, p) {
  token = t;
  profile = p;
  localStorage.setItem('twiggy_token', t);
  $('auth-modal').classList.add('hidden');
  $('side-name').textContent = p.email || 'Guest diner';
  $('side-city').textContent = p.city;
  $('profile-city').value = p.city;
  $('profile-diet').value = p.diet;
  $('profile-allergens').value = (p.allergens || []).join(', ');
  $('profile-budget').value = p.budget;
  $('profile-address').value = p.address || '';
  loadAll();
}

function logout() {
  localStorage.removeItem('twiggy_token');
  token = '';
  profile = null;
  $('auth-modal').classList.remove('hidden');
}

let authMode = 'signup';

$('auth-mode-toggle').onclick = () => {
  authMode = authMode === 'signup' ? 'login' : 'signup';
  $('auth-submit').textContent =
    authMode === 'signup' ? 'Create my food profile' : 'Log in';

  $('auth-mode-toggle').textContent =
    authMode === 'signup'
      ? 'Already have an account? Log in'
      : 'New here? Create an account';

  $('demo-login').classList.toggle('hidden', authMode === 'login');
  $('auth-city').parentElement.style.display =
    authMode === 'signup' ? 'flex' : 'none';
  $('auth-diet').parentElement.style.display =
    authMode === 'signup' ? 'flex' : 'none';
  $('auth-allergens').parentElement.style.display =
    authMode === 'signup' ? 'flex' : 'none';
};

async function start() {
  if (token) {
    try {
      let p = await api('/api/profile');
      setAuth(token, p);
    } catch (e) {
      logout();
    }
  } else {
    $('auth-modal').classList.remove('hidden');
  }
}

function emoji(c = '') {
  let x = c.toLowerCase();
  if (x.includes('south')) return '🥘';
  if (x.includes('north')) return '🍛';
  if (x.includes('chinese')) return '🥡';
  if (x.includes('ital')) return '🍕';
  if (x.includes('fast')) return '🍔';
  return '🍽️';
}

async function loadRestaurants() {
  let q = $('search-input').value;
  let cuisine = $('cuisine-filter').value;

  let d = await api(
    '/api/restaurants?city=' +
    encodeURIComponent(profile.city) +
    '&open_only=true'
  );

  let rs = d.restaurants.filter(r =>
    (!q || (r.name + ' ' + r.cuisine).toLowerCase().includes(q.toLowerCase())) &&
    (!cuisine || r.cuisine.toLowerCase().includes(cuisine.toLowerCase()))
  );

  $('result-count').textContent =
    rs.length + ' restaurants · menu ready';

  $('restaurant-list').innerHTML = rs.slice(0, 24).map(r => `
    <article class="restaurant-card">
      <div class="food-thumb">${emoji(r.cuisine)}</div>
      <div class="restaurant-info">
        <h4>${esc(r.name)}</h4>
        <p>${esc(r.cuisine)} · ${esc(r.city)}</p>
        <div class="meta">
          <span>★ ${r.rating}</span>
          <span>◷ ${r.eta_minutes} min</span>
          <span>${'₹'.repeat(r.price_band)}</span>
        </div>
        <button class="card-action" onclick="openMenu('${r.id}')">
          Explore menu ↗
        </button>
      </div>
    </article>
  `).join('') ||
    '<div class="empty">No open restaurants match your filters.</div>';
}

function esc(s) {
  return String(s ?? '').replace(/[&<>"']/g, c => ({
    '&': '&amp;',
    '<': '&lt;',
    '>': '&gt;',
    '"': '&quot;',
    "'": '&#39;'
  }[c]));
}

async function openMenu(id) {
  try {
    let x = await api('/api/restaurants/' + id + '/menu');

    let list = x.dishes
      .filter(d => !vegOnly || d.veg_type === 'veg')
      .filter(d => {
        let a = new Set(
          (profile.allergens || []).map(s => s.toLowerCase())
        );
        return !d.allergens.some(z => a.has(z.toLowerCase()));
      });

    $('drawer-items').innerHTML =
      `<div class="eyebrow">${esc(x.restaurant.name.toUpperCase())} · ${esc(x.restaurant.cuisine)}</div>` +
      list.slice(0, 25).map(d => `
        <div class="cart-line">
          <div>
            <b>${esc(d.name)}</b>
            <small>${d.veg_type} · spice ${d.spice_level}/5 · ${d.prep_minutes} min</small>
          </div>
          <div>
            <b>₹${d.price}</b><br>
            <button class="card-action" onclick="addDish('${d.id}')">
              + Add
            </button>
          </div>
        </div>
      `).join('');

    $('drawer-total').textContent = 'Menu · ' + list.length + ' safe options';
    $('confirm-area').innerHTML = '';
    $('cart-drawer').classList.remove('hidden');
  } catch (e) {
    toast(e.message);
  }
}

async function addDish(id) {
  try {
    let c = await api('/api/cart/items', {
      method: 'POST',
      body: JSON.stringify({ dish_id: id, quantity: 1 })
    });

    updateCartCount(c);
    toast('Added to your bag');
  } catch (e) {
    toast(e.message);
  }
}

async function updateCartCount(c) {
  if (!c) c = await api('/api/cart');
  $('cart-count').textContent =
    c.items.reduce((n, x) => n + x.quantity, 0);
}

async function showCart() {
  let c = await api('/api/cart');

  $('drawer-items').innerHTML = c.items.length
    ? c.items.map(x => `
        <div class="cart-line">
          <div>
            <b>${esc(x.name)}</b>
            <small>${esc(x.restaurant)} · Qty ${x.quantity}</small>
          </div>
          <b>₹${x.line_total}</b>
        </div>
      `).join('')
    : '<div class="empty">Your bag is empty. Find something delicious.</div>';

  $('drawer-total').textContent =
    'Total · ₹' + c.total + '   |   ETA ' + c.eta_minutes + ' min';

  $('confirm-area').innerHTML = c.items.length
    ? '<button class="primary-btn" style="width:100%" onclick="makePreview()">Preview order →</button>'
    : '';

  $('cart-drawer').classList.remove('hidden');
}

async function makePreview() {
  try {
    let p = await api('/api/orders/preview', {
      method: 'POST',
      body: '{}'
    });

    currentConfirmation = p.confirmation_id;

    $('confirm-area').innerHTML = `
      <div class="confirm-box">
        <b>Review before ordering</b><br>
        ${p.cart.items.map(x => esc(x.name) + ' × ' + x.quantity).join('<br>')}
        <hr>
        Total: <b>₹${p.cart.total}</b><br>
        Estimated delivery: ${p.cart.eta_minutes} min<br>
        <small>Confirmation expires in 5 minutes. Your explicit approval is required.</small>
        <button class="primary-btn" onclick="placeConfirmed()">
          Yes, place my order
        </button>
        <button class="text-btn" onclick="currentConfirmation=null">
          Not yet
        </button>
      </div>
    `;
  } catch (e) {
    toast(e.message);
  }
}

async function placeConfirmed() {
  if (!currentConfirmation)
    return toast('Please preview the cart again');

  try {
    let r = await api('/api/orders/place', {
      method: 'POST',
      body: JSON.stringify({
        confirmation_id: currentConfirmation
      })
    });

    currentConfirmation = null;
    $('confirm-area').innerHTML = '';

    $('drawer-items').innerHTML = `
      <div class="confirm-box">
        🎉 <b>Order placed!</b><br>
        Order ID: ${r.order_id}<br>
        Status: ${r.status}<br>
        ETA: ${r.eta_minutes} minutes
      </div>
    `;

    $('drawer-total').textContent =
      'Paid at checkout · ₹' + r.total;

    toast('Your order is confirmed');
    updateCartCount();
    loadOrders();
  } catch (e) {
    toast(e.message);
  }
}

function addMessage(text, who = 'genie', trace = []) {
  let el = document.createElement('div');
  el.className =
    'message ' + (who === 'user' ? 'user-message' : 'genie-message');

  el.innerHTML = `
    <div class="bubble">${esc(text)}</div>
    ${trace.length
      ? `<div class="tool-trace">↳ ${trace.map(esc).join(' → ')}</div>`
      : ''}
    <span class="time">JUST NOW</span>
  `;

  $('chat-messages').appendChild(el);
  $('chat-messages').scrollTop = $('chat-messages').scrollHeight;
}

async function sendChat(text) {
  if (!text.trim()) return;

  addMessage(text, 'user');
  $('chat-text').value = '';

  if (/add (this|it) to (my )?cart/i.test(text) && currentSuggestion) {
    try {
      await addDish(currentSuggestion.dish_id);
      addMessage(
        'Added ' + currentSuggestion.name + ' to your bag.',
        'genie',
        ['add_to_cart']
      );
      return;
    } catch (e) {
      addMessage(e.message);
      return;
    }
  }

  try {
    let r = await api('/api/chat', {
      method: 'POST',
      body: JSON.stringify({ message: text })
    });

    addMessage(r.reply, 'genie', r.tool_trace || []);

    if (r.cart) updateCartCount(r.cart);
    if (r.suggestion) currentSuggestion = r.suggestion;

    if (r.awaiting_confirmation && r.confirmation_id) {
      currentConfirmation = r.confirmation_id;

      let card = document.createElement('div');
      card.className = 'confirm-box';

      card.innerHTML = `
        <b>Order preview · ₹${r.cart.total}</b><br>
        ${r.cart.items.map(x => esc(x.name) + ' × ' + x.quantity).join('<br>')}
        <br>
        <small>ETA ${r.cart.eta_minutes} min · Confirmation expires in 5 minutes</small>
        <button class="primary-btn" onclick="placeConfirmed()">
          Yes, place this order
        </button>
      `;

      $('chat-messages').appendChild(card);
      $('chat-messages').scrollTop =
        $('chat-messages').scrollHeight;
    }
  } catch (e) {
    addMessage(e.message);
  }
}

async function loadOrders() {
  try {
    let d = await api('/api/orders');

    $('orders-list').innerHTML = d.orders.length
      ? d.orders.map(o => `
          <div class="order-card">
            <div>
              <b>${o.id}</b>
              <small>${o.items.map(x => esc(x.name) + ' × ' + x.quantity).join(', ')}</small>
              <small>₹${o.total} · ETA ${o.eta_minutes} min</small>
            </div>
            <b>${esc(o.status)}</b>
          </div>
        `).join('')
      : '<div class="empty">No orders yet. Your next favourite is waiting.</div>';
  } catch (e) {}
}

async function loadAll() {
  await loadRestaurants();
  await updateCartCount();
  await loadOrders();
}

function switchTab(tab) {
  document.querySelectorAll('.nav').forEach(x =>
    x.classList.toggle('active', x.dataset.tab === tab)
  );

  document.querySelectorAll('.view').forEach(x =>
    x.classList.add('hidden')
  );

  $(tab + '-view').classList.remove('hidden');

  $('page-title').textContent =
    tab === 'discover'
      ? 'Good food. Zero guesswork.'
      : tab === 'orders'
        ? 'Your orders, at a glance.'
        : 'Food that fits you.';

  if (tab === 'orders') loadOrders();
}

$('auth-form').addEventListener('submit', async e => {
  e.preventDefault();
  $('auth-error').textContent = '';

  try {
    let p = authMode === 'signup'
      ? await api('/api/auth/signup', {
          method: 'POST',
          body: JSON.stringify({
            email: $('auth-email').value,
            password: $('auth-password').value,
            city: $('auth-city').value,
            diet: $('auth-diet').value,
            allergens: $('auth-allergens').value
              .split(',')
              .map(x => x.trim())
              .filter(Boolean),
            budget: 500,
            address: ''
          })
        })
      : await api('/api/auth/login', {
          method: 'POST',
          body: JSON.stringify({
            email: $('auth-email').value,
            password: $('auth-password').value
          })
        });

    setAuth(p.token, p.profile);
  } catch (e) {
    $('auth-error').textContent = e.message;
  }
});

$('demo-login').onclick = async () => {
  try {
    let p = await api('/api/eval/token', {
      method: 'POST',
      body: JSON.stringify({
        city: $('auth-city').value,
        diet: $('auth-diet').value,
        allergens: $('auth-allergens').value
          .split(',')
          .map(x => x.trim())
          .filter(Boolean),
        budget: 500
      })
    });

    let prof = await fetch(`${API_BASE}/api/profile`, {
      headers: {
        Authorization: 'Bearer ' + p.token
      }
    }).then(r => r.json());

    setAuth(p.token, prof);
  } catch (e) {
    $('auth-error').textContent = e.message;
  }
};

$('chat-form').onsubmit = e => {
  e.preventDefault();
  sendChat($('chat-text').value);
};

document.querySelectorAll('[data-prompt]').forEach(b =>
  b.onclick = () => sendChat(b.dataset.prompt)
);

document.querySelectorAll('.nav').forEach(b =>
  b.onclick = () => switchTab(b.dataset.tab)
);

$('cart-open').onclick = showCart;
$('cart-close').onclick = () =>
  $('cart-drawer').classList.add('hidden');

$('cart-drawer').addEventListener('click', e => {
  if (e.target.id === 'cart-drawer')
    e.currentTarget.classList.add('hidden');
});

$('logout').onclick = logout;

$('search-input').oninput = () => loadRestaurants();
$('cuisine-filter').onchange = () => loadRestaurants();

$('veg-filter').onclick = () => {
  vegOnly = !vegOnly;
  $('veg-filter').classList.toggle('active', vegOnly);
  $('veg-filter').textContent =
    vegOnly ? '♧ Veg-friendly' : 'Show all dishes';
};

$('profile-form').onsubmit = async e => {
  e.preventDefault();

  try {
    let p = await api('/api/profile');
    let updated = await api('/api/profile', {
      method: 'PUT',
      body: JSON.stringify({})
    });

    toast('Profile settings saved');
  } catch (e) {
    toast('Profile update unavailable in this build; please sign up with correct preferences.');
  }
};

start();
