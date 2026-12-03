/* Mein Fernseher – Bedienung nur mit Pfeiltasten, OK und Zurück. */
"use strict";

// Im normalen Browser (zum Testen am PC) gibt es keine Android-Brücke: dann Ersatz.
const Geraet = window.Android || {
  ladeInfo() { fetch("standard.json").then(r => r.json()).then(empfangeInfo); },
  spieleSender(liste, i) { meldung("Würde jetzt spielen: " + JSON.parse(liste)[i].name); },
  oeffneApp(pakete, wort) { return false; },
  oeffneVideo(id) { window.open("https://www.youtube.com/watch?v=" + id); return true; },
  vorlesen(text) { if (window.speechSynthesis) { const u = new SpeechSynthesisUtterance(text); u.lang = "de-DE"; u.rate = .9; speechSynthesis.speak(u); } },
  stopVorlesen() { window.speechSynthesis && speechSynthesis.cancel(); },
  liestVor() { return !!(window.speechSynthesis && speechSynthesis.speaking); },
  kannVorlesen() { return !!window.speechSynthesis; },
};

const FOLIE_SEKUNDEN = 30;
const SYMBOLE = {
  "Nachrichten": "📰", "Polizei & Feuerwehr": "🚒", "Veranstaltungen": "🎉",
  "Verkehr": "🚗", "Vereine & Sport": "⚽", "Wetter": "⛅", "Video": "▶️",
};
const WOCHENTAGE = ["Sonntag", "Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag"];
const MONATE = ["Januar", "Februar", "März", "April", "Mai", "Juni", "Juli", "August", "September", "Oktober", "November", "Dezember"];

let daten = { sender: [], mediatheken: [], beitraege: [], ueberblick: "", ort: "" };
let ansicht = "start";
let aktuell = null;
const letzterFokus = {};
let folien = [];
let folie = 0;
let folienUhr = null;
let ohneNetz = false;
let meldungUhr = null;

const $ = s => document.querySelector(s);
const $$ = s => [...document.querySelectorAll(s)];
const esc = s => String(s ?? "").replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));

// ------------------------------------------------------------------ Zeit

function zweistellig(n) { return String(n).padStart(2, "0"); }

function uhrAktualisieren() {
  const d = new Date();
  $("#uhr").textContent = d.getHours() + ":" + zweistellig(d.getMinutes());
  $("#datum").textContent = `${WOCHENTAGE[d.getDay()]}, ${d.getDate()}. ${MONATE[d.getMonth()]}`;
  const h = d.getHours();
  $("#gruss").textContent = h < 11 ? "Guten Morgen!" : h < 18 ? "Guten Tag!" : "Guten Abend!";
}

function wann(iso) {
  if (!iso) return "";
  const d = new Date(iso), jetzt = new Date();
  const tage = Math.round((new Date(jetzt.toDateString()) - new Date(d.toDateString())) / 864e5);
  const uhr = d.getHours() + ":" + zweistellig(d.getMinutes()) + " Uhr";
  if (tage <= 0) {
    const min = Math.round((jetzt - d) / 6e4);
    if (min < 60) return "vor kurzem";
    return "heute, " + uhr;
  }
  if (tage === 1) return "gestern, " + uhr;
  if (tage < 7) return "am " + WOCHENTAGE[d.getDay()];
  return `am ${d.getDate()}. ${MONATE[d.getMonth()]}`;
}

// ------------------------------------------------------------------ Daten

function ortName() {
  const o = daten.ort || "";
  return !o || o.includes("EINTRAGEN") ? "der Gegend" : o;
}

function empfangeInfo(d) {
  daten = Object.assign({ sender: [], mediatheken: [], beitraege: [] }, d);
  ohneNetz = false;
  $("#info-kachel-name").textContent = "Neues aus " + ortName();
  $("#info-titel").textContent = "📰 Neues aus " + ortName();

  const erster = daten.beitraege[0];
  if (erster) {
    $("#neueste").innerHTML = "<b>Neu:</b> " + esc(erster.titel);
    $("#neueste").hidden = false;
  }
  senderBauen();
  mediathekenBauen();
  folienBauen();
  if (ansicht === "info") folieZeigen();
  if (ansicht === "sender" || ansicht === "mediathek") zeige(ansicht);
}

function keinNetz() {
  ohneNetz = true;
  if (ansicht === "info") standZeigen();
}

// ------------------------------------------------------------------ Aufbau

function senderBauen() {
  $("#senderliste").innerHTML = daten.sender.map((s, i) =>
    `<div class="feld fokus" data-aktion="spiele" data-index="${i}"><span class="nr">${i + 1}</span>${esc(s.name)}</div>`
  ).join("");
}

function mediathekenBauen() {
  $("#mediathekliste").innerHTML = daten.mediatheken.map((m, i) =>
    `<div class="feld fokus" data-aktion="app" data-index="${i}" style="--farbe:${esc(m.farbe || "#24486e")}">${esc(m.name)}</div>`
  ).join("");
}

function folienBauen() {
  folien = [];
  if (daten.ueberblick) folien.push({ ueberblick: true, titel: "Das Wichtigste heute", text: daten.ueberblick });
  folien.push(...daten.beitraege);
  folie = Math.min(folie, Math.max(0, folien.length - 1));
}

function standZeigen() {
  const teile = [];
  if (folien.length) teile.push(`Meldung ${folie + 1} von ${folien.length}`);
  if (ohneNetz) teile.push("kein Internet");
  const text = teile.join(" · ");
  $("#info-stand").textContent = text;
}

function folieZeigen() {
  standZeigen();
  const el = $("#folie");
  el.classList.remove("ueberblick");
  if (!folien.length) {
    el.innerHTML = `<div class="leer">Im Moment gibt es keine neuen Meldungen.<br>Schauen Sie später wieder vorbei.</div>`;
    return;
  }
  const b = folien[folie];
  let marke, herkunft;
  if (b.ueberblick) {
    el.classList.add("ueberblick");
    marke = `<span class="marke">☀️ Überblick</span>`;
    herkunft = (daten.erstellt ? "Stand: " + wann(daten.erstellt) + " · " : "") +
      "aus Zeitung, Polizei, Internet und Videos";
  } else {
    const symbol = SYMBOLE[b.kategorie] || "📰";
    marke = `<span class="marke ${b.wichtigkeit >= 3 ? "wichtig" : ""}">${symbol} ${esc(b.kategorie || "Nachrichten")}${b.ort ? " · " + esc(b.ort) : ""}</span>`;
    herkunft = [wann(b.zeit), b.quelle].filter(Boolean).map(esc).join(" · ");
  }
  const bild = b.video_id
    ? `<div class="bild" style="background-image:url('${esc(b.bild || `https://i.ytimg.com/vi/${b.video_id}/hqdefault.jpg`)}')"></div>`
    : "";
  el.innerHTML = `${bild}<div class="inhalt">${marke}<h1>${esc(b.titel)}</h1><p>${esc(b.text)}</p><div class="herkunft">${herkunft}</div></div>`;
  $("#ok-text").textContent = b.video_id ? "Video ansehen" : "vorlesen";
  textEinpassen(el);

}

/** Lange Meldungen schrittweise kleiner setzen, bis alles auf die Karte passt. */
function textEinpassen(karte) {
  const inhalt = karte.querySelector(".inhalt");
  if (!inhalt) return;
  const h1 = inhalt.querySelector("h1"), p = inhalt.querySelector("p");
  let faktor = 1;
  h1.style.fontSize = p.style.fontSize = "";
  while (inhalt.scrollHeight > inhalt.clientHeight + 2 && faktor > 0.7) {
    faktor -= 0.05;
    h1.style.fontSize = 3 * faktor + "rem";
    p.style.fontSize = 2.2 * faktor + "rem";
  }
}

function blaettern(schritt) {
  if (!folien.length) return;
  Geraet.stopVorlesen();
  folie = (folie + schritt + folien.length) % folien.length;
  folieZeigen();
  folienUhrStarten();
}

function folienUhrStarten() {
  clearInterval(folienUhr);
  let sekunden = 0;
  folienUhr = setInterval(() => {
    if (Geraet.liestVor()) { sekunden = 0; return; }   // beim Vorlesen nicht weiterblättern
    if (++sekunden >= FOLIE_SEKUNDEN) {
      sekunden = 0;
      folie = (folie + 1) % Math.max(1, folien.length);
      folieZeigen();
    }
  }, 1000);
}

// ------------------------------------------------------------------ Ansichten & Fokus

function zeige(name, fokusEl) {
  if (ansicht !== name && aktuell) letzterFokus[ansicht] = aktuell.dataset.index ?? aktuell.dataset.aktion;
  $$(".ansicht").forEach(a => (a.hidden = a.id !== name));
  ansicht = name;
  meldungWeg();

  if (name === "info") { folieZeigen(); folienUhrStarten(); }
  else { clearInterval(folienUhr); Geraet.stopVorlesen(); }

  const felder = $$(`#${name} .fokus`);
  let ziel = fokusEl;
  if (!ziel) {
    const merk = letzterFokus[name];
    ziel = felder.find(f => (f.dataset.index ?? f.dataset.aktion) === merk);
  }
  if (!ziel && name === "sender") {
    ziel = felder[Number(localStorage.getItem("letzterSender") || 0)];
  }
  setzeFokus(ziel || felder[0]);
}

function setzeFokus(el) {
  if (!el) return;
  if (aktuell) aktuell.classList.remove("aktiv");
  aktuell = el;
  el.classList.add("aktiv");
  el.scrollIntoView({ block: "nearest", inline: "nearest" });
}

/** Nächstes Feld in Pfeilrichtung, nach Lage auf dem Bildschirm. */
function bewege(richtung) {
  if (!aktuell) return;
  const a = aktuell.getBoundingClientRect();
  const ax = a.left + a.width / 2, ay = a.top + a.height / 2;
  const waagrecht = richtung === "links" || richtung === "rechts";
  let bestes = null, abstand = Infinity;
  for (const el of $$(`#${ansicht} .fokus`)) {
    if (el === aktuell) continue;
    const r = el.getBoundingClientRect();
    const dx = r.left + r.width / 2 - ax, dy = r.top + r.height / 2 - ay;
    const passt = { links: dx < -5, rechts: dx > 5, hoch: dy < -5, runter: dy > 5 }[richtung];
    if (!passt) continue;
    const d = waagrecht ? Math.abs(dx) + 3 * Math.abs(dy) : Math.abs(dy) + 3 * Math.abs(dx);
    if (d < abstand) { abstand = d; bestes = el; }
  }
  if (bestes) setzeFokus(bestes);
}

// ------------------------------------------------------------------ Aktionen

function ok() {
  if (!$("#meldung").hidden) { meldungWeg(); return; }
  if (ansicht === "info") {
    const b = folien[folie];
    if (!b) return;
    if (b.video_id) {
      if (!Geraet.oeffneVideo(b.video_id)) meldung("Videos können auf diesem Fernseher nicht abgespielt werden.");
    } else if (Geraet.liestVor()) {
      Geraet.stopVorlesen();
    } else if (Geraet.kannVorlesen()) {
      Geraet.vorlesen(b.titel + ". " + b.text);
    } else {
      meldung("Vorlesen ist auf diesem Fernseher nicht eingerichtet.");
    }
    return;
  }
  if (!aktuell) return;
  const aktion = aktuell.dataset.aktion;
  const i = Number(aktuell.dataset.index);
  if (aktion === "sender" || aktion === "mediathek" || aktion === "info") zeige(aktion);
  else if (aktion === "spiele") {
    localStorage.setItem("letzterSender", i);
    Geraet.spieleSender(JSON.stringify(daten.sender), i);
  } else if (aktion === "app") {
    const m = daten.mediatheken[i];
    const geklappt = Geraet.oeffneApp(JSON.stringify(m.pakete || []), m.suchwort || "");
    if (!geklappt) meldung(`Die App „${esc(m.name)}“ ist auf diesem Fernseher nicht installiert.<br>Bitte bei der Familie melden.`);
  }
}

/** Wird von der Zurück-Taste aufgerufen. */
function zurueck() {
  if (!$("#meldung").hidden) { meldungWeg(); return; }
  if (ansicht !== "start") zeige("start");
}

/** Rückkehr aus dem Vollbild-Fernsehen. */
function senderBeendet(index) {
  localStorage.setItem("letzterSender", index);
  zeige("sender", $$("#sender .fokus")[index]);
}

function meldung(html) {
  const m = $("#meldung");
  m.innerHTML = html;
  m.hidden = false;
  clearTimeout(meldungUhr);
  meldungUhr = setTimeout(meldungWeg, 8000);
}

function meldungWeg() {
  $("#meldung").hidden = true;
}

document.addEventListener("keydown", e => {
  const taste = {
    ArrowLeft: "links", ArrowRight: "rechts", ArrowUp: "hoch", ArrowDown: "runter",
    Enter: "ok", " ": "ok", Escape: "zurueck", Backspace: "zurueck",
  }[e.key] || (e.keyCode === 13 || e.keyCode === 23 ? "ok" : null);
  if (!taste) return;
  e.preventDefault();

  if (taste === "ok") return ok();
  if (taste === "zurueck") return zurueck();
  if (!$("#meldung").hidden) meldungWeg();
  if (ansicht === "info") {
    if (taste === "links") blaettern(-1);
    if (taste === "rechts") blaettern(+1);
    return;
  }
  bewege(taste);
});

// Maus/Touch (z. B. am Tablet) funktioniert auch
document.addEventListener("click", e => {
  const el = e.target.closest(".fokus");
  if (el && ansicht !== "info") { setzeFokus(el); ok(); }
  else if (ansicht === "info") blaettern(+1);
});

// ------------------------------------------------------------------ Start

uhrAktualisieren();
setInterval(uhrAktualisieren, 15000);
zeige("start");
Geraet.ladeInfo();
