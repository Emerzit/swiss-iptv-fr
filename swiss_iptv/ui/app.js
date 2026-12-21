import {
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
} from "./client.js";
import { openDialog, showChannel, preview, releaseVideo } from "./dialogs.js";
import {
  reportPanel,
  maintenancePanel,
  category,
  duration,
  score,
  jobSummary,
} from "./views.js";
let toastTimer,
  filterTimer,
  dialogTimer,
  refreshBusy = false,
  channelRequest = 0;
function hydrateIcons(root = document) {
  root
    .querySelectorAll("[data-icon]")
    .forEach((el) => (el.innerHTML = icon(el.dataset.icon)));
}
function toast(message, error = false) {
  clearTimeout(toastTimer);
  const t = $("#toast");
  t.textContent = message;
  t.className = "toast" + (error ? " error" : "");
  t.hidden = false;
  toastTimer = setTimeout(() => (t.hidden = true), error ? 8000 : 4500);
}
function heading(title, description, actions = "") {
  return `<div class="page-heading"><div><h1>${title}</h1><p>${description}</p></div><div class="heading-actions">${actions}</div></div>`;
}
function activeJob() {
  return (
    state.dashboard?.jobs.find((j) => j.status === "running") ||
    state.dashboard?.jobs.find((j) => j.status === "queued")
  );
}
function jobStrip() {
  const job = activeJob();
  return job
    ? `<div class="job-strip"><span class="spinner"></span><span><strong>${esc(state.dashboard.actions[job.action])}</strong> · ${job.status === "queued" ? "En attente de démarrage" : "Traitement en cours"}</span><button class="button small ghost" data-action="job-detail" data-id="${job.id}">Voir la progression ${icon("arrow")}</button></div>`
    : "";
}
function dirtyNotice() {
  if (
    state.dashboard?.publication?.generated_at &&
    state.dashboard.publication.generated_at !== state.dashboard.generated_at &&
    !state.dashboard.dirty
  )
    return `<div class="notice info">${icon("upload")}<span>Les fichiers locaux ont été actualisés depuis le dernier envoi GitHub. Publiez-les pour les rendre disponibles dans Kodi.</span>${button("Publier", "run-publish")}</div>`;
  return state.dashboard?.dirty
    ? `<div class="notice info">${icon("list")}<span>Votre sélection a changé. Générez les fichiers pour appliquer vos modifications, puis publiez-les sur GitHub.</span>${button("Générer", "run-generate")}</div>`
    : "";
}
function scheduleDescription(schedule) {
  const s = schedule.spec;
  const time = s.start_at.slice(11, 16);
  if (s.kind === "once") return "Une seule fois";
  if (s.kind === "daily") return `Tous les jours à ${time}`;
  if (s.kind === "interval") {
    const m = s.interval_minutes;
    return m % 1440 === 0
      ? `Tous les ${m / 1440} jours`
      : m % 60 === 0
        ? `Toutes les ${m / 60} heures`
        : `Toutes les ${m} minutes`;
  }
  return `${s.weekdays.map((d) => ["Lun", "Mar", "Mer", "Jeu", "Ven", "Sam", "Dim"][d]).join(", ")} à ${time}`;
}
function schedulerHealth() {
  const stamp = state.dashboard?.scheduler?.last_tick;
  if (!stamp) return ["À activer", "orange"];
  return Date.now() - new Date(stamp).getTime() < 180000
    ? ["Actif", "green"]
    : ["Signal ancien", "orange"];
}
function renderDashboard() {
  const d = state.dashboard;
  const next = d.schedules
    .filter((s) => s.enabled)
    .sort((a, b) => a.next_run.localeCompare(b.next_run))[0];
  const guide = d.epg["swiss-fr-internet"] || {};
  const stats = [
    [
      "Chaînes en ligne",
      d.online.playlists?.["swiss-fr-internet"] ?? "—",
      `${d.counts.generated} dans le fichier local`,
      "tv",
      "",
    ],
    [
      "HD et Full HD",
      d.counts.hd,
      "Lectures locales à partir de 720p",
      "layers",
      "blue",
    ],
    [
      "Guide des programmes",
      guide.matched_channels || 0,
      "Chaînes associées à un guide XMLTV",
      "calendar",
      "purple",
    ],
    [
      "Tâches planifiées",
      d.schedules.filter((s) => s.enabled).length,
      next
        ? "Prochaine : " + date(next.next_run, true)
        : "Aucune échéance active",
      "clock",
      "orange",
    ],
  ];
  $("#main").innerHTML =
    heading(
      "État de votre télévision",
      "Réception en Suisse · Actualisation de la liste distante utilisée par Kodi.",
      button(icon("help") + " Aide Kodi", "kodi") +
        button(icon("refresh") + " Mettre à jour", "run-update", true),
    ) +
    jobStrip() +
    dirtyNotice() +
    `<div class="stats-grid">${stats.map(([label, value, note, i, color]) => `<div class="stat-card"><div class="stat-top">${label}<span class="stat-icon ${color}">${icon(i)}</span></div><div class="stat-value">${typeof value === "number" ? value.toLocaleString("fr-CH") : "—"}</div><div class="stat-note">${esc(note)}</div></div>`).join("")}</div>
<div class="dashboard-columns"><div>${reportPanel(d)}
<div class="quick-actions"><button class="quick-action" data-action="run-scan"><span>${icon("search")}</span><strong>Explorer de nouvelles chaînes</strong><small>Sources et lecteurs officiels</small></button><button class="quick-action" data-action="run-verify"><span>${icon("shield")}</span><strong>Vérifier ma sélection</strong><small>Test de lecture vidéo et audio</small></button><button class="quick-action" data-action="preview-picker"><span>${icon("play")}</span><strong>Regarder un aperçu</strong><small>Lecture locale d’un flux validé</small></button></div>
<section class="panel section-gap"><div class="panel-header"><div><h2>Activité récente</h2><p>Les actions et les résultats de votre centre de contrôle.</p></div><a class="small" href="#history">Tout l’historique ${icon("arrow")}</a></div><div class="activity-list">${
      d.events.length
        ? d.events
            .slice(0, 5)
            .map(
              (e) =>
                `<div class="activity"><span class="activity-dot">${icon(e.kind === "schedule" ? "calendar" : e.kind === "settings" ? "settings" : "check")}</span><div><p>${esc(e.message)}</p><small>${esc({ job: "Exécution", selection: "Sélection des chaînes", schedule: "Planification", settings: "Configuration", import: "Import" }[e.kind] || e.kind)}</small></div><time>${esc(relative(e.created_at))}</time></div>`,
            )
            .join("")
        : empty(
            "Votre espace est prêt",
            "Vos prochaines actions apparaîtront ici. Les tests de lecture précédents restent consultables dans l’historique.",
            "activity",
          )
    }</div></section></div>
<div><section class="panel"><div class="panel-header"><div><h2>Prochaines exécutions</h2><p>Heure locale de ce PC.</p></div><a class="small" href="#schedules">Gérer ${icon("arrow")}</a></div><div class="schedule-preview">${
      d.schedules
        .filter((s) => s.enabled)
        .slice(0, 3)
        .map(
          (s) =>
            `<div class="schedule-item"><span class="calendar-tile">${icon("calendar")}</span><div><h3>${esc(s.name)}</h3><p>${esc(date(s.next_run, true))}</p><p>${esc(scheduleDescription(s))}</p></div></div>`,
        )
        .join("") ||
      empty(
        "Rien de planifié",
        "Créez une recherche ou une mise à jour récurrente.",
        "calendar",
      )
    }</div>${schedulerHealth()[1] !== "green" ? `<div class="notice compact">${icon("alert")}<span>${d.scheduler.last_tick ? "Le planificateur n’a pas donné de signal récent." : "Activez le planificateur pour exécuter ces tâches lorsque l’interface est fermée."} <a href="#schedules">Vérifier</a></span></div>` : ""}</section>
<section class="panel section-gap panel-pad"><h2>Votre installation</h2><div class="spacer"></div><div class="detail-list"><div class="detail-line"><span>Dernier test de lecture</span><span>${esc(relative(d.latest_check))}</span></div><div class="detail-line"><span>Lecture vidéo</span><span class="badge ${d.diagnostics.ffmpeg ? "green" : "red"}">${d.diagnostics.ffmpeg ? "FFmpeg disponible" : "FFmpeg à installer"}</span></div><div class="detail-line"><span>Publication GitHub</span><span class="badge ${d.publication_configured ? "green" : "orange"}">${d.publication_configured ? "Configurée" : "À configurer"}</span></div><div class="detail-line"><span>Publication automatique</span><span>${d.auto_publish ? "Activée" : "Désactivée"}</span></div><div class="detail-line"><span>Dernier envoi GitHub</span><span>${d.publication?.published_at ? esc(relative(d.publication.published_at)) : "Consulter le site publié"}</span></div></div>${d.kodi_url ? `<div class="field-link">${icon("list")}<span>${esc(d.kodi_url)}</span><button class="icon-button" data-action="copy" data-value="${esc(d.kodi_url)}" aria-label="Copier l’URL Kodi">${icon("copy")}</button></div>` : ""}<p class="external-note">Les contrôles planifiés nécessitent un PC allumé, une session ouverte et une connexion Internet.</p></section></div></div>`;
}
function renderChannelPage(playlist = false) {
  state.selected.clear();
  state.offset = 0;
  $("#main").innerHTML =
    heading(
      playlist ? "Mes chaînes" : "Catalogue",
      playlist
        ? "Choisissez vos chaînes et ajustez leur ordre. Les contrôles de lecture et d’accès restent appliqués."
        : `${state.dashboard.counts.no_source} identités sans flux. L’autorisation indique votre préférence, seule une chaîne validée peut entrer dans le fichier.`,
      playlist
        ? `<a href="#channels" class="button">Catalogue</a>` +
            button(
              icon("download") + " Télécharger",
              "download",
              false,
              'data-name="swiss-fr-internet.m3u"',
            ) +
            button(icon("upload") + " Publier", "run-publish", true)
        : `<a class="button" href="#sources">Gérer les sources</a>` +
            button(icon("search") + " Rechercher", "run-scan", true),
    ) +
    jobStrip() +
    `<div id="selection-notice">${dirtyNotice()}</div>` +
    `<div class="filters"><label class="search-field">${icon("search")}<input id="channel-search" type="search" placeholder="Rechercher une chaîne…" aria-label="Rechercher une chaîne" value="${esc(state.filters.q)}"></label><select id="country-filter" aria-label="Filtrer par pays"><option value="">Tous les pays</option></select><select id="category-filter" aria-label="Filtrer par catégorie"><option value="">Toutes les catégories</option></select><div class="toolbar-end">${playlist ? button("Annuler le classement", "undo-order", false, state.undo ? "" : "disabled") + button("Ordre suisse", "reset-order") : button(icon("download") + " CSV", "download", false, 'data-name="catalogue.csv"')}</div></div>
<div class="filter-chips">${[
      ["", "Toutes"],
      ["ready", "Validées"],
      ...(!playlist
        ? [
            ["untested", "À tester"],
            ["no_source", "Sans flux"],
          ]
        : [["no_guide", "Sans guide"]]),
      ["stale", "À revérifier"],
      ["pending", "À examiner"],
      ["error", "Erreurs"],
      ["hidden", "Masquées"],
    ]
      .map(
        ([v, t]) =>
          `<button class="chip ${state.filters.status === v ? "active" : ""}" data-action="filter-status" data-value="${v}">${t}</button>`,
      )
      .join(
        "",
      )}<button class="chip ${state.filters.favorite ? "active" : ""}" data-action="filter-favorite">${icon("star")}Favoris</button></div>
<div class="bulk-bar" id="bulk-bar" hidden><span id="bulk-label"></span>${button("Activer", "bulk-enable")}${button("Masquer", "bulk-hide")}${button("Vérifier", "bulk-verify")}${button("Annuler", "bulk-clear")}</div><section class="panel"><div id="channel-table"><div class="loading-state"><span class="spinner"></span>Lecture du catalogue…</div></div></section>${playlist ? '<p class="external-note">Déplacez une ligne ou saisissez sa position puis validez avec Entrée. Retirez les filtres pour classer les chaînes. Une chaîne masquée est retirée lors de la prochaine génération. Les chaînes non validées ne peuvent pas être publiées.</p>' : ""}`;
  loadChannels();
}
async function loadChannels() {
  if (!["channels", "playlist"].includes(state.view)) return;
  const request = ++channelRequest,
    requestView = state.view;
  try {
    const playlist = state.view === "playlist";
    const q = new URLSearchParams({
      q: state.filters.q,
      status: state.filters.status === "no_guide" ? "" : state.filters.status,
      no_guide: state.filters.status === "no_guide" ? "1" : "0",
      country: state.filters.country,
      category: state.filters.category,
      offset: String(state.offset),
      limit: playlist ? "2000" : String(state.limit),
      favorite: state.filters.favorite ? "1" : "0",
      selection: playlist ? "1" : "0",
    });
    const data = await api("/api/channels?" + q);
    if (request !== channelRequest || state.view !== requestView) return;
    state.channels = data.items;
    state.total = data.total;
    if (playlist) state.playlist = data.items;
    const filtered = Object.values(state.filters).some(Boolean);
    if ($("#selection-notice"))
      $("#selection-notice").innerHTML = dirtyNotice();
    const country = $("#country-filter"),
      categorySelect = $("#category-filter");
    const focused = document.activeElement?.id;
    if (country && focused !== "country-filter")
      country.innerHTML =
        '<option value="">Tous les pays</option>' +
        data.countries
          .map(
            (c) =>
              `<option value="${esc(c)}" ${state.filters.country === c ? "selected" : ""}>${esc(c)}</option>`,
          )
          .join("");
    if (categorySelect && focused !== "category-filter")
      categorySelect.innerHTML =
        '<option value="">Toutes les catégories</option>' +
        data.categories
          .map(
            (c) =>
              `<option value="${esc(c)}" ${state.filters.category === c ? "selected" : ""}>${esc(category(c))}</option>`,
          )
          .join("");
    $("#channel-table").innerHTML = data.items.length
      ? `<div class="table-wrap"><table class="data-table"><thead><tr><th><input class="row-checkbox" type="checkbox" id="select-page" aria-label="Sélectionner cette page"></th><th>CHAÎNE</th><th>PAYS</th><th>ÉTAT · GUIDE</th><th>QUALITÉ TESTÉE</th><th class="hide-medium">DERNIER TEST</th><th>AUTORISÉE</th><th></th></tr></thead><tbody>${data.items
          .map(
            (r, i) =>
              `<tr data-channel="${esc(r.id)}" draggable="${playlist && !filtered}"><td><input type="checkbox" class="row-checkbox channel-select" data-id="${esc(r.id)}" ${state.selected.has(r.id) ? "checked" : ""} aria-label="Sélectionner ${esc(r.name)}"></td><td><div class="name-cell">${playlist ? `<input type="number" min="1" max="${data.items.length}" class="position" data-id="${esc(r.id)}" value="${filtered ? r.number || i + 1 : i + 1}" aria-label="Position de ${esc(r.name)}" ${filtered ? "disabled" : ""}>` : ""}<span class="channel-avatar ${esc(r.country)}">${esc(
                r.name
                  .replace(/[^a-zA-Z0-9À-ÿ]/g, "")
                  .slice(0, 3)
                  .toUpperCase(),
              )}</span><div><button class="text-button" data-action="channel-detail" data-id="${esc(r.id)}">${esc(r.name)}</button><small>${esc(category(r.category))}${r.protocol ? " · " + r.protocol.toUpperCase() : ""}</small></div><button class="favorite ${r.favorite ? "active" : ""}" data-action="favorite" data-id="${esc(r.id)}" aria-label="${r.favorite ? "Retirer des" : "Ajouter aux"} favoris" aria-pressed="${r.favorite}">${icon("star")}</button></div></td><td><span class="badge gray">${esc(r.country || "—")}</span></td><td>${badge(r.status)}<small class="row-note">${r.generated ? (r.guide_id ? "M3U · Guide TV" : "M3U · Sans guide") : "Hors fichier"}</small></td><td>${quality(r)}<small class="row-note">${score(r.stability)}</small></td><td class="hide-medium muted">${esc(relative(r.checked_at))}</td><td><label class="toggle"><input type="checkbox" class="channel-enable" data-id="${esc(r.id)}" ${r.enabled ? "checked" : ""} aria-label="Inclure ${esc(r.name)} dans la sélection"><span></span></label></td><td><div class="row-actions">${playlist ? `<button class="icon-button" data-action="move-up" data-id="${esc(r.id)}" aria-label="Monter ${esc(r.name)}" ${filtered || i === 0 ? "disabled" : ""}>${icon("up")}</button><button class="icon-button" data-action="move-down" data-id="${esc(r.id)}" aria-label="Descendre ${esc(r.name)}" ${filtered || i === data.items.length - 1 ? "disabled" : ""}>${icon("down")}</button>` : ""}<button class="icon-button" data-action="preview" data-id="${esc(r.source_id || "")}" data-name="${esc(r.name)}" title="${r.preview ? "Regarder un aperçu" : esc(reasons[r.reason] || "Vérifier ce flux avant lecture")}" aria-label="Aperçu de ${esc(r.name)}" ${r.preview ? "" : "disabled"}>${icon("play")}</button><button class="icon-button" data-action="verify-channel" data-id="${esc(r.id)}" aria-label="Vérifier ${esc(r.name)}" ${r.testable ? "" : "disabled"}>${icon("refresh")}</button></div></td></tr>`,
          )
          .join(
            "",
          )}</tbody></table></div><div class="table-footer"><span>${data.total} chaîne${data.total > 1 ? "s" : ""}${playlist ? " dans cette vue" : ` · ${state.offset + 1}–${Math.min(state.offset + state.limit, data.total)}`}</span>${playlist ? "<span>Ordre de votre sélection</span>" : `<div class="pagination"><button class="button small" data-action="page-prev" ${state.offset ? "" : "disabled"}>Précédent</button><button class="button small" data-action="page-next" ${state.offset + state.limit < data.total ? "" : "disabled"}>Suivant</button></div>`}</div>`
      : empty(
          "Aucune chaîne dans cette vue",
          "Modifiez les filtres ou lancez une recherche.",
        );
    const undo = $('[data-action="undo-order"]');
    if (undo) undo.disabled = !state.undo || filtered;
    const reset = $('[data-action="reset-order"]');
    if (reset) reset.disabled = filtered;
    syncBulk();
  } catch (error) {
    if ($("#channel-table"))
      $("#channel-table").innerHTML =
        `<div class="api-error">${esc(error.message)}</div>`;
  }
}
function syncBulk() {
  const bar = $("#bulk-bar");
  if (bar) {
    bar.hidden = state.selected.size === 0;
    $("#bulk-label").textContent =
      state.selected.size + " chaîne(s) sélectionnée(s)";
  }
}
async function preference(ids, changes) {
  await api("/api/preferences", { ids, changes });
  await refreshData(false);
  if ($("#selection-notice")) $("#selection-notice").innerHTML = dirtyNotice();
  await loadChannels();
  toast(
    "Sélection enregistrée" +
      ("enabled" in changes ? " · Générer pour appliquer." : "."),
  );
}
function renderSearches() {
  const cards = [
    [
      "update",
      "refresh",
      "Tout mettre à jour",
      "Importer, vérifier les chaînes, explorer de nouvelles pistes et publier selon vos paramètres.",
      "Mise à jour complète",
    ],
    [
      "scan",
      "search",
      "Découvrir des chaînes",
      "Visiter les sources et lecteurs officiels, tester les candidates et générer les résultats.",
      "Lancer une recherche",
    ],
    [
      "verify",
      "shield",
      "Contrôler la lecture",
      "Décoder les flux de la dernière playlist, avec plusieurs tentatives et sélection de qualité.",
      "Vérifier ma playlist",
    ],
    [
      "epg",
      "calendar",
      "Actualiser les guides TV",
      "Vérifier les liens XMLTV et associer les identifiants aux chaînes disponibles.",
      "Vérifier les guides",
    ],
    [
      "generate",
      "list",
      "Générer les fichiers",
      "Appliquer votre sélection et l’ordre des chaînes aux cinq playlists locales.",
      "Générer les playlists",
    ],
    [
      "publish",
      "upload",
      "Envoyer sur GitHub",
      "Régénérer les fichiers puis publier votre sélection validée à l’adresse utilisée par Kodi.",
      "Publier maintenant",
    ],
  ];
  $("#main").innerHTML =
    heading(
      "Découverte et vérification",
      "Lancez une recherche ciblée ou laissez une mise à jour complète s’occuper de l’ensemble.",
      `<a class="button" href="#channels">Catalogue</a><a class="button" href="#sources">Sources</a>` +
        button(icon("calendar") + " Planifier", "new-schedule"),
    ) +
    jobStrip() +
    `<div class="cards-grid">${cards.map(([action, i, title, desc, cta], index) => `${index === 3 ? '</div><details class="advanced panel section-gap"><summary>Outils avancés · Guides, génération et publication</summary><div class="cards-grid">' : ""}<section class="panel action-card"><span>${icon(i)}</span><h2>${title}</h2><p>${desc}</p><button class="button ${action === "update" ? "primary" : ""}" data-action="run-${action}">${cta} ${icon("arrow")}</button></section>`).join("")}</div></details><section class="panel section-gap"><div class="panel-header"><div><h2>Dernier passage d’exploration</h2><p>Le moteur avance progressivement dans les sites francophones du catalogue.</p></div></div><div id="exploration" class="panel-pad muted small">Chargement…</div></section>`;
  api("/api/exploration")
    .then((d) => {
      const box = $("#exploration");
      if (!box) return;
      box.innerHTML = d.generated_at
        ? `<div class="detail-list"><div class="detail-line"><span>Date du passage</span><span>${esc(date(d.generated_at))}</span></div><div class="detail-line"><span>Pages officielles visitées</span><span>${d.pages_checked || 0}</span></div><div class="detail-line"><span>Sources examinées / approuvées</span><span>${d.sources_checked || 0} / ${d.approved || 0}</span></div><div class="detail-line"><span>Sources qualifiées restant dans la file</span><span>${d.remaining_qualified || 0}</span></div></div><p class="help-text section-gap">Un flux trouvé dans une collection ne devient pas automatiquement une chaîne publiée. La provenance, les conditions d’accès et la lecture en Suisse doivent être établies.</p>`
        : empty(
            "Votre prochaine recherche sera résumée ici",
            "Les données existantes du catalogue sont conservées.",
            "search",
          );
    })
    .catch((e) => toast(e.message, true));
}
function renderSchedules() {
  const d = state.dashboard;
  const [health, color] = schedulerHealth();
  $("#main").innerHTML =
    heading(
      "Planification",
      "Définissez une date, une heure et une périodicité. Une échéance manquée est rattrapée une seule fois.",
      button(icon("plus") + " Nouvelle planification", "new-schedule", true),
    ) +
    `<div class="notice ${color === "green" ? "info" : ""}">${icon(color === "green" ? "check" : "alert")}<span><strong>Planificateur ${health.toLowerCase()}</strong> · ${d.scheduler.last_tick ? "Dernier signal : " + esc(date(d.scheduler.last_tick)) : "Le service natif doit être activé pour travailler interface fermée."}<br><small>Heure locale du PC (${esc(d.local_timezone)}). Le PC doit être allumé, connecté et la session ouverte.</small></span>${color === "green" ? "" : button("Activer le planificateur", "install-scheduler")}</div><div class="schedule-grid">${d.schedules.map((s) => `<article class="panel schedule-card"><div class="schedule-card-top"><span class="calendar-tile">${icon("calendar")}</span><div><h3>${esc(s.name)}</h3><span class="muted small">${esc(d.actions[s.action])}</span></div><label class="toggle"><input type="checkbox" class="schedule-toggle" data-id="${s.id}" ${s.enabled ? "checked" : ""} aria-label="Activer ${esc(s.name)}"><span></span></label></div><div class="detail-list"><div class="detail-line"><span>Répétition</span><span>${esc(scheduleDescription(s))}</span></div><div class="detail-line"><span>Prochaine exécution</span><span>${s.enabled ? esc(date(s.next_run)) : "En pause"}</span></div><div class="detail-line"><span>Dernière exécution</span><span>${esc(date(s.last_run))} ${s.last_status ? badge(s.last_status) : ""}</span></div>${s.collision ? "<p>Autre tâche prévue au même moment. Exécution en file.</p>" : ""}</div><div class="card-actions"><button class="button small" data-action="edit-schedule" data-id="${s.id}">${icon("edit")}Modifier</button><button class="button small" data-action="run-schedule" data-id="${s.id}">${icon("play")}Exécuter</button><button class="button small danger" data-action="remove-schedule" data-id="${s.id}" aria-label="Supprimer ${esc(s.name)}">${icon("trash")}</button></div></article>`).join("") || `<section class="panel">${empty("Votre agenda est libre", "Ajoutez une mise à jour quotidienne ou une recherche hebdomadaire.", "calendar")}</section>`}</div>`;
}
function localInput(d = new Date()) {
  const pad = (n) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
}
function scheduleDialog(id) {
  const s = state.dashboard.schedules.find((x) => x.id === id) || {
    name: "Nouvelle recherche",
    action: "scan",
    enabled: true,
    spec: {
      kind: "daily",
      start_at: localInput(new Date(Date.now() + 3600000)),
      interval_minutes: 1440,
      weekdays: [0],
    },
  };
  openDialog(
    id ? "Modifier la planification" : "Nouvelle planification",
    `<form id="schedule-form" data-id="${esc(id || "")}"><div class="dialog-content"><p class="help-text">Les horaires utilisent le fuseau local du PC. Le planificateur natif reste indépendant de cette fenêtre.</p><div class="form-grid"><div class="form-field wide"><label for="schedule-name">Nom</label><input class="input" id="schedule-name" name="name" required maxlength="100" value="${esc(s.name)}"></div><div class="form-field"><label for="schedule-action">Action</label><select class="input" id="schedule-action" name="action">${Object.entries(
      state.dashboard.actions,
    )
      .map(
        ([v, l]) =>
          `<option value="${v}" ${s.action === v ? "selected" : ""}>${esc(l)}</option>`,
      )
      .join(
        "",
      )}</select></div><div class="form-field"><label for="schedule-kind">Périodicité</label><select class="input" id="schedule-kind" name="kind">${[
      ["once", "Une seule fois"],
      ["daily", "Tous les jours"],
      ["weekly", "Chaque semaine"],
      ["interval", "À intervalle régulier"],
    ]
      .map(
        ([v, l]) =>
          `<option value="${v}" ${s.spec.kind === v ? "selected" : ""}>${l}</option>`,
      )
      .join(
        "",
      )}</select></div><div class="form-field"><label for="schedule-start">Date et heure de départ</label><input class="input" id="schedule-start" type="datetime-local" name="start" required value="${esc(s.spec.start_at.slice(0, 16))}"></div><div class="form-field" id="interval-field" ${s.spec.kind === "interval" ? "" : "hidden"}><label for="schedule-interval">Intervalle en minutes</label><input class="input" id="schedule-interval" name="interval" type="number" min="15" max="43200" value="${s.spec.interval_minutes || 1440}"><small>60 = une heure · 1440 = un jour.</small></div><div class="form-field wide" id="weekdays-field" ${s.spec.kind === "weekly" ? "" : "hidden"}><label>Jours de la semaine</label><div class="days">${["Lun", "Mar", "Mer", "Jeu", "Ven", "Sam", "Dim"].map((day, i) => `<label class="day"><input type="checkbox" name="weekday" value="${i}" ${(s.spec.weekdays || []).includes(i) ? "checked" : ""}>${day}</label>`).join("")}</div></div><label class="check-label"><input name="enabled" type="checkbox" ${s.enabled ? "checked" : ""}>Planification active</label></div><div class="form-error" id="schedule-error" role="alert"></div></div><div class="dialog-footer">${button("Annuler", "close-dialog")}<button class="button primary" type="submit">${icon("check")}Enregistrer</button></div></form>`,
  );
}
async function renderHistory() {
  const checks = state.historyTab === "checks";
  $("#main").innerHTML =
    heading(
      "Historique",
      "Retrouvez les exécutions, consultez les journaux et distinguez les erreurs de lecture des restrictions d’accès.",
      button(icon("refresh") + " Actualiser", "refresh-view"),
    ) +
    jobStrip() +
    `<div class="tab-bar"><button class="tab ${checks ? "" : "active"}" data-action="history-jobs">Exécutions</button><button class="tab ${checks ? "active" : ""}" data-action="history-checks">Tests de lecture</button></div><form class="filters" id="history-filter"><input type="search" class="input" name="q" placeholder="${checks ? "Chaîne ou état" : "Action ou message"}" aria-label="Filtrer les résultats" value="${esc(state.historyQuery)}"><input class="input" type="date" name="date" aria-label="Date de l’activité" value="${esc(state.historyDate)}"><button class="button" type="submit">Filtrer</button>${button("Réinitialiser", "clear-history")}</form><section class="panel" id="history-table"><div class="loading-state"><span class="spinner"></span>Lecture de l’historique…</div></section>`;
  try {
    const params = new URLSearchParams({
      q: state.historyQuery,
      date: state.historyDate,
      offset: state.historyOffset,
    });
    const data = await api((checks ? "/api/checks?" : "/api/jobs?") + params);
    if (checks !== (state.historyTab === "checks")) return;
    if (state.view !== "history") return;
    $("#history-table").innerHTML = data.items.length
      ? `<div class="table-wrap"><table class="data-table"><thead><tr>${(checks ? ["CHAÎNE", "RÉSULTAT", "LECTURE", "PAYS / RÉSEAU", "DATE"] : ["ACTION", "STATUT", "DÉCLENCHEMENT", "DÉBUT", "DURÉE", ""]).map((t) => `<th>${t}</th>`).join("")}</tr></thead><tbody>${data.items.map((r) => (checks ? `<tr><td><strong>${esc(r.name)}</strong><br><small class="muted">Tentative ${r.attempt}</small></td><td>${badge(r.status)}</td><td>${quality(r.decode)}</td><td class="muted">${esc(r.country)} · ${esc(r.network)}</td><td class="muted">${esc(date(r.checked_at))}</td></tr>` : `<tr><td><strong>${esc(state.dashboard.actions[r.action] || r.action)}</strong></td><td>${badge(r.status)}</td><td class="muted">${r.origin !== "manual" ? "Planifiée" : "Manuelle"}</td><td class="muted">${esc(date(r.started_at || r.created_at))}</td><td class="muted">${duration(r)}</td><td><button class="button small" data-action="job-detail" data-id="${r.id}">Voir le journal ${icon("arrow")}</button></td></tr>`)).join("")}</tbody></table></div><div class="table-footer"><span>${state.historyOffset + 1}–${state.historyOffset + data.items.length}</span><div class="pagination">${button("Précédent", "history-prev", false, state.historyOffset ? "" : "disabled")}${button("Suivant", "history-next", false, data.more ? "" : "disabled")}</div></div>`
      : empty(
          "Aucune exécution enregistrée ici",
          checks
            ? "Lancez une vérification pour obtenir des mesures."
            : "Les exécutions lancées depuis cette application ou son planificateur apparaîtront ici. Les anciens essais sont dans « Tests de lecture ».",
          "clock",
        );
  } catch (e) {
    toast(e.message, true);
  }
}
async function renderSources() {
  state.settings = await api("/api/settings");
  if (state.view !== "sources") return;
  const s = state.settings;
  $("#main").innerHTML =
    heading(
      "Sources de découverte",
      "Les collections fournissent des candidates. Leur présence dans une liste ne remplace jamais une validation.",
      button(icon("upload") + " Importer un M3U", "import") +
        button(icon("plus") + " Ajouter une collection", "add-source", true),
    ) +
    `<div class="source-summary"><div class="mini-stat"><strong>${s.inputs.length}</strong><span>Collections et référentiels</span></div><div class="mini-stat"><strong>${s.inputs.filter((x) => x.enabled).length}</strong><span>Sources actives</span></div><div class="mini-stat"><strong>${s.discovery.official_pages_per_run}</strong><span>Pages maximum par recherche</span></div></div><section class="panel"><div class="panel-header"><div><h2>Collections importées</h2><p>Les trois référentiels d’identité sont conservés pour dédupliquer les chaînes.</p></div>${button(icon("check") + " Enregistrer", "save-sources")}</div><div class="table-wrap"><table class="data-table"><thead><tr><th>COLLECTION / URL</th><th>DERNIER IMPORT</th><th>ACTIVE</th><th></th></tr></thead><tbody>${s.inputs
      .map((r, i) => {
        const sync = s.sync.find((x) => x.url === r.url) || {};
        const fixed = r.file.startsWith("api/");
        return `<tr><td><span class="source-title">${esc(r.file)}${fixed ? '<span class="badge gray">Référentiel</span>' : ""}</span><a class="source-url" href="${esc(safeLink(r.url))}" target="_blank" rel="noopener noreferrer">${esc(r.url)}</a></td><td>${sync.status ? badge(["cached", "updated", "unchanged"].includes(sync.status) ? "ready" : "error", { cached: "En cache", updated: "Actualisée", unchanged: "Inchangée", error: "Erreur", cache_corrupted: "Cache à renouveler" }[sync.status] || sync.status) : '<span class="muted">Pas encore importée</span>'}<small class="row-note">${esc(date(sync.observed, true))} ${fixed ? "· Métadonnées" : "· " + (sync.channels || 0) + " chaînes liées · " + (sync.selected || 0) + " flux retenus"}</small></td><td><label class="toggle"><input type="checkbox" class="input-toggle" data-index="${i}" ${r.enabled ? "checked" : ""} ${fixed ? "disabled" : ""} aria-label="Activer ${esc(r.file)}"><span></span></label></td><td>${fixed ? "" : `<button class="icon-button" data-action="remove-source" data-index="${i}" aria-label="Retirer ${esc(r.file)}">${icon("trash")}</button>`}</td></tr>`;
      })
      .join(
        "",
      )}</tbody></table></div></section><div class="notice info section-gap">${icon("shield")}<span>Le moteur visite aussi les lecteurs officiels référencés dans le catalogue, au-delà de ces collections. Les contenus payants sans autorisation, les comptes requis et les contournements de DRM restent exclus.</span></div>`;
}
async function renderSettings() {
  state.settings = await api("/api/settings");
  if (state.view !== "settings") return;
  const s = state.settings,
    d = state.dashboard;
  const field = (section, key, label, note, min, max, step = 1) =>
    `<div class="form-field"><label for="setting-${key}">${label}</label><input class="input" id="setting-${key}" name="${section}.${key}" type="number" min="${min}" max="${max}" step="${step}" value="${esc(s[section][key])}" required><small>${note}</small></div>`;
  $("#main").innerHTML =
    heading(
      "Paramètres",
      "Réglez l’effort de recherche, les contrôles et la publication. Les limites de sécurité restent actives.",
      button(
        icon("download") + " Télécharger une sauvegarde ZIP",
        "download",
        false,
        'data-name="sauvegarde.zip"',
      ),
    ) +
    `<div class="settings-grid"><form id="settings-form" class="panel"><details class="advanced"><summary>Réglages avancés de recherche et de lecture</summary><section class="form-section"><h2>Recherche et découverte</h2><p>Une recherche traite un lot borné puis poursuit les autres candidates lors des passages suivants.</p><div class="form-grid">${field("discovery", "exploration_minutes", "Durée maximale d’exploration", "Minutes par recherche, entre 1 et 45.", 1, 45)}${field("discovery", "official_pages_per_run", "Pages officielles par passage", "Maximum de pages visitées par recherche.", 1, 100)}${field("discovery", "retry_hours", "Délai avant nouvel essai", "Heures entre deux explorations de la même piste.", 1, 720)}${field("discovery", "refresh_hours", "Actualisation des collections", "Heures de cache avant de rechercher un changement.", 1, 168)}</div></section><section class="form-section"><h2>Vérification de lecture</h2><p>Le test décode réellement la vidéo et l’audio. La sélection de la meilleure qualité reste automatique.</p><div class="form-grid">${field("verification", "attempts", "Nombre de tentatives", "Entre 2 et 5 avant certaines conclusions.", 2, 5)}${field("verification", "sample_seconds", "Échantillon vidéo", "Secondes de lecture effective, entre 2 et 15.", 2, 15)}${field("verification", "http_timeout", "Délai HTTP", "Secondes par requête réseau.", 3, 60)}${field("verification", "request_delay", "Pause entre requêtes", "Secondes ; évite de surcharger les diffuseurs.", 0.2, 30, 0.1)}${field("verification", "process_timeout", "Délai du décodeur", "Secondes maximales par processus.", 10, 120)}${field("verification", "source_timeout", "Budget par flux", "Secondes maximales, toutes tentatives comprises.", 30, 300)}</div></section></details>${maintenancePanel(s)}<section class="form-section"><div class="settings-toggle"><div><h2>Publication automatique</h2><p>Une mise à jour complète publie les fichiers validés sur GitHub. Les autres recherches génèrent les résultats localement ; « Publier » les envoie ensuite.</p></div><label class="toggle"><input type="checkbox" name="auto_publish" ${s.application.auto_publish ? "checked" : ""} aria-label="Publier automatiquement après une mise à jour complète"><span></span></label></div></section><div class="form-footer"><button class="button primary" type="submit">${icon("check")}Enregistrer les paramètres</button></div></form><div><section class="panel panel-pad"><h2>Connexion à Kodi</h2><p class="help-text section-gap">Renseignez cette adresse une seule fois dans Client IPTV Simple. Kodi peut ensuite recharger la liste automatiquement.</p>${d.kodi_url ? `<div class="field-link"><span>${esc(d.kodi_url)}</span><button class="icon-button" data-action="copy" data-value="${esc(d.kodi_url)}" aria-label="Copier l’URL">${icon("copy")}</button></div>` : '<p class="help-text">Publication non configurée.</p>'}<div class="spacer"></div>${button("Voir les instructions Kodi", "kodi")}</section><section class="panel panel-pad section-gap"><h2>Diagnostic de l’installation</h2><div class="spacer"></div><div class="detail-list"><div class="detail-line"><span>FFmpeg</span><span>${badge(d.diagnostics.ffmpeg ? "ready" : "error", d.diagnostics.ffmpeg ? "Disponible" : "Absent")}</span></div><div class="detail-line"><span>Git</span><span>${badge(d.diagnostics.git ? "ready" : "error", d.diagnostics.git ? "Disponible" : "Absent")}</span></div><div class="detail-line"><span>Planificateur</span><span class="badge ${schedulerHealth()[1]}">${schedulerHealth()[0]}</span></div><div class="detail-line"><span>Dépôt GitHub</span><span>${d.repository ? link(d.repository, "Ouvrir") : "Non configuré"}</span></div></div><div class="line-divider"></div><div class="detail-line"><span>Dernier envoi GitHub</span><span>${esc(date(d.publication?.published_at))}</span></div><p class="help-text section-gap">Les identifiants GitHub restent dans le gestionnaire d’identifiants Git du PC. L’interface ne demande et ne stocke aucun jeton.</p>${d.site_url ? link(d.site_url, "Voir la publication") : ""}</section><section class="panel panel-pad section-gap"><h2>Données et application</h2><p class="help-text section-gap">La sauvegarde contient le catalogue, les préférences, les horaires et les historiques. Elle exclut les identifiants GitHub et les vidéos.</p><div class="button-group">${button("Créer un point de restauration", "snapshot")}${button("Arrêter l’interface", "shutdown")}</div></section></div></div>`;
}
async function startJob(action, parameters = {}) {
  const data = await api("/api/jobs", { action, parameters });
  await refreshData(false);
  await showJob(data.id);
  toast("Tâche ajoutée à la file. Elle continue si vous fermez cette fenêtre.");
}
async function showJob(id) {
  openDialog(
    state.dashboard.actions[(await api("/api/jobs?id=" + id)).job.action] ||
      "Exécution",
    `<div class="dialog-content"><div id="job-status"></div><pre class="log" id="job-log" tabindex="0" aria-label="Journal de l’exécution">Chargement…</pre><p class="help-text">Fermer cette fenêtre n’arrête pas la tâche. Le journal est conservé sur ce PC.</p></div><div class="dialog-footer"><button class="button" data-action="copy-log">${icon("copy")}Copier le journal</button><button class="button danger" id="cancel-job-button" data-action="cancel-job" data-id="${id}">${icon("pause")}Arrêter la tâche</button></div>`,
    "EXÉCUTION ET JOURNAL",
  );
  state.jobId = id;
  await refreshJob();
  if (state.jobId === id && !$("#cancel-job-button")?.disabled)
    dialogTimer = setInterval(refreshJob, 1500);
}
async function refreshJob() {
  if (!state.jobId) return;
  try {
    const data = await api("/api/jobs?id=" + state.jobId);
    if (data.job.id !== state.jobId || !$("#job-log")) return;
    const j = data.job,
      active = ["queued", "running"].includes(j.status);
    $("#job-status").innerHTML =
      `<div class="job-status-line">${active ? '<span class="spinner"></span>' : icon(j.status === "succeeded" ? "check" : "clock")}<span>${esc(j.status === "running" ? "Traitement en cours" : j.message)}<br><small class="muted">${esc(date(j.started_at || j.created_at))}</small></span>${badge(j.status)}</div>${active ? '<div class="progress indeterminate"></div>' : ""}`;
    if (!active)
      $("#job-status").insertAdjacentHTML("beforeend", jobSummary(data.result));
    const log = $("#job-log"),
      bottom = log.scrollHeight - log.clientHeight - log.scrollTop < 50;
    log.textContent = data.log || "En attente du démarrage du processus…";
    if (bottom) log.scrollTop = log.scrollHeight;
    $("#cancel-job-button").disabled = !active;
    if (!active) {
      clearInterval(dialogTimer);
      await refreshData(false);
      if (["playlist", "channels"].includes(state.view)) await loadChannels();
      if (state.view === "searches") renderSearches();
      if (state.view === "history") await renderHistory();
    }
  } catch (e) {
    toast(e.message, true);
  }
}
function kodiHelp() {
  const d = state.dashboard;
  openDialog(
    "Connecter votre Kodi",
    `<div class="dialog-content"><p class="help-text">Sur le Raspberry Pi, dans Kodi avec l’extension Client IPTV Simple :</p><div class="help-step"><span>1</span><div><strong>Choisir une liste distante</strong>Ouvrez Configurer → Général et choisissez une adresse Internet pour la playlist M3U.</div></div><div class="field-link"><span>${esc(d.kodi_url || "Publication GitHub à configurer")}</span>${d.kodi_url ? `<button class="icon-button" data-action="copy" data-value="${esc(d.kodi_url)}" aria-label="Copier l’URL">${icon("copy")}</button>` : ""}</div><div class="help-step"><span>2</span><div><strong>Activer le guide TV</strong>Le lien XMLTV est inclus dans l’en-tête M3U. Si Kodi demande une adresse EPG distincte, utilisez celle ci-dessous.</div></div><div class="field-link"><span>${esc(d.epg["swiss-fr-internet"]?.url || "Aucun guide actuellement validé")}</span>${d.epg["swiss-fr-internet"]?.url ? `<button class="icon-button" data-action="copy" data-value="${esc(d.epg["swiss-fr-internet"].url)}" aria-label="Copier le guide">${icon("copy")}</button>` : ""}</div><div class="help-step"><span>3</span><div><strong>Recharger automatiquement</strong>Activez l’actualisation périodique de la liste, par exemple toutes les 60 minutes, puis actualisez les chaînes et le guide.</div></div><div class="notice info">${icon("check")}<span>L’adresse reste fixe. Votre PC teste et publie ; le Raspberry Pi lit la dernière liste disponible. Le PC peut être éteint pendant la lecture dans Kodi.</span></div></div>`,
    "INSTALLATION",
  );
}
function importDialog() {
  openDialog(
    "Importer une playlist",
    `<form id="import-form"><div class="dialog-content"><p class="help-text">Les flux importés restent des candidates tant que la provenance et la lecture ne sont pas validées.</p><div class="form-grid"><div class="form-field wide"><label for="import-origin">Adresse de provenance vérifiable</label><input class="input" id="import-origin" name="origin" type="url" placeholder="https://github.com/auteur/projet/…" required></div><div class="form-field wide"><label for="import-file">Fichier M3U / M3U8 (2 Mo maximum)</label><input class="input" id="import-file" type="file" accept=".m3u,.m3u8"></div><div class="form-field wide"><label for="import-text">Contenu de la playlist</label><textarea class="input" id="import-text" name="text" placeholder="#EXTM3U" required></textarea></div></div><p class="form-error" id="import-error" role="alert"></p></div><div class="dialog-footer">${button("Annuler", "close-dialog")}<button class="button primary" type="submit">Importer les candidates</button></div></form>`,
  );
}
async function refreshData(render = true) {
  if (state.closed || (render && refreshBusy)) return;
  refreshBusy = true;
  try {
    const last = state.dashboard?.generated_at;
    const d = await api("/api/dashboard");
    if (state.dashboard?.now && d.now < state.dashboard.now) return;
    state.dashboard = d;
    if (
      render &&
      !$("#dialog").open &&
      !$("#main").contains(document.activeElement)
    ) {
      if (state.view === "schedules") renderSchedules();
      if (
        last !== d.generated_at &&
        ["channels", "playlist"].includes(state.view)
      )
        await loadChannels();
      if (last !== d.generated_at && state.view === "searches")
        renderSearches();
    }
    $("#nav-count").textContent =
      state.dashboard.counts.generated.toLocaleString("fr-CH");
    $("#footer-status").textContent =
      "Dernier test · " + relative(state.dashboard.latest_check);
    $("#footer-status").classList.remove("connection-error");
    if (
      render &&
      state.view === "dashboard" &&
      !$("#dialog").open &&
      !$("#main").contains(document.activeElement)
    ) {
      const opened = Array.from(
        document.querySelectorAll("#main details[open]"),
        (d) => d.querySelector("summary")?.textContent,
      );
      renderDashboard();
      document.querySelectorAll("#main details").forEach((d) => {
        if (opened.includes(d.querySelector("summary")?.textContent))
          d.open = true;
      });
    }
  } catch (e) {
    $("#footer-status").textContent = "Connexion à l’interface interrompue";
    $("#footer-status").classList.add("connection-error");
  } finally {
    refreshBusy = false;
  }
}
async function route() {
  state.view = Object.hasOwn(names, location.hash.slice(1))
    ? location.hash.slice(1)
    : "dashboard";
  state.filters = {
    q: "",
    status: "",
    country: "",
    category: "",
    favorite: false,
  };
  if (state.guideFilter && state.view === "playlist")
    state.filters.status = "no_guide";
  state.guideFilter = false;
  state.offset = 0;
  channelRequest++;
  window.scrollTo(0, 0);
  if (!$("#shade").hidden) menu(false);
  $("#sidebar").classList.remove("open");
  $("#menu-button").setAttribute("aria-expanded", "false");
  document.querySelectorAll("[data-nav]").forEach((a) => {
    if (
      a.dataset.nav ===
      (["channels", "sources"].includes(state.view) ? "searches" : state.view)
    )
      a.setAttribute("aria-current", "page");
    else a.removeAttribute("aria-current");
  });
  $("#breadcrumb").textContent = names[state.view];
  document.title = names[state.view] + " · Swiss IPTV FR";
  try {
    if (state.view === "dashboard") renderDashboard();
    if (state.view === "channels" || state.view === "playlist")
      renderChannelPage(state.view === "playlist");
    if (state.view === "searches") renderSearches();
    if (state.view === "schedules") renderSchedules();
    if (state.view === "history") await renderHistory();
    if (state.view === "sources") await renderSources();
    if (state.view === "settings") await renderSettings();
  } catch (e) {
    $("#main").innerHTML = `<div class="api-error">${esc(e.message)}</div>`;
  }
}
document.addEventListener("click", async (event) => {
  const el = event.target.closest("[data-action]");
  if (!el || el.disabled) return;
  const a = el.dataset.action;
  try {
    if (a === "guide-gaps") {
      state.guideFilter = true;
      location.hash = "playlist";
      return;
    }
    if (a === "history-prev" || a === "history-next" || a === "clear-history") {
      if (a === "clear-history") {
        state.historyQuery = "";
        state.historyDate = "";
        state.historyOffset = 0;
      } else
        state.historyOffset = Math.max(
          0,
          state.historyOffset + (a === "history-prev" ? -50 : 50),
        );
      return await renderHistory();
    }
    if (a === "snapshot") {
      await api("/api/snapshot", {});
      await renderSettings();
      return toast("Point de restauration créé.");
    }
    if (a === "restore") {
      return openDialog(
        "Restaurer cette sauvegarde ?",
        `<div class="dialog-content">Une copie de sécurité sera créée. Le catalogue et les horaires seront remplacés. Les tâches et l’envoi automatique seront suspendus. Les droits publics devront être réévalués lors d’une mise à jour complète. Le dépôt, le profil réseau et les fichiers en ligne restent inchangés.</div><div class="dialog-footer">${button("Annuler", "close-dialog")}${button("Restaurer et suspendre", "restore-now")}</div>`,
      );
    }
    if (a === "restore-now") {
      await api("/api/restore", { name: $("#restore-point").value });
      $("#dialog").close();
      await refreshData(false);
      await renderSettings();
      return toast(
        "Restauration terminée. Planifications et envoi automatique en pause.",
      );
    }
    if (a === "check-version") {
      await api("/api/version", {});
      await refreshData(false);
      await renderSettings();
      return;
    }
    if (a === "confirm-pages") {
      await api("/api/confirm", {});
      await refreshData(false);
      renderDashboard();
      return toast("Fichiers en ligne confirmés.");
    }
    if (a === "audit-disk" || a === "clean-disk") {
      const result = await api("/api/maintenance", {
        days: Number($("#keep-days").value),
        apply: a === "clean-disk",
      });
      if (a === "clean-disk") {
        $("#dialog").close();
        return toast(result.count + " fichiers nettoyés.");
      }
      return openDialog(
        "Espace de stockage",
        `<div class="dialog-content"><p>${Math.round(result.total / 1048576)} Mio de preuves d’exploration. ${result.count} fichiers non référencés de plus de ${result.days} jours, soit ${Math.round(result.reclaim / 1048576)} Mio récupérables.</p>${result.examples.map((n) => `<p class="url-block">${esc(n)}</p>`).join("")}</div><div class="dialog-footer">${button("Fermer", "close-dialog")}${result.count ? button("Supprimer ces fichiers", "clean-disk") : ""}</div>`,
      );
    }
    if (a.startsWith("run-") && !["run-schedule"].includes(a))
      return await startJob(a.slice(4));
    if (a === "close-dialog") return $("#dialog").close();
    if (a === "job-detail") return await showJob(el.dataset.id);
    if (a === "channel-detail") return await showChannel(el.dataset.id);
    if (a === "preview") return preview(el.dataset.id, el.dataset.name);
    if (a === "kodi") return kodiHelp();
    if (a === "import") return importDialog();
    if (a === "copy") {
      await navigator.clipboard.writeText(el.dataset.value);
      return toast("Copié dans le presse-papiers.");
    }
    if (a === "copy-log") {
      await navigator.clipboard.writeText($("#job-log").textContent);
      return toast("Journal copié.");
    }
    if (a === "cancel-job") {
      el.disabled = true;
      await api("/api/jobs/cancel", { id: el.dataset.id });
      toast("Arrêt demandé. Le processus va se terminer.");
      return await refreshJob();
    }
    if (a === "download") {
      location.href =
        "/api/download?name=" + encodeURIComponent(el.dataset.name);
      return;
    }
    if (a === "refresh-view") {
      await refreshData(false);
      return route();
    }
    if (a === "filter-status") {
      state.filters.status = el.dataset.value;
      state.offset = 0;
      document
        .querySelectorAll('[data-action="filter-status"]')
        .forEach((c) => c.classList.toggle("active", c === el));
      return loadChannels();
    }
    if (a === "filter-favorite") {
      state.filters.favorite = !state.filters.favorite;
      el.classList.toggle("active", state.filters.favorite);
      state.offset = 0;
      return loadChannels();
    }
    if (a === "favorite") {
      const r = state.channels.find((c) => c.id === el.dataset.id);
      return await preference([r.id], { favorite: !r.favorite });
    }
    if (a === "verify-channel")
      return await startJob("verify", { channel_id: el.dataset.id });
    if (a === "verify-source")
      return await startJob("verify", { source_ids: [el.dataset.id] });
    if (a === "bulk-enable" || a === "bulk-hide")
      return await preference([...state.selected], {
        enabled: a === "bulk-enable",
      });
    if (a === "bulk-clear") {
      state.selected.clear();
      document
        .querySelectorAll(".channel-select,#select-page")
        .forEach((c) => (c.checked = false));
      return syncBulk();
    }
    if (a === "bulk-verify") {
      if (state.selected.size > 100)
        throw new Error(
          "Sélectionnez au maximum 100 chaînes par lot de vérification.",
        );
      return await startJob("verify", { channel_ids: [...state.selected] });
    }
    if (a === "page-next" || a === "page-prev") {
      state.offset = Math.max(
        0,
        state.offset + (a === "page-next" ? state.limit : -state.limit),
      );
      return loadChannels();
    }
    if (a === "undo-order" && state.undo)
      return await saveOrder(state.undo, true);
    if (a === "reset-order") return await saveOrder([]);
    if (a === "move-up" || a === "move-down") {
      const index = state.playlist.findIndex((c) => c.id === el.dataset.id);
      return await moveChannel(
        el.dataset.id,
        index + (a === "move-up" ? -1 : 1),
      );
    }
    if (a === "new-schedule" || a === "edit-schedule")
      return scheduleDialog(el.dataset.id);
    if (a === "run-schedule") {
      const s = state.dashboard.schedules.find((x) => x.id === el.dataset.id);
      return await startJob(s.action);
    }
    if (a === "remove-schedule") {
      const id = el.dataset.id;
      return openDialog(
        "Supprimer cette planification ?",
        `<div class="dialog-content"><p>Les résultats et l’historique seront conservés. Cette tâche ne sera plus lancée automatiquement.</p></div><div class="dialog-footer">${button("Conserver", "close-dialog")}${button("Supprimer la planification", "confirm-remove-schedule", false, `data-id="${id}"`)}</div>`,
      );
    }
    if (a === "confirm-remove-schedule") {
      await api("/api/schedules/remove", { id: el.dataset.id });
      $("#dialog").close();
      await refreshData(false);
      renderSchedules();
      return toast("Planification supprimée.");
    }
    if (a === "install-scheduler") {
      el.disabled = true;
      el.textContent = "Activation…";
      await api("/api/scheduler/install", {});
      await refreshData(false);
      await route();
      return toast(
        "Planificateur activé. Les tâches fonctionneront interface fermée.",
      );
    }
    if (a === "history-jobs" || a === "history-checks") {
      state.historyOffset = 0;
      state.historyQuery = "";
      state.historyDate = "";
      state.historyTab = a === "history-checks" ? "checks" : "jobs";
      return renderHistory();
    }
    if (a === "add-source")
      return openDialog(
        "Ajouter une collection",
        `<form id="source-form"><div class="dialog-content"><div class="form-grid"><div class="form-field wide"><label for="source-url">URL publique de la collection</label><input class="input" id="source-url" name="url" type="url" required placeholder="https://…/francais.m3u"></div><div class="form-field wide"><label for="source-file">Nom local</label><input class="input" id="source-file" name="file" pattern="[A-Za-z0-9_.-]+\\.m3u8?" required placeholder="ma-collection.m3u"><small>Un nom unique se terminant par .m3u ou .m3u8.</small></div></div><p class="form-error" id="source-error" role="alert"></p></div><div class="dialog-footer">${button("Annuler", "close-dialog")}<button class="button primary" type="submit">Ajouter et enregistrer</button></div></form>`,
      );
    if (a === "remove-source") {
      const index = Number(el.dataset.index),
        r = state.settings.inputs[index];
      return openDialog(
        "Retirer cette collection ?",
        `<div class="dialog-content"><p>${esc(r.file)}</p><p class="help-text">Les flux déjà présents restent dans le catalogue. Cette collection ne sera plus importée.</p></div><div class="dialog-footer">${button("Conserver", "close-dialog")}${button("Retirer la collection", "confirm-remove-source", false, `data-index="${index}"`)}</div>`,
      );
    }
    if (a === "confirm-remove-source") {
      const inputs = state.settings.inputs.filter(
        (_, i) => i !== Number(el.dataset.index),
      );
      await api("/api/settings", { inputs });
      $("#dialog").close();
      await renderSources();
      return toast("Collection retirée.");
    }
    if (a === "save-sources") {
      state.settings.inputs.forEach((r, i) => {
        const input = $(`.input-toggle[data-index="${i}"]`);
        if (input) r.enabled = input.checked;
      });
      await api("/api/settings", { inputs: state.settings.inputs });
      return toast("Sources de recherche enregistrées.");
    }
    if (a === "preview-picker") {
      const data = await api("/api/channels?status=ready&limit=2000");
      return openDialog(
        "Choisir une chaîne à regarder",
        `<div class="dialog-content"><p class="help-text">Seuls les flux disposant d’une lecture et d’une validation récentes peuvent être prévisualisés.</p><input id="picker-search" class="input" type="search" placeholder="Filtrer les chaînes" aria-label="Filtrer les chaînes"><div class="button-group picker">${
          data.items
            .filter((r) => r.preview)
            .map((r) =>
              button(
                icon("play") + " " + esc(r.name),
                "preview",
                false,
                `data-id="${r.source_id}" data-name="${esc(r.name)}"`,
              ),
            )
            .join("") ||
          empty(
            "Aucun flux éligible à l’aperçu",
            "Lancez une mise à jour complète pour vérifier les chaînes.",
            "tv",
          )
        }</div></div>`,
      );
    }
    if (a === "shutdown")
      return openDialog(
        "Fermer le centre de contrôle ?",
        `<div class="dialog-content"><p>Le serveur de l’interface s’arrête. Les tâches en cours et les horaires restent actifs.</p><p class="help-text">Pour revenir, ouvrez Ouvrir_Swiss_IPTV.cmd.</p></div><div class="dialog-footer">${button("Rester ici", "close-dialog")}${button("Arrêter l’interface", "confirm-shutdown")}</div>`,
      );
    if (a === "confirm-shutdown") {
      await api("/api/shutdown", {});
      state.closed = true;
      $("#dialog").close();
      $("#main").innerHTML = empty(
        "Centre de contrôle fermé",
        "Rouvrez Ouvrir_Swiss_IPTV.cmd pour retrouver votre espace. Les tâches planifiées continuent.",
        "check",
      );
      $("#footer-status").textContent = "Interface arrêtée";
      return;
    }
  } catch (e) {
    toast(e.message, true);
    if (a === "install-scheduler") {
      el.disabled = false;
      el.textContent = "Réessayer l’activation";
    }
  }
});
document.addEventListener("input", (event) => {
  if (event.target.id === "picker-search")
    document
      .querySelectorAll(".picker button")
      .forEach(
        (b) =>
          (b.hidden = !b.textContent
            .toLowerCase()
            .includes(event.target.value.toLowerCase())),
      );
  if (event.target.id === "channel-search") {
    state.filters.q = event.target.value;
    state.offset = 0;
    clearTimeout(filterTimer);
    filterTimer = setTimeout(loadChannels, 220);
  }
});
document.addEventListener("change", async (event) => {
  const t = event.target;
  try {
    if (t.classList.contains("position")) {
      if (!t.checkValidity() || !t.value) {
        await loadChannels();
        return toast("Position hors de la liste.", true);
      }
      return await moveChannel(t.dataset.id, Number(t.value) - 1);
    }
    if (t.id === "country-filter" || t.id === "category-filter") {
      state.filters[t.id === "country-filter" ? "country" : "category"] =
        t.value;
      state.offset = 0;
      return loadChannels();
    }
    if (t.classList.contains("channel-enable")) {
      try {
        await preference([t.dataset.id], { enabled: t.checked });
      } catch (e) {
        t.checked = !t.checked;
        throw e;
      }
    }
    if (t.classList.contains("channel-select")) {
      if (t.checked) state.selected.add(t.dataset.id);
      else state.selected.delete(t.dataset.id);
      syncBulk();
    }
    if (t.id === "select-page") {
      state.channels.forEach((r) =>
        t.checked ? state.selected.add(r.id) : state.selected.delete(r.id),
      );
      document
        .querySelectorAll(".channel-select")
        .forEach((c) => (c.checked = t.checked));
      syncBulk();
    }
    if (t.classList.contains("schedule-toggle")) {
      const s = state.dashboard.schedules.find((x) => x.id === t.dataset.id);
      try {
        await api("/api/schedules", { ...s, enabled: t.checked });
        await refreshData(false);
        renderSchedules();
        toast(t.checked ? "Planification activée." : "Planification en pause.");
      } catch (e) {
        t.checked = !t.checked;
        throw e;
      }
    }
    if (t.id === "schedule-kind") {
      $("#interval-field").hidden = t.value !== "interval";
      $("#weekdays-field").hidden = t.value !== "weekly";
    }
    if (t.classList.contains("input-toggle") && state.settings)
      state.settings.inputs[Number(t.dataset.index)].enabled = t.checked;
    if (t.id === "import-file" && t.files[0]) {
      if (t.files[0].size > 2000000)
        throw new Error("Le fichier dépasse 2 Mo.");
      $("#import-text").value = await t.files[0].text();
    }
  } catch (e) {
    toast(e.message, true);
  }
});
document.addEventListener("submit", async (event) => {
  const f = event.target;
  if (f.id === "history-filter") {
    event.preventDefault();
    const data = new FormData(f);
    state.historyQuery = data.get("q");
    state.historyDate = data.get("date");
    state.historyOffset = 0;
    return await renderHistory();
  }
  if (
    !["schedule-form", "settings-form", "import-form", "source-form"].includes(
      f.id,
    )
  )
    return;
  event.preventDefault();
  const submit = f.querySelector('[type="submit"]');
  submit.disabled = true;
  try {
    const v = new FormData(f);
    if (f.id === "schedule-form") {
      const spec = { kind: v.get("kind"), start_at: v.get("start") };
      if (spec.kind === "interval")
        spec.interval_minutes = Number(v.get("interval"));
      if (spec.kind === "weekly")
        spec.weekdays = v.getAll("weekday").map(Number);
      await api("/api/schedules", {
        id: f.dataset.id || undefined,
        name: v.get("name"),
        action: v.get("action"),
        enabled: v.has("enabled"),
        spec,
      });
      $("#dialog").close();
      await refreshData(false);
      if (state.view === "schedules") renderSchedules();
      toast("Planification enregistrée.");
    }
    if (f.id === "settings-form") {
      const body = {
        verification: {},
        discovery: {},
        application: { auto_publish: v.has("auto_publish") },
      };
      for (const [key, value] of v) {
        if (key.includes(".")) {
          const [section, field] = key.split(".");
          body[section][field] = Number(value);
        }
      }
      body.application.notifications = v.has("notifications");
      body.application.cleanup = v.has("cleanup");
      body.application.retention_days = Number(v.get("retention_days"));
      await api("/api/settings", body);
      await refreshData(false);
      toast(
        "Paramètres enregistrés. Les prochains lancements les utiliseront.",
      );
    }
    if (f.id === "import-form") {
      const data = await api("/api/import", {
        origin: v.get("origin"),
        text: v.get("text"),
      });
      $("#dialog").close();
      await refreshData(false);
      toast(`${data.added} nouveau(x) flux importé(s), encore à valider.`);
      if (state.view === "channels") await loadChannels();
    }
    if (f.id === "source-form") {
      const inputs = [
        ...state.settings.inputs,
        { url: v.get("url"), file: v.get("file"), enabled: true },
      ];
      await api("/api/settings", { inputs });
      $("#dialog").close();
      await renderSources();
      toast("Collection ajoutée.");
    }
  } catch (e) {
    const box = f.querySelector(".form-error");
    if (box) box.textContent = e.message;
    else toast(e.message, true);
  } finally {
    submit.disabled = false;
  }
});
window.addEventListener("dialog-replaced", () => {
  clearInterval(dialogTimer);
  state.jobId = null;
});
$("#dialog").addEventListener("close", () => {
  if ($("#dialog").open) return;
  clearInterval(dialogTimer);
  state.jobId = null;
  if (!$("#dialog").open) releaseVideo();
});
$("#close-dialog").addEventListener("click", () => $("#dialog").close());
$("#dialog").addEventListener("click", (e) => {
  if (e.target === $("#dialog")) {
    const rect = e.target.getBoundingClientRect();
    if (
      e.clientX < rect.left ||
      e.clientX > rect.right ||
      e.clientY < rect.top ||
      e.clientY > rect.bottom
    )
      e.target.close();
  }
});
$("#theme-button").addEventListener("click", () => {
  const dark = document.documentElement.dataset.theme !== "dark";
  document.documentElement.dataset.theme = dark ? "dark" : "light";
  localStorage.setItem("swiss-iptv-theme", dark ? "dark" : "light");
  $("#theme-button").innerHTML = icon(dark ? "sun" : "moon");
});
function menu(open) {
  $("#sidebar").classList.toggle("open", open);
  $("#menu-button").setAttribute("aria-expanded", String(open));
  $("#shade").hidden = !open;
  $(".workspace").inert = open;
  if (open) $("#close-menu").focus();
  else if (matchMedia("(max-width:650px)").matches) $("#menu-button").focus();
}
$("#menu-button").addEventListener("click", () => menu(true));
for (const selector of ["#close-menu", "#shade"])
  $(selector).addEventListener("click", () => menu(false));
$("#sidebar").addEventListener("click", (e) => {
  if (e.target.closest("a") && !$("#shade").hidden) menu(false);
});
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape" && !$("#shade").hidden) menu(false);
  if (e.key === "Enter" && e.target.classList.contains("position")) {
    e.preventDefault();
    e.target.blur();
  }
});
matchMedia("(max-width:650px)").addEventListener("change", () => menu(false));
$(".skip-link").addEventListener("click", (e) => {
  e.preventDefault();
  $("#main").focus();
});
async function saveOrder(ids, undo = false) {
  const old = state.playlist.some((c) => c.sort_order != null)
    ? state.playlist.map((c) => c.id)
    : [];
  await api("/api/order", { ids });
  state.undo = undo ? null : old;
  await refreshData(false);
  await loadChannels();
  toast("Ordre enregistré. Générer pour appliquer.");
}
async function moveChannel(id, index) {
  if (Object.values(state.filters).some(Boolean))
    throw new Error("Retirez les filtres pour déplacer une chaîne.");
  const ids = state.playlist.map((c) => c.id),
    old = ids.indexOf(id);
  if (old < 0 || index === old || index < 0 || index >= ids.length) return;
  ids.splice(index, 0, ...ids.splice(old, 1));
  await saveOrder(ids);
}
let dragId;
document.addEventListener("dragstart", (e) => {
  const row = e.target.closest("tr[draggable=true]");
  dragId = row?.dataset.channel;
  if (dragId) e.dataTransfer.setData("text/plain", dragId);
});
document.addEventListener("dragover", (e) => {
  if (dragId && e.target.closest("tr[draggable=true]")) e.preventDefault();
});
document.addEventListener("drop", async (e) => {
  const row = e.target.closest("tr[draggable=true]");
  if (!row || !dragId) return;
  e.preventDefault();
  try {
    await moveChannel(
      dragId,
      state.playlist.findIndex((c) => c.id === row.dataset.channel),
    );
  } catch (err) {
    toast(err.message, true);
  }
});
document.addEventListener("dragend", () => {
  dragId = null;
});
window.addEventListener("hashchange", () => state.dashboard && route());
(async () => {
  hydrateIcons();
  document.documentElement.dataset.theme =
    localStorage.getItem("swiss-iptv-theme") || "light";
  $("#theme-button").innerHTML = icon(
    document.documentElement.dataset.theme === "dark" ? "sun" : "moon",
  );
  try {
    const initial = await api("/api/bootstrap");
    state.csrf = initial.csrf;
    state.dashboard = initial.dashboard;
    $("#nav-count").textContent =
      state.dashboard.counts.generated.toLocaleString("fr-CH");
    $("#footer-status").textContent =
      "Dernier test · " + relative(state.dashboard.latest_check);
    await route();
    setInterval(() => {
      if (!document.hidden && !state.closed) refreshData();
    }, 5000);
  } catch (e) {
    $("#main").innerHTML =
      `<div class="api-error"><h2>Le centre de contrôle n’a pas pu se charger</h2><p>${esc(e.message)}</p>${button("Réessayer", "refresh-view")}</div>`;
  }
})();
