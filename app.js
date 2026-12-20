const signalData = [
  {
    id: 1,
    type: "trades",
    category: "TRADE DISCLOSURE",
    person: "Nancy Pelosi",
    time: "2h ago",
    title: "Nancy Pelosi reports a purchase of <strong>NVIDIA</strong> shares",
    summary: "Periodic transaction report · Purchase reported in a disclosure. Filing date and transaction date may differ.",
    tags: ["NVDA", "PURCHASE", "DISCLOSURE"],
    source: "Sample disclosure · House Clerk",
    description: "Illustrative entry for the demo. A real tracker should link to the original periodic transaction report and distinguish the filing date from the transaction date. Reported trade values are commonly disclosed in ranges.",
    icon: "trade",
  },
  {
    id: 2,
    type: "mentions",
    category: "COMPANY MENTION",
    person: "Donald Trump",
    time: "4h ago",
    title: "Trump references <strong>Tesla</strong> during a public appearance",
    summary: "Remarks mention electric vehicles and the automotive industry. No trade or endorsement is implied.",
    tags: ["TSLA", "PUBLIC REMARKS"],
    source: "Sample news mention · Public event",
    description: "Illustrative mention for the demo. Company references are not endorsements, investment advice, or evidence of a related trade. A production tracker should link the exact transcript or recording and quote the surrounding context.",
    company: { name: "Tesla", ticker: "TSLA", coverageType: "news" },
    icon: "mention",
  },
  {
    id: 3,
    type: "people",
    category: "FAMILY · DISCLOSURE",
    person: "Jared Kushner",
    time: "Yesterday",
    title: "Jared Kushner filing includes a reported interest in <strong>Amazon</strong>",
    summary: "Sample family-watchlist entry. Ownership and transaction details require verification against the source filing.",
    tags: ["AMZN", "FAMILY WATCHLIST"],
    source: "Sample filing · Public record",
    description: "This is placeholder content, not an assertion about a real person's trading. In production, identify the filer, reporting period, covered account, transaction type, and estimated value range from the original disclosure.",
    icon: "family",
  },
  {
    id: 4,
    type: "mentions",
    category: "COMPANY MENTION",
    person: "Donald Trump",
    time: "Yesterday",
    title: "Trump mentions <strong>Apple</strong> in a policy statement",
    summary: "A technology company is referenced in a statement about manufacturing and trade policy.",
    tags: ["AAPL", "POLICY"],
    source: "Sample news mention · Statement",
    description: "Illustrative mention for the demo. A production signal should include the statement's publication time, a direct link, and enough quotation to make the context clear.",
    company: { name: "Apple", ticker: "AAPL", coverageType: "news" },
    icon: "mention",
  },
  {
    id: 5,
    type: "trades",
    category: "TRADE DISCLOSURE",
    person: "House member",
    time: "Nov 16",
    title: "A sample congressional filing reports a sale of <strong>Microsoft</strong>",
    summary: "Illustrative entry showing how a sale disclosure could appear in the feed.",
    tags: ["MSFT", "SALE", "DISCLOSURE"],
    source: "Sample disclosure · House Clerk",
    description: "This fictional sample demonstrates the display of a congressional transaction disclosure. It does not identify a real member or transaction.",
    icon: "trade",
  },
  {
    id: 6,
    type: "people",
    category: "FAMILY · WATCHLIST",
    person: "Ivanka Trump",
    time: "Nov 15",
    title: "New family-watchlist coverage is available for <strong>review</strong>",
    summary: "A sample watchlist update. No individual trade is asserted by this entry.",
    tags: ["WATCHLIST", "REVIEW"],
    source: "Sample watchlist update",
    description: "This fictional sample demonstrates a watchlist alert. A production app should clearly distinguish reported trade disclosures from news mentions and other monitoring activity.",
    icon: "family",
  },
  {
    id: 7,
    type: "mentions",
    category: "COMPANY MENTION",
    person: "Donald Trump",
    time: "Nov 15",
    title: "Trump references <strong>Amazon</strong> in a trade discussion",
    summary: "Sample news signal with a company reference and context link placeholder.",
    tags: ["AMZN", "TRADE POLICY"],
    source: "Sample news mention · Interview",
    description: "Illustrative mention only. References in the news do not imply a purchase, sale, or private knowledge.",
    company: { name: "Amazon", ticker: "AMZN", coverageType: "news" },
    icon: "mention",
  },
  {
    id: 8,
    type: "trades",
    category: "TRADE DISCLOSURE",
    person: "Senator",
    time: "Nov 14",
    title: "A sample Senate filing reports a purchase of <strong>Alphabet</strong>",
    summary: "Illustrative Senate disclosure card. Filing dates and trade dates are shown separately in a production version.",
    tags: ["GOOGL", "PURCHASE", "DISCLOSURE"],
    source: "Sample disclosure · Senate eFD",
    description: "Fictional placeholder for a Senate disclosure. In production, the underlying official filing would be linked and transaction details would be transcribed with provenance.",
    icon: "trade",
  },
];

const iconMarkup = {
  trade: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 19V5m0 14h16M8 15l4-4 3 2 5-7"/><path d="M16 6h4v4"/></svg>',
  mention: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M20 11.5a7.5 7.5 0 0 1-7.5 7.5H6l-3 2v-6.5a7.5 7.5 0 1 1 17-3Z"/><path d="M8 11h.01M12 11h.01M16 11h.01"/></svg>',
  family: '<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="9" cy="8" r="3.5"/><path d="M2.5 20v-1a6.5 6.5 0 0 1 13 0v1M16 5.2a3.5 3.5 0 0 1 0 6.6M18 14a5.5 5.5 0 0 1 3.5 5.1v.9"/></svg>',
};

const signalList = document.querySelector("#signal-list");
const toastRegion = document.querySelector("#toast-region");
const detailDialog = document.querySelector("#detail-dialog");
const alertDialog = document.querySelector("#alert-dialog");
const installHelpDialog = document.querySelector("#install-help-dialog");
const companyTableBody = document.querySelector("#company-table-body");
const focusCompanyCount = document.querySelector("#focus-company-count");
const filters = [...document.querySelectorAll(".filter-chip")];
const searchInput = document.querySelector("#search-input");
const configuredPushApiBase = document.querySelector('meta[name="push-api-base"]').content.trim().replace(/\/+$/, "");
let activeFilter = "all";
let query = "";
let visibleCount = 5;
let pendingInstallPrompt;
const pushTestTokenKey = "signalDeskPushTestToken";

function pushApiUrl(path) {
  if (!configuredPushApiBase) return path;
  const apiBase = new URL(configuredPushApiBase, window.location.href);
  if (window.location.protocol === "https:" && apiBase.protocol !== "https:") {
    throw new Error("The push backend must use HTTPS when the app is hosted over HTTPS.");
  }
  return new URL(path, apiBase).toString();
}

async function refreshLiveSignals() {
  try {
    const response = await fetch(pushApiUrl("/api/live/signals?limit=50"), {
      headers: { "Accept": "application/json" },
    });
    const payload = await response.json();
    if (!response.ok) throw new Error(payload.error || "Could not load live signals.");
    mergeLiveSignals(Array.isArray(payload.signals) ? payload.signals : []);
    renderLiveSourceStatus(Array.isArray(payload.sources) ? payload.sources : []);
  } catch (error) {
    console.warn(error.message);
    document.querySelector("#live-source-status").textContent = `Live sources unavailable: ${error.message}`;
  }
}

function escapeHtml(value) {
  return String(value || "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function renderLiveSourceStatus(sources) {
  const summaries = sources.map((source) => {
    if (!source.enabled) return `${source.name}: not configured`;
    if (source.error) return `${source.name}: unavailable (${source.error})`;
    if (!source.lastSuccess) return `${source.name}: checking`;
    return `${source.name}: checked ${new Date(source.lastSuccess * 1000).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}`;
  });
  document.querySelector("#live-source-status").textContent = summaries.length
    ? summaries.join(" · ")
    : "Live source status is unavailable.";
}

function mergeLiveSignals(liveSignals) {
  for (let index = signalData.length - 1; index >= 0; index -= 1) {
    if (signalData[index].live) signalData.splice(index, 1);
  }
  const cards = liveSignals.map((signal, index) => {
    const published = Number(signal.publishedAt || 0) * 1000;
    const ageMinutes = published ? Math.max(0, Math.floor((Date.now() - published) / 60000)) : null;
    let time = "Just now";
    if (signal.publishedDate) {
      const publishedDate = new Date(`${signal.publishedDate}T00:00:00`);
      if (!Number.isNaN(publishedDate.getTime())) {
        time = publishedDate.toLocaleDateString(undefined, { month: "short", day: "numeric", year: "numeric" });
      }
    } else if (ageMinutes !== null && ageMinutes >= 60) {
      const ageHours = Math.floor(ageMinutes / 60);
      time = ageHours < 24 ? `${ageHours}h ago` : `${Math.floor(ageHours / 24)}d ago`;
    } else if (ageMinutes !== null && ageMinutes > 0) {
      time = `${ageMinutes}m ago`;
    }
    return {
      id: 100000 + index,
      live: true,
      type: signal.type === "mentions" ? "mentions" : "analysis",
      category: escapeHtml(signal.category || "LIVE UPDATE"),
      person: escapeHtml(signal.source || "Source"),
      time,
      title: escapeHtml(signal.title),
      summary: escapeHtml(signal.body),
      tags: [signal.sourceType === "news" ? "NEWS" : "OFFICIAL", "LIVE"],
      source: escapeHtml(signal.source || "Source"),
      sourceUrl: escapeHtml(signal.sourceUrl),
      description: escapeHtml(signal.body),
      icon: "mention",
    };
  });
  signalData.unshift(...cards);
  renderSignals();
  renderCompaniesInFocus();
  document.querySelector(".demo-badge").innerHTML = cards.length
    ? "<span></span> LIVE + SAMPLE"
    : "<span></span> DEMO MODE";
  if (cards.length) document.querySelector(".nav-count").textContent = String(cards.length);
}

function renderSignals() {
  const filtered = signalData.filter((signal) => {
    const matchesType = activeFilter === "all" || (activeFilter === "people" ? signal.type === "people" : signal.type === activeFilter);
    const haystack = `${signal.person} ${signal.category} ${signal.title.replace(/<[^>]*>/g, "")} ${signal.summary} ${signal.tags.join(" ")}`.toLowerCase();
    return matchesType && haystack.includes(query.toLowerCase());
  });
  const visible = filtered.slice(0, visibleCount);
  signalList.innerHTML = visible.length
    ? visible.map((signal) => `
      <article class="signal-card has-time" role="button" tabindex="0" data-signal-id="${signal.id}" aria-label="View signal: ${signal.title.replace(/<[^>]*>/g, "")}">
        <span class="signal-icon ${signal.icon}">${iconMarkup[signal.icon]}</span>
        <div class="signal-body">
          <div class="signal-meta"><span class="signal-category">${signal.category}</span><span class="meta-separator">·</span><span>${signal.person}</span></div>
          <span class="signal-time">${signal.time}</span>
          <h3 class="signal-title">${signal.title}</h3>
          <p class="signal-summary">${signal.summary}</p>
          <div class="signal-tags">${signal.tags.map((tag, index) => `<span class="signal-tag ${index === 0 && signal.type === "trades" ? "disclosure" : ""}">${tag}</span>`).join("")}<span class="signal-tag source">↗ ${signal.source}</span></div>
        </div>
        <span class="signal-arrow" aria-hidden="true">›</span>
      </article>
    `).join("")
    : '<div class="empty-state"><strong>No matching signals</strong>Try another search or filter.</div>';
  signalList.querySelectorAll("[data-signal-id]").forEach((card) => {
    card.addEventListener("click", () => openSignal(card.dataset.signalId));
    card.addEventListener("keydown", (event) => {
      if (event.key === "Enter" || event.key === " ") {
        event.preventDefault();
        openSignal(card.dataset.signalId);
      }
    });
  });
  document.querySelector("#load-more-button").hidden = visible.length >= filtered.length;
}

function openSignal(id) {
  const signal = signalData.find((item) => item.id === Number(id));
  if (!signal) return;
  const sourceLink = signal.sourceUrl
    ? `<a class="detail-source-link" href="${signal.sourceUrl}" target="_blank" rel="noopener noreferrer">Open source ↗</a>`
    : "";
  document.querySelector("#detail-content").innerHTML = `
    <div class="detail-kicker"><span class="signal-icon ${signal.icon}">${iconMarkup[signal.icon]}</span>${signal.category}</div>
    <h2>${signal.title}</h2>
    <div class="detail-meta"><span class="signal-tag">${signal.person}</span><span class="signal-tag">${signal.time}</span>${signal.tags.map((tag) => `<span class="signal-tag">${tag}</span>`).join("")}</div>
    <p class="detail-description">${signal.summary}</p>
    <p class="detail-description">${signal.description}</p>
    <div class="detail-source"><span>ⓘ</span><span><strong>${signal.live ? `Source: ${signal.category}` : "Source status: sample placeholder"}</strong><br>${signal.source}.${sourceLink}</span></div>
  `;
  detailDialog.showModal();
}

function showToast(message, type = "success") {
  const toast = document.createElement("div");
  toast.className = `toast ${type === "error" ? "error" : ""}`;
  toast.innerHTML = `<span class="toast-mark">${type === "error" ? "!" : "✓"}</span><span>${message}</span>`;
  toastRegion.append(toast);
  window.setTimeout(() => toast.remove(), 3500);
}

function getConfiguredAlertTypes() {
  const savedRules = JSON.parse(localStorage.getItem("signalDeskAlerts") || "[]");
  if (!savedRules.length) return ["trades", "mentions", "people", "analysis"];
  return [...new Set(savedRules
    .filter((rule) => rule.delivery === "push" || rule.delivery === "browser")
    .flatMap((rule) => Array.isArray(rule.types) ? rule.types : []))];
}

function base64UrlToBytes(value) {
  const padding = "=".repeat((4 - value.length % 4) % 4);
  const binary = atob(value.replace(/-/g, "+").replace(/_/g, "/") + padding);
  return Uint8Array.from(binary, (character) => character.charCodeAt(0));
}

function createPushTestToken() {
  const bytes = crypto.getRandomValues(new Uint8Array(32));
  return Array.from(bytes, (byte) => byte.toString(16).padStart(2, "0")).join("");
}

async function postJson(url, payload) {
  const response = await fetch(pushApiUrl(url), {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  const result = await response.json();
  if (!response.ok) throw new Error(result.error || `Request failed (${response.status}).`);
  return result;
}

async function currentPushSubscription() {
  if (!("serviceWorker" in navigator)) return null;
  const registration = await navigator.serviceWorker.getRegistration();
  return registration ? registration.pushManager.getSubscription() : null;
}

function isAppleMobile() {
  return /iPhone|iPad|iPod/.test(navigator.userAgent)
    || (navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1);
}

async function enablePushNotifications() {
  if (!window.isSecureContext) {
    showToast("Push notifications require the app's HTTPS website.", "error");
    return;
  }
  if (!("Notification" in window) || !("PushManager" in window) || !("serviceWorker" in navigator)) {
    showToast("This browser does not support web push. Try Safari on iOS 16.4+ or Chrome on Android.", "error");
    return;
  }
  if (isAppleMobile() && !appIsInstalled()) {
    showToast("On iPhone or iPad, add Signal Desk to your Home Screen first, then open the installed app to enable push.", "error");
    return;
  }

  try {
    const permission = Notification.permission === "granted"
      ? "granted"
      : await Notification.requestPermission();
    if (permission !== "granted") {
      showToast("Notifications are blocked. Allow them in your browser or device settings and try again.", "error");
      return;
    }

    const registration = await navigator.serviceWorker.register("./service-worker.js");
    await navigator.serviceWorker.ready;
    const configResponse = await fetch(pushApiUrl("/api/push/config"));
    const config = await configResponse.json();
    if (!configResponse.ok) throw new Error(config.error || "Push service is not configured.");

    let subscription = await registration.pushManager.getSubscription();
    if (!subscription) {
      subscription = await registration.pushManager.subscribe({
        userVisibleOnly: true,
        applicationServerKey: base64UrlToBytes(config.publicKey),
      });
    }

    let testToken = localStorage.getItem(pushTestTokenKey);
    if (!testToken) {
      testToken = createPushTestToken();
      localStorage.setItem(pushTestTokenKey, testToken);
    }
    await postJson("/api/push/subscribe", {
      subscription: subscription.toJSON(),
      types: getConfiguredAlertTypes(),
      test_token: testToken,
    });
    await postJson("/api/push/test", { test_token: testToken });
    showToast("Push is enabled on this device. A test notification is on its way.");
    updateNotificationControls();
  } catch (error) {
    showToast(`Could not enable push notifications: ${error.message}`, "error");
  }
}

async function updateNotificationControls() {
  const disableButton = document.querySelector("#disable-notifications-button");
  if (!("Notification" in window)) {
    disableButton.hidden = true;
    return;
  }
  try {
    const subscription = await currentPushSubscription();
    const enabled = Boolean(subscription && Notification.permission === "granted");
    document.querySelector("#notification-button").setAttribute(
      "aria-label",
      enabled ? "Send a push notification test" : "Enable push notifications",
    );
    disableButton.hidden = !enabled;
  } catch (error) {
    disableButton.hidden = true;
    console.error("Could not check the push subscription state.", error);
  }
}

async function syncPushAlertTypes() {
  const subscription = await currentPushSubscription();
  const testToken = localStorage.getItem(pushTestTokenKey);
  if (!subscription || !testToken) return;
  await postJson("/api/push/subscribe", {
    subscription: subscription.toJSON(),
    types: getConfiguredAlertTypes(),
    test_token: testToken,
  });
}

function renderCompaniesInFocus() {
  const companies = new Map();
  signalData.forEach((signal) => {
    const company = signal.company;
    if (!company || !["news", "analysis"].includes(company.coverageType)) return;
    const existing = companies.get(company.ticker) || { ...company, signalCount: 0, latestSignal: signal };
    existing.signalCount += 1;
    companies.set(company.ticker, existing);
  });

  const rows = [...companies.values()];
  focusCompanyCount.textContent = String(rows.length);
  companyTableBody.innerHTML = rows.length
    ? rows.map((company) => `
      <tr>
        <th scope="row">
          <button type="button" class="company-table-link" data-company-ticker="${company.ticker}">
            <strong>${company.name}</strong><small>${company.ticker}</small>
          </button>
        </th>
        <td>${company.signalCount}</td>
        <td>${company.latestSignal.time}</td>
      </tr>
    `).join("")
    : '<tr><td class="company-table-empty" colspan="3">Companies will appear here when they are linked to a news or analysis signal.</td></tr>';

  companyTableBody.querySelectorAll("[data-company-ticker]").forEach((button) => {
    button.addEventListener("click", () => {
      activeFilter = "all";
      filters.forEach((filter) => {
        const selected = filter.dataset.filter === "all";
        filter.classList.toggle("selected", selected);
        filter.setAttribute("aria-selected", String(selected));
      });
      query = button.dataset.companyTicker;
      searchInput.value = query;
      visibleCount = signalData.length;
      renderSignals();
      document.querySelector(".feed-column").scrollIntoView({ behavior: "smooth", block: "start" });
    });
  });
}

function appIsInstalled() {
  return window.matchMedia("(display-mode: standalone)").matches || navigator.standalone === true;
}

function updateInstallButtons() {
  const installed = appIsInstalled();
  document.querySelectorAll("#install-app-button, #install-app-mobile").forEach((button) => {
    button.hidden = installed;
  });
}

function showInstallInstructions() {
  const userAgent = navigator.userAgent;
  const isAppleMobile = /iPhone|iPad|iPod/.test(userAgent)
    || (navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1);
  const isAndroid = /Android/i.test(userAgent);
  const title = document.querySelector("#install-help-title");
  const description = document.querySelector("#install-help-description");
  const steps = document.querySelector("#install-help-steps");

  if (isAppleMobile) {
    title.textContent = "Add Signal Desk to your Home Screen";
    description.textContent = "In Safari, use the Share menu to install the app on your iPhone or iPad.";
    steps.innerHTML = "<li>Open Signal Desk in <strong>Safari</strong>.</li><li>Tap the <strong>Share</strong> button.</li><li>Scroll down and tap <strong>Add to Home Screen</strong>, then tap <strong>Add</strong>.</li>";
  } else if (isAndroid) {
    title.textContent = "Install Signal Desk on Android";
    description.textContent = "Use your browser’s install option to add the app to your phone.";
    steps.innerHTML = "<li>Open Signal Desk in <strong>Chrome</strong>.</li><li>Tap the browser menu <strong>⋮</strong>.</li><li>Tap <strong>Install app</strong> or <strong>Add to Home screen</strong>, then confirm.</li>";
  } else {
    title.textContent = "Install Signal Desk";
    description.textContent = "Open this secure website on your phone to add Signal Desk to its Home Screen.";
    steps.innerHTML = "<li>Open the app website in Safari on iPhone/iPad or Chrome on Android.</li><li>Open the browser’s <strong>Share</strong> or <strong>⋮</strong> menu.</li><li>Choose <strong>Add to Home Screen</strong> or <strong>Install app</strong>.</li>";
  }
  installHelpDialog.showModal();
}

async function installApp() {
  if (appIsInstalled()) {
    showToast("Signal Desk is already installed on this device.");
    return;
  }
  if (!window.isSecureContext) {
    showToast("Install Signal Desk from its HTTPS website. Local network HTTP previews cannot be installed as a PWA.", "error");
    return;
  }
  if (!pendingInstallPrompt) {
    showInstallInstructions();
    return;
  }

  pendingInstallPrompt.prompt();
  const { outcome } = await pendingInstallPrompt.userChoice;
  pendingInstallPrompt = undefined;
  if (outcome === "accepted") showToast("Signal Desk is being installed.");
  else showToast("Installation was cancelled. You can install it later from the browser menu.");
}

document.querySelector("#install-app-button").addEventListener("click", installApp);
document.querySelector("#install-app-mobile").addEventListener("click", installApp);
updateInstallButtons();
window.addEventListener("beforeinstallprompt", (event) => {
  event.preventDefault();
  pendingInstallPrompt = event;
});
window.addEventListener("appinstalled", () => {
  pendingInstallPrompt = undefined;
  updateInstallButtons();
  showToast("Signal Desk was installed successfully.");
});

filters.forEach((button) => {
  button.addEventListener("click", () => {
    activeFilter = button.dataset.filter;
    filters.forEach((filter) => {
      const selected = filter === button;
      filter.classList.toggle("selected", selected);
      filter.setAttribute("aria-selected", String(selected));
    });
    visibleCount = 5;
    renderSignals();
  });
});

searchInput.addEventListener("input", (event) => {
  query = event.target.value.trim();
  visibleCount = 8;
  renderSignals();
});

document.querySelector("#load-more-button").addEventListener("click", () => {
  visibleCount += 5;
  renderSignals();
});

document.querySelectorAll("[data-open-alert]").forEach((button) => {
  button.addEventListener("click", () => alertDialog.showModal());
});

document.querySelector("#alert-form").addEventListener("submit", (event) => {
  event.preventDefault();
  const form = new FormData(event.currentTarget);
  const name = String(form.get("name") || "").trim();
  const types = form.getAll("types");
  if (!name || types.length === 0) {
    showToast("Add an alert name and choose at least one signal type.", "error");
    return;
  }
  const saved = JSON.parse(localStorage.getItem("signalDeskAlerts") || "[]");
  saved.push({ name, types, delivery: form.get("delivery"), createdAt: new Date().toISOString() });
  localStorage.setItem("signalDeskAlerts", JSON.stringify(saved));
  alertDialog.close();
  event.currentTarget.reset();
  showToast(`“${name}” saved on this device.`);
  syncPushAlertTypes().catch((error) => {
    showToast(`Alert rule saved, but push preferences could not sync: ${error.message}`, "error");
  });
});
alertDialog.addEventListener("close", updateNotificationControls);

document.querySelectorAll("[data-view]").forEach((button) => {
  button.addEventListener("click", () => {
    const view = button.dataset.view;
    document.querySelectorAll("[data-view]").forEach((item) => item.classList.toggle("active", item.dataset.view === view));
    document.querySelector("#current-section").textContent = ({ overview: "Overview", activity: "Live activity", watchlists: "Watchlists", alerts: "Alerts" })[view];
    if (view === "activity") {
      activeFilter = "all";
      filters.forEach((filter) => {
        filter.classList.toggle("selected", filter.dataset.filter === "all");
        filter.setAttribute("aria-selected", String(filter.dataset.filter === "all"));
      });
      visibleCount = signalData.length;
      renderSignals();
      document.querySelector(".feed-column").scrollIntoView({ behavior: "smooth", block: "start" });
    } else if (view === "watchlists") {
      document.querySelector(".watchlist-card").scrollIntoView({ behavior: "smooth", block: "center" });
      showToast("Your watchlist is shown on the right. Personalize people in a connected account.");
    } else if (view === "alerts") {
      alertDialog.showModal();
    } else {
      window.scrollTo({ top: 0, behavior: "smooth" });
    }
  });
});

document.querySelectorAll(".person-row").forEach((row) => {
  row.addEventListener("click", () => {
    query = row.dataset.person;
    searchInput.value = query;
    visibleCount = 8;
    renderSignals();
    document.querySelector(".feed-column").scrollIntoView({ behavior: "smooth", block: "start" });
  });
});

document.querySelector("#view-all-button").addEventListener("click", () => {
  visibleCount = signalData.length;
  renderSignals();
});

document.querySelector("#mobile-search-button").addEventListener("click", () => {
  const term = window.prompt("Search people, companies, or signal types:");
  if (term === null) return;
  query = term.trim();
  searchInput.value = query;
  visibleCount = 8;
  renderSignals();
  document.querySelector(".feed-column").scrollIntoView({ behavior: "smooth", block: "start" });
});

document.querySelector("#notification-button").addEventListener("click", async () => {
  if (!("Notification" in window)) {
    showToast("Push notifications are not supported in this browser.", "error");
    return;
  }
  const subscription = await currentPushSubscription().catch(() => null);
  const testToken = localStorage.getItem(pushTestTokenKey);
  if (subscription && testToken && Notification.permission === "granted") {
    try {
      await postJson("/api/push/test", { test_token: testToken });
      showToast("A push test was sent to this device.");
    } catch (error) {
      showToast(`Could not send a push test: ${error.message}`, "error");
    }
    return;
  }
  await enablePushNotifications();
});
document.querySelector("#disable-notifications-button").addEventListener("click", async () => {
  try {
    const subscription = await currentPushSubscription();
    if (!subscription) {
      showToast("This device has no active push subscription.");
      return;
    }
    await postJson("/api/push/unsubscribe", { endpoint: subscription.endpoint });
    await subscription.unsubscribe();
    localStorage.removeItem(pushTestTokenKey);
    alertDialog.close();
    showToast("Push notifications are disabled on this device.");
    updateNotificationControls();
  } catch (error) {
    showToast(`Could not disable push notifications: ${error.message}`, "error");
  }
});

document.querySelector("#watchlist-more").addEventListener("click", () => {
  showToast("Watchlist controls will be available when accounts and data sources are connected.");
});
document.querySelector("#profile-button").addEventListener("click", () => showToast("Account settings are not available in this demo."));
document.querySelector("[data-open-methodology]").addEventListener("click", (event) => {
  event.preventDefault();
  document.querySelector("#methodology").scrollIntoView({ behavior: "smooth", block: "center" });
  showToast("Production signals should cite source documents and separate filing dates from transaction dates.");
});
document.addEventListener("keydown", (event) => {
  if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "k") {
    event.preventDefault();
    if (window.matchMedia("(max-width: 600px)").matches) document.querySelector("#mobile-search-button").click();
    else searchInput.focus();
  }
});

renderSignals();
renderCompaniesInFocus();
updateNotificationControls();
document.querySelector("#current-date").textContent = new Intl.DateTimeFormat(undefined, {
  weekday: "long",
  month: "long",
  day: "numeric",
  year: "numeric",
}).format(new Date()).toUpperCase();
refreshLiveSignals();
window.setInterval(refreshLiveSignals, 60000);

if ("serviceWorker" in navigator && window.isSecureContext) {
  window.addEventListener("load", () => {
    navigator.serviceWorker.register("./service-worker.js").catch((error) => {
      showToast(`Offline support could not be enabled: ${error.message}`, "error");
    });
  });
}
