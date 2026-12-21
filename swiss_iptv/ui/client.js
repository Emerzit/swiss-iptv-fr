"use strict";
const paths = {
  grid: "M3 3h7v7H3z M14 3h7v7h-7z M3 14h7v7H3z M14 14h7v7h-7z",
  tv: "M4 7h16a2 2 0 0 1 2 2v11H2V9a2 2 0 0 1 2-2z M7 2l5 5 5-5 M7 23h10",
  list: "M8 6h13 M8 12h13 M8 18h13 M3 6h.01 M3 12h.01 M3 18h.01",
  search: "M21 21l-5-5 M18 10a8 8 0 1 1-16 0 8 8 0 0 1 16 0",
  calendar:
    "M5 4h14a2 2 0 0 1 2 2v14H3V6a2 2 0 0 1 2-2z M3 10h18 M8 2v5 M16 2v5 M8 14h2 M14 14h2 M8 17h2",
  clock: "M12 7v5l3 2 M22 12a10 10 0 1 1-20 0 10 10 0 0 1 20 0",
  layers: "M12 2L2 7l10 5 10-5-10-5z M2 12l10 5 10-5 M2 17l10 5 10-5",
  settings:
    "M9 4l1-2h4l1 2 3 2 2 .5 2 3-1 2v3l1 2-2 3-2 .5-3 2-1 2h-4l-1-2-3-2-2-.5-2-3 1-2v-3L2 9.5l2-3 2-.5 3-2z M16 12a4 4 0 1 1-8 0 4 4 0 0 1 8 0",
  moon: "M20.5 14a9 9 0 1 1-10-10 7 7 0 0 0 10 10z",
  sun: "M12 2v2 M12 20v2 M2 12h2 M20 12h2 M5 5l1 1 M18 18l1 1 M5 19l1-1 M18 6l1-1 M16 12a4 4 0 1 1-8 0 4 4 0 0 1 8 0",
  x: "M6 6l12 12 M18 6L6 18",
  play: "M8 4l13 8-13 8V4z",
  plus: "M12 5v14 M5 12h14",
  refresh:
    "M21 4v6h-6 M3 20v-6h6 M20 10a8 8 0 0 0-14-5L3 8 M4 14a8 8 0 0 0 14 5l3-3",
  arrow: "M5 12h14 M14 7l5 5-5 5",
  external: "M14 3h7v7 M21 3L10 14 M10 3H3v18h18v-7",
  copy: "M8 8h13v13H8z M16 8V3H3v13h5",
  download: "M12 3v12 M7 10l5 5 5-5 M4 16v5h16v-5",
  upload: "M12 16V4 M7 9l5-5 5 5 M4 17v4h16v-4",
  star: "M12 2l3 6 7 1-5 5 1 7-6-3-6 3 1-7-5-5 7-1 3-6z",
  check: "M5 12l4 4L20 5",
  alert: "M12 3L1 21h22L12 3z M12 9v5 M12 17v.5",
  chevron: "M9 5l7 7-7 7",
  up: "M6 15l6-6 6 6",
  down: "M6 9l6 6 6-6",
  trash: "M3 6h18 M6 6l1 15h10l1-15 M9 6V3h6v3 M10 10v7 M14 10v7",
  edit: "M15 4l5 5 M3 21l2-7L17 2l5 5L10 19l-7 2z",
  shield: "M12 2l9 4v6c0 6-9 10-9 10S3 18 3 12V6l9-4z M8 12l3 3 5-6",
  activity: "M2 12h5l3-8 4 16 3-8h5",
  menu: "M3 6h18 M3 12h18 M3 18h18",
  file: "M14 2H4v20h16V8l-6-6z M14 2v6h6 M8 13h8 M8 17h6",
  pause: "M7 4h3v16H7z M14 4h3v16h-3z",
  help: "M9 8a3 3 0 1 1 5 2c-2 1-2 2-2 3 M12 17v.1 M22 12a10 10 0 1 1-20 0 10 10 0 0 1 20 0",
};
const icon = (name) =>
  `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="${paths[name] || paths.file}"/></svg>`;
const $ = (selector) => document.querySelector(selector);
const esc = (value) =>
  String(value ?? "").replace(
    /[&<>"']/g,
    (c) =>
      ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[
        c
      ],
  );
const names = {
  dashboard: "Accueil",
  channels: "Catalogue",
  playlist: "Mes chaînes",
  searches: "Découverte",
  schedules: "Planification",
  history: "Historique",
  sources: "Sources de recherche",
  settings: "Paramètres",
};
const statuses = {
  no_source: ["Sans flux", "gray"],
  missing_audio: ["Audio absent", "orange"],
  ready: ["Validée", "green"],
  hidden: ["Masquée", "gray"],
  restored: ["À revérifier après restauration", "orange"],
  stale: ["À revérifier", "orange"],
  pending: ["À examiner", "orange"],
  error: ["Lecture à vérifier", "red"],
  untested: ["Non testée", "gray"],
  queued: ["En attente", "gray"],
  running: ["En cours", "blue"],
  succeeded: ["Terminée", "green"],
  failed: ["Échec", "red"],
  cancelled: ["Annulée", "gray"],
  interrupted: ["Interrompue", "orange"],
  playable: ["Lecture réussie", "green"],
  http_forbidden: ["Accès refusé (403)", "orange"],
  authentication_required: ["Connexion requise", "orange"],
  unavailable: ["Indisponible au test", "red"],
  network_required: ["Réseau opérateur requis", "gray"],
  not_found: ["Introuvable (404)", "orange"],
  timeout: ["Délai dépassé", "orange"],
  network_error: ["Erreur réseau", "orange"],
  decode_error: ["Erreur de lecture", "red"],
  encrypted: ["Flux chiffré", "gray"],
  available: ["Disponible", "green"],
  outdated: ["Guide expiré", "orange"],
};
const reasons = {
  missing_audio: "Aucune piste audio décodée.",
  french_identity_unresolved: "Langue de la chaîne à confirmer.",
  rights_pending: "La provenance et les conditions d’accès restent à valider.",
  user_excluded: "Chaîne masquée dans votre sélection.",
  check_expired:
    "La lecture doit être revérifiée : le dernier test a plus de 48 heures.",
  review_expired: "La revue des conditions d’accès doit être renouvelée.",
  no_swiss_playback: "Aucune lecture récente réussie depuis la Suisse.",
  account_required: "Le lecteur officiel exige un compte.",
  identity_unresolved:
    "L’identité actuelle du diffuseur n’est pas suffisamment établie.",
  unconfirmed_french_audio: "Une piste française doit encore être confirmée.",
  non_french_audio: "La piste audio est marquée dans une autre langue.",
  rights_scope: "La publication de cette source n’est pas approuvée.",
  no_source: "Aucun flux trouvé pour cette chaîne.",
};
const state = {
  csrf: "",
  dashboard: null,
  view: "dashboard",
  channels: [],
  total: 0,
  offset: 0,
  limit: 50,
  filters: { q: "", status: "", country: "", category: "", favorite: false },
  selected: new Set(),
  playlist: [],
  settings: null,
  jobId: null,
  historyOffset: 0,
  historyQuery: "",
  historyDate: "",
  historyTab: "jobs",
  closed: false,
};
function badge(code, label) {
  const [name, color] = statuses[code] || [code || "Non renseigné", "gray"];
  return `<span class="badge ${color}">${esc(label || name)}</span>`;
}
function date(value, short = false) {
  if (!value) return "—";
  const d = new Date(value);
  return Number.isNaN(d.getTime())
    ? "—"
    : new Intl.DateTimeFormat(
        "fr-CH",
        short
          ? {
              day: "numeric",
              month: "short",
              hour: "2-digit",
              minute: "2-digit",
            }
          : { dateStyle: "medium", timeStyle: "short" },
      ).format(d);
}
function relative(value) {
  if (!value) return "Jamais";
  const minutes = Math.round((Date.now() - new Date(value).getTime()) / 60000);
  if (minutes < 0) return date(value, true);
  if (minutes < 1) return "À l’instant";
  if (minutes < 60) return `Il y a ${minutes} min`;
  if (minutes < 1440) return `Il y a ${Math.floor(minutes / 60)} h`;
  return date(value, true);
}
function quality(row) {
  if (!row.height) return '<span class="muted">—</span>';
  return `<span class="quality">${row.height >= 2160 ? "4K" : row.height >= 1080 ? "Full HD" : row.height >= 720 ? "HD" : "SD"} <small>${row.height}p${row.fps ? " · " + Math.round(row.fps) + " i/s" : ""}</small></span>`;
}
function safeLink(value) {
  try {
    const u = new URL(value);
    return ["http:", "https:"].includes(u.protocol) &&
      !u.username &&
      !u.password
      ? u.href
      : "#";
  } catch {
    return "#";
  }
}
function link(url, text) {
  return `<a href="${esc(safeLink(url))}" target="_blank" rel="noopener noreferrer">${esc(text)} ${icon("external")}</a>`;
}
function button(text, action, primary = false, extra = "") {
  return `<button type="button" class="button ${primary ? "primary" : ""}" data-action="${action}" ${extra}>${text}</button>`;
}
function empty(title, description = "", name = "search") {
  return `<div class="empty">${icon(name)}<h3>${esc(title)}</h3><p>${esc(description)}</p></div>`;
}
async function api(path, body) {
  const response = await fetch(path, {
    method: body ? "POST" : "GET",
    headers: body
      ? { "Content-Type": "application/json", "X-Swiss-IPTV-CSRF": state.csrf }
      : {},
    body: body ? JSON.stringify(body) : undefined,
  });
  const data = await response.json();
  if (!response.ok)
    throw new Error(
      String(data.error || "Requête impossible.").replace(
        "Another update is running; publication lock is held",
        "Une mise à jour est en cours. Réessayez après sa fin.",
      ),
    );
  return data;
}

export {
  icon,
  $,
  esc,
  state,
  names,
  reasons,
  badge,
  date,
  relative,
  quality,
  safeLink,
  link,
  button,
  empty,
  api,
};
