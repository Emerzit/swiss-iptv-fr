import {
  icon,
  $,
  esc,
  api,
  link,
  badge,
  reasons,
  date,
  empty,
} from "./client.js";
import { sourceInfo } from "./views.js";
let stopping = Promise.resolve();
function releaseVideo() {
  const video = $("#preview-video");
  if (video) {
    if (video.dataset.session) {
      stopping = api("/api/preview/stop", {
        session: video.dataset.session,
      }).catch(() => {});
      delete video.dataset.session;
    }
    video.pause();
    video.removeAttribute("src");
    video.load();
  }
}
function openDialog(title, body, eyebrow = "SWISS IPTV FR") {
  const d = $("#dialog");
  releaseVideo();
  window.dispatchEvent(new Event("dialog-replaced"));
  $("#dialog-title").textContent = title;
  $("#dialog-eyebrow").textContent = eyebrow;
  $("#dialog-body").innerHTML = body;
  if (!d.open) d.showModal();
  d.scrollTop = 0;
}
async function showChannel(id) {
  const data = await api("/api/channel?id=" + encodeURIComponent(id));
  const c = data.channel;
  openDialog(
    c.name,
    `<div class="dialog-content"><div class="inline-meta"><span class="badge gray">${esc(c.country)}</span><span class="badge gray">${esc(c.languages)}</span><span class="muted small">${esc(c.category)}</span></div><p class="help-text section-gap">${c.website ? link(c.website, "Site officiel") : "Site officiel non renseigné."}</p>${
      data.sources
        .map((s) => {
          const check = s.checks[0],
            dec = check?.details.decode || {};
          return `<section class="source-card"><div class="source-card-top"><strong>${esc(s.protocol.toUpperCase())}</strong>${s.official ? '<span class="badge blue">Référencée par un lecteur officiel</span>' : ""}${badge(s.eligible ? "ready" : check?.status || "untested", s.eligible ? "Éligible à la playlist" : undefined)}</div>${sourceInfo(s)}<div class="url-block">${esc(s.url)}</div>${!s.eligible ? `<p class="help-text warning-text">${esc(reasons[s.reason] || s.reason)}</p>` : ""}<div class="detail-list"><div class="detail-line"><span>Dernière lecture</span><span>${esc(date(check?.checked_at))}</span></div><div class="detail-line"><span>Résolution et cadence</span><span>${dec.width ? esc(`${dec.width} × ${dec.height} · ${dec.fps || "?"} i/s`) : "Non mesurées"}</span></div><div class="detail-line"><span>Vidéo / audio</span><span>${esc(dec.video_codec || "—")} / ${esc(dec.audio_codec || "—")}${dec.audio_language ? " · " + esc(dec.audio_language) : ""}</span></div><div class="detail-line"><span>Revue d’accès</span><span>${s.review ? esc({ approved: "Approuvée", pending: "En attente", rejected: "Refusée" }[s.review.decision]) : "À effectuer"}</span></div></div><details><summary>Provenance et historique des essais</summary>${s.origins.map((o) => `<div class="origin">${link(o.url, o.url)}<small>Observée le ${esc(date(o.observed_at))} · SHA-256 ${esc(o.sha256.slice(0, 16))}…</small></div>`).join("")}<div class="table-wrap"><table class="data-table"><thead><tr><th>TEST</th><th>RÉSULTAT</th><th>CONTEXTE</th></tr></thead><tbody>${s.checks.map((k) => `<tr><td>${esc(date(k.checked_at, true))}</td><td>${badge(k.status)}</td><td>${esc(k.country)} · ${esc(k.network)}</td></tr>`).join("")}</tbody></table></div></details><div class="card-actions"><button class="button small" data-action="verify-source" ${s.can_test ? "" : "disabled"} data-id="${s.id}">${icon("refresh")}Vérifier ce flux</button><button class="button small" data-action="copy" data-value="${esc(s.url)}">${icon("copy")}Copier l’URL</button><button class="button small primary" data-action="preview" data-id="${s.id}" data-name="${esc(c.name)}" ${s.eligible && s.active && ["hls", "dash"].includes(s.protocol) ? "" : "disabled"}>${icon("play")}Aperçu</button></div></section>`;
        })
        .join("") ||
      empty(
        "Aucun flux dans le catalogue",
        "Le moteur peut rechercher un lecteur public sur le site du diffuseur.",
        "tv",
      )
    }</div>`,
    "DÉTAIL DE LA CHAÎNE",
  );
}
async function preview(id, name) {
  openDialog(
    name || "Aperçu de la chaîne",
    `<div class="dialog-content"><div class="video-stage"><video id="preview-video" controls autoplay muted playsinline preload="none" aria-label="Aperçu de ${esc(name || "la chaîne")}"></video></div><p class="video-status" id="video-status">Préparation du direct… Le démarrage peut prendre quelques secondes.</p><div class="notice info">${icon("tv")}<span>Aperçu local allégé, limité à 3 minutes. Activez le son dans le lecteur si souhaité. La playlist Kodi conserve la qualité originale validée.</span></div><div class="button-group"><button class="button" data-action="preview" data-id="${esc(id)}" data-name="${esc(name)}">${icon("refresh")}Relancer</button><a class="button" href="/api/download?name=chaine.m3u&id=${encodeURIComponent(id)}">${icon("download")}Télécharger pour VLC ou Kodi</a></div></div>`,
    "APERÇU EN DIRECT",
  );
  const video = $("#preview-video");
  await stopping;
  if (!video.isConnected || !$("#dialog").open) return;
  video.dataset.session = crypto.randomUUID();
  video.src =
    "/api/preview?id=" +
    encodeURIComponent(id) +
    "&session=" +
    video.dataset.session;
  video.addEventListener(
    "playing",
    () =>
      video.isConnected &&
      $("#video-status") &&
      ($("#video-status").textContent =
        "Lecture du flux en direct · Le son est coupé au démarrage."),
  );
  video.addEventListener(
    "ended",
    () =>
      video.isConnected &&
      $("#video-status") &&
      ($("#video-status").textContent =
        "L’aperçu de 3 minutes est terminé. Vous pouvez le relancer."),
  );
  video.addEventListener(
    "error",
    () =>
      video.isConnected &&
      $("#video-status") &&
      ($("#video-status").textContent =
        "Le lecteur n’a pas pu démarrer. Fermez les autres aperçus, relancez une vérification ou utilisez VLC."),
  );
  video.play().catch(() => {});
}

export { openDialog, showChannel, preview, releaseVideo };
