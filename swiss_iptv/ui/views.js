import { esc, date, relative, button, icon, badge, state } from "./client.js";

const labels = {
  unknown: "Non classée",
  general: "Généraliste",
  generalist: "Généraliste",
  entertainment: "Divertissement",
  kids: "Jeunesse",
  news: "Information",
  regional: "Régionale",
  music: "Musique",
  series: "Séries",
  movies: "Cinéma",
  sports: "Sport",
  education: "Éducation",
  business: "Économie",
  legislative: "Parlement",
  religious: "Religion",
  weather: "Météo",
  comedy: "Humour",
  documentary: "Documentaire",
  lifestyle: "Art de vivre",
  interactive: "Interactif",
  outdoor: "Plein air",
  animation: "Animation",
  culture: "Culture",
};
export const category = (v) =>
  (v || "unknown")
    .split(",")
    .map(
      (x) =>
        labels[x.toLowerCase()] ||
        x
          .replace(/regional/gi, "Régionale")
          .replace(/generalist/gi, "Généraliste")
          .replace(/news/gi, "Information"),
    )
    .join(" · ");
export function duration(r) {
  if (!r.started_at || !r.finished_at) return "—";
  const seconds = Math.round(
    (new Date(r.finished_at) - new Date(r.started_at)) / 1000,
  );
  return seconds < 60
    ? Math.max(1, seconds) + " s"
    : Math.floor(seconds / 60) + " min " + (seconds % 60) + " s";
}
export function score(s, days = 7) {
  const n = s?.["n" + days];
  return n
    ? `${s["rate" + days]} % · ${n} test${n > 1 ? "s" : ""} / ${days} j`
    : "—";
}
export function sourceInfo(s) {
  const status = {
    confirmed: "Piste française",
    untagged: "Service francophone · Audio sans balise",
    documented: "Service francophone documenté",
  };
  return `<div class="source-info">${s.selected ? badge("ready", "Source du M3U local") : s.eligible ? badge("available", "Secours disponible") : ""} ${esc(status[s.audio_status] || "")}<p>Lectures réussies · ${score(s.stability)} · ${score(s.stability, 30)}</p>
 ${s.guide_id ? "Guide XMLTV · " + esc(s.guide_id) : ""}
 ${s.exception ? `<p>Exception linguistique · ${esc(date(s.review?.reviewed_at))} · ${esc(s.exception)}</p>` : ""}</div>`;
}
function diff(changes = {}) {
  const kinds = {
    added: "Ajouts",
    removed: "Retraits",
    lower: "Qualité en baisse",
    higher: "Qualité en hausse",
    source_changed: "Source remplacée",
  };
  return (
    Object.entries(kinds)
      .filter(([k]) => changes[k]?.length)
      .map(
        ([k, label]) =>
          `<details class="delta"><summary>${label} · ${changes[k].length}</summary><p>${esc(changes[k].join(", "))}</p></details>`,
      )
      .join("") ||
    '<p class="muted">Aucun changement de chaîne, de qualité ou de source.</p>'
  );
}
export function reportPanel(d) {
  const sent = d.publication || {},
    checked = d.online || {},
    latest = d.last_run || {};
  const inSync = checked.verified_at && checked.generated_at === d.generated_at;
  const waiting =
    sent.generated_at && sent.generated_at !== checked.generated_at;
  const last = d.cycle;
  const cycle = d.cycle_report || {};
  const failed = d.jobs.find((j) =>
    ["failed", "interrupted", "succeeded"].includes(j.status),
  );
  const problems = !!(
    d.hold?.reason ||
    ["interrupted", "failed"].includes(last?.status) ||
    (failed && failed.status !== "succeeded")
  );
  const stateText = d.hold?.reason
    ? "Envoi suspendu"
    : waiting
      ? "Confirmation en attente"
      : inSync
        ? "Disponible sur Pages"
        : checked.verified_at
          ? "Nouvelle version locale"
          : "Publication à vérifier";
  return `<section class="panel panel-pad edition"><div class="edition-title"><div><span class="eyebrow">LISTE DISTANTE · KODI</span><h2>${stateText}</h2></div>${badge(problems ? "failed" : inSync ? "ready" : "pending", problems ? "À vérifier" : inSync ? "Synchronisée" : "En attente")}</div>
 <div class="timeline">${[
   ["Générée", d.generated_at],
   ["Envoyée", sent.published_at],
   ["Vérifiée en ligne", checked.verified_at],
 ]
   .map(
     ([label, t], i) =>
       `<div class="${t && (!i || (i === 1 && sent.generated_at === d.generated_at) || (i === 2 && inSync)) ? "ok" : ""}">${icon("check")}<strong>${label}</strong><small>${t ? esc(date(t, true)) : "—"}</small></div>`,
   )
   .join("")}</div>
 ${d.hold?.reason ? `<p class="warning-text">${esc(d.hold.reason)} · ${d.hold.removed.length} pertes inattendues. ${d.hold.automatic && d.hold.retry_at ? "Nouvel essai " + esc(date(d.hold.retry_at, true)) : "Contrôle nécessaire."}</p>` : ""}
 ${failed && failed.status !== "succeeded" ? `<button class="text-button" data-action="job-detail" data-id="${failed.id}">${esc(d.actions[failed.action])} · ${esc(failed.message)} →</button>` : ""}
 ${waiting ? button("Vérifier Pages", "confirm-pages") : ""}
 <div class="detail-line"><span>Dernière mise à jour complète</span><span>${last ? esc(date(last.finished_at || last.started_at, true)) + " " + badge(last.status) : "Aucun cycle enregistré"}</span></div>
 ${last && last.status !== "succeeded" && d.last_success ? '<p class="muted">Dernier succès · ' + esc(date(d.last_success, true)) + "</p>" : ""}
 ${last ? button("Bilan du cycle", "job-detail", false, 'data-id="' + last.id + '"') : ""}
 ${cycle.at && cycle.at !== latest.at && cycle.issues?.length ? '<details class="delta"><summary>Dernier cycle réussi · ' + cycle.issues.length + " avertissement(s)</summary><p>" + esc(cycle.issues.join(" · ")) + "</p></details>" : ""}
 <h3>Évolution de la sélection</h3>${diff(d.changes)}
 ${latest.issues?.length ? `<details class="delta"><summary>${latest.issues.length} point(s) à vérifier au dernier passage</summary><p>${esc(latest.issues.join(" · "))}</p></details>` : ""}
 <div class="button-group"><a class="button primary" href="#playlist">Mes chaînes ${icon("arrow")}</a><button class="button" data-action="guide-gaps">${Math.max(0, d.counts.generated - (d.epg["swiss-fr-internet"]?.matched_channels || 0))} sans guide</button></div></section>`;
}
export function jobSummary(r) {
  if (!r?.at) return "";
  const bad = r.checks.filter((c) => c.status !== "playable");
  return `<section class="run-summary"><strong>${r.count} chaînes · ${r.online ? "Version en ligne confirmée" : "Fichiers locaux"}</strong>
 <p>${r.checks.length - bad.length} lectures réussies sur ${r.checks.length} flux contrôlés · ${r.issues.length} avertissement(s)</p>
 ${r.issues.map((s) => `<p class="warning-text">${esc(s)}</p>`).join("")}
 ${diff(r.changes)}
 ${r.checks.length ? `<details><summary>Résultats par flux</summary>${r.checks.map((c) => `<div class="detail-line"><span>${esc(c.name)}</span>${badge(c.status)}</div>`).join("")}</details>` : ""}</section>`;
}
export function maintenancePanel(s) {
  const m = s.maintenance,
    v = state.dashboard.upgrade;
  return `<section class="form-section"><h2>Entretien et alertes</h2>
 <label class="option-line"><input name="notifications" type="checkbox" ${s.application.notifications ? "checked" : ""}> Notifications Windows en cas d’échec planifié ou de baisse sur un favori</label>
 <label class="option-line"><input name="cleanup" type="checkbox" ${s.application.cleanup ? "checked" : ""}> Nettoyer automatiquement les preuves d’exploration non référencées</label>
 <label for="keep-days">Conservation en jours</label><input class="input" type="number" id="keep-days" name="retention_days" min="30" max="3650" required value="${s.application.retention_days}">
 <p class="help-text">${m.at ? Math.round((m.total - (m.applied ? m.reclaim : 0)) / 1048576) + " Mio au dernier inventaire" : "Taille à analyser"} · Les justificatifs des sources sont conservés.</p>
 <div class="button-group">${button("Analyser le stockage", "audit-disk")}${button("Réinstaller le planificateur", "install-scheduler")}</div>
 <h3>Restauration locale</h3>
 ${s.snapshots.length ? `<label for="restore-point">Sauvegarde du PC</label><select id="restore-point" class="input">${s.snapshots.map((n) => `<option>${esc(n)}</option>`).join("")}</select>${button("Restaurer…", "restore")}` : '<p class="help-text">Créez un point de restauration dans Données et application.</p>'}
 <h3>Version ${esc(state.dashboard.version)}</h3><p class="help-text">${v.available ? "Mise à jour disponible · " + esc(v.latest) : v.latest ? "Version du dépôt · " + esc(v.latest) : esc(v.error || "Contrôle lors de la prochaine mise à jour complète.")}</p>
 ${button("Rechercher une version", "check-version")} <a href="https://github.com/Emerzit/swiss-iptv-fr" target="_blank" rel="noopener">Dépôt officiel</a>
 </section>`;
}
