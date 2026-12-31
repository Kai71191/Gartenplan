/* Karte und Seitenleiste: fällige Aufgaben, Monat für Monat und alle Pflanzen. */
(async () => {
  const DOMAIN = "gartenplan";
  const CARD = "gartenplan-card";
  const PANEL = "gartenplan-panel";
  /* Home Assistant tauscht beim Start die Verwaltung eigener Elemente aus. Wer
     sich vorher anmeldet, geht verloren und erscheint als Konfigurationsfehler. */
  await Promise.race([
    customElements.whenDefined("home-assistant"),
    new Promise((resolve) => setTimeout(resolve, 10000)),
  ]);
  if (customElements.get(CARD)) return;

  const MONATE = ["Januar", "Februar", "März", "April", "Mai", "Juni", "Juli", "August", "September", "Oktober", "November", "Dezember"];
  const TAGE = ["So", "Mo", "Di", "Mi", "Do", "Fr", "Sa"];
  const FARBEN = { topf: "#e0468c", beeren: "#5b7cf0", obst: "#f08a24", wein: "#9b5de0", rosen: "#e5392f", stauden: "#14a892", gehoelz: "#6aa61f", technik: "#8a9490" };
  const TABS = [["faellig", "Fällig", "mdi:sprout"], ["monat", "Monat", "mdi:calendar-month"], ["pflanzen", "Pflanzen", "mdi:flower"]];
  const ORTE = [["draussen", "Draußen"], ["quartier", "Quartier"], ["haus", "Haus"]];
  const AUSLOESER = {
    nacht_unter: "Nachts kälter als",
    naechte_ueber: "7 Nächte wärmer als",
    tag_ueber: "Tagsüber wärmer als",
    quartier_ueber: "Winterquartier wärmer als",
    quartier_unter: "Winterquartier zu kalt",
  };

  const esc = (wert) =>
    String(wert ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
  const farbe = (gruppe) => FARBEN[gruppe] || FARBEN.technik;
  const grad = (wert) => `${String(Math.round(wert * 10) / 10).replace(".", ",").replace("-", "−")} °C`;
  const alsTag = (iso) => { const [j, m, t] = iso.split("-").map(Number); return new Date(j, m - 1, t); };
  const alsIso = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
  const plus = (iso, tage) => { const d = alsTag(iso); d.setDate(d.getDate() + tage); return alsIso(d); };
  const kurz = (iso) => { const d = alsTag(iso); return `${TAGE[d.getDay()]} ${d.getDate()}.${d.getMonth() + 1}.`; };
  const mmtt = (wert) => { const [m, t] = wert.split("-").map(Number); return `${t}. ${MONATE[m - 1]}`; };
  const nachName = (a, b) => a[1].name.localeCompare(b[1].name, "de");

  const STYLE = `
    :host { display:block; --blue:var(--primary-color,#03a9f4); --muted:var(--secondary-text-color,#727272); --text:var(--primary-text-color,#212121);
      --line:var(--divider-color,#e0e0e0); --soft:var(--secondary-background-color,#f0f0f0); --bad:var(--error-color,#db4437); --good:var(--success-color,#43a047); color:var(--text); }
    * { box-sizing:border-box; min-width:0; } [hidden] { display:none !important; }
    ha-card { overflow:hidden; }
    .content { padding:8px 16px 16px; container-type:inline-size; line-height:1.45; }
    .title { margin:4px 0 8px; font-size:var(--ha-card-header-font-size,24px); font-weight:400; }
    button { font:inherit; color:inherit; background:none; border:0; padding:0; cursor:pointer; text-align:left; -webkit-tap-highlight-color:transparent; }
    :focus-visible { outline:2px solid var(--blue); outline-offset:2px; }
    h3 { margin:22px 0 4px; font-size:1.05em; font-weight:600; } p { margin:0; }
    .tabs { display:flex; gap:4px; margin-bottom:12px; border-bottom:1px solid var(--line); }
    .tab { flex:1 1 auto; min-height:44px; display:flex; align-items:center; justify-content:center; gap:6px; border-bottom:2px solid transparent; color:var(--muted); }
    .tab ha-icon { --mdc-icon-size:20px; } .tab.on { color:var(--blue); border-color:var(--blue); font-weight:600; }
    .tab em { font-style:normal; font-size:.8em; font-weight:600; min-width:18px; padding:0 5px; border-radius:9px; text-align:center; background:var(--bad); color:#fff; }
    .werte { display:flex; flex-wrap:wrap; gap:6px 18px; padding-bottom:10px; color:var(--muted); font-size:.92em; } .werte b { color:var(--text); font-variant-numeric:tabular-nums; } .werte .bad b { color:var(--bad); }
    .sq { display:inline-block; width:12px; height:12px; border-radius:3px; flex:none; background:var(--c); }
    .karte { border:1px solid var(--line); border-radius:12px; padding:12px 14px; margin-bottom:10px; }
    .karte.eilig { border-color:var(--bad); }
    .kopf { display:flex; gap:9px; align-items:baseline; font-weight:600; font-size:1.08em; } .kopf .sq { translate:0 1px; }
    .meta { color:var(--muted); font-size:.88em; } .grund { font-weight:600; margin-top:4px; } .eilig .grund { color:var(--bad); }
    .wie { margin-top:6px; } .pfl { margin-top:6px; color:var(--muted); font-size:.92em; }
    .knoepfe { display:flex; flex-wrap:wrap; gap:8px; margin-top:12px; align-items:center; }
    .k { min-height:40px; padding:0 14px; border:1px solid var(--line); border-radius:20px; font-weight:500; display:inline-flex; align-items:center; gap:6px; }
    .k.voll { background:var(--blue); border-color:var(--blue); color:var(--text-primary-color,#fff); } .k.rot { color:var(--bad); }
    .reihe { display:flex; align-items:center; border-top:1px solid var(--line); }
    .haken-knopf { width:40px; height:44px; margin-left:-8px; flex:none; display:inline-flex; align-items:center; justify-content:center; color:var(--muted); } .haken-knopf.ja { color:var(--good); }
    .zeile { flex:1; display:grid; grid-template-columns:66px 1fr auto; gap:2px 10px; padding:10px 0; align-items:baseline; }
    .zeile .wann { font-variant-numeric:tabular-nums; color:var(--muted); } .zeile .sq { align-self:center; } .zeile.zu { color:var(--muted); text-decoration:line-through; }
    .mehr { padding:0 0 14px; } .leer { padding:14px 0; color:var(--muted); }
    .neu { display:flex; flex-wrap:wrap; gap:8px; margin-top:8px; } .neu input[type=text] { flex:1 1 180px; }
    input,select,textarea { font:inherit; font-size:16px; color:var(--text); background:var(--card-background-color,#fff); border:1px solid var(--line); border-radius:8px; min-height:42px; padding:8px 10px; max-width:100%; }
    input[type=checkbox] { min-height:0; width:20px; height:20px; accent-color:var(--blue); flex:none; }
    .monat { display:flex; align-items:center; gap:8px; } .monat h2 { flex:1; margin:0; text-align:center; font-size:1.3em; font-weight:600; }
    .rund { width:44px; height:44px; flex:none; display:inline-flex; align-items:center; justify-content:center; border:1px solid var(--line); border-radius:50%; } .rund:disabled { opacity:.3; cursor:default; }
    .werkzeug { display:inline-flex; gap:8px; flex:none; }
    .wahlzeile { display:flex; gap:8px; margin:10px 0 14px; } .wahlzeile select { flex:1; }
    .frage { margin-top:12px; padding:12px 14px; border-radius:10px; background:var(--soft); } .frage p { font-weight:600; }
    .topf { display:flex; flex-wrap:wrap; align-items:center; gap:4px 12px; padding:8px 0; border-top:1px solid var(--line); } .topf > div:first-child { flex:1 1 120px; }
    .wo { display:flex; border:1px solid var(--line); border-radius:18px; overflow:hidden; flex:none; } .wo button { min-height:38px; padding:0 11px; font-size:.92em; } .wo button.on { background:var(--blue); color:var(--text-primary-color,#fff); }
    .wo button.kalt { background:var(--bad); }
    .pflanze { width:100%; padding:10px 0; border-top:1px solid var(--line); display:block; } .pflanze b { font-weight:600; }
    form { display:grid; gap:14px; } label.feld,.feld { display:grid; gap:4px; font-size:.92em; color:var(--muted); } .paar { display:flex; flex-wrap:wrap; gap:8px; align-items:center; } .haken { display:flex; gap:10px; align-items:center; min-height:32px; }
    textarea { min-height:110px; resize:vertical; } details summary { cursor:pointer; min-height:36px; display:flex; align-items:center; } .wahl { columns:220px; } .wahl label { display:flex; gap:10px; align-items:center; padding:6px 0; break-inside:avoid; }
    .fehler { color:var(--bad); font-weight:500; padding:8px 0; }
    @media (prefers-reduced-motion:no-preference) { .k,.wo button { transition:background .15s; } }
  `;

  class GartenplanCard extends HTMLElement {
    constructor() {
      super();
      this.attachShadow({ mode: "open" });
      this._ui = { tab: "faellig", monat: null, gruppe: "", pflanze: "", offen: "", frage: "", form: null };
      this.shadowRoot.addEventListener("click", (e) => this._klick(e));
      this.shadowRoot.addEventListener("submit", (e) => { e.preventDefault(); this._sende(e.target); });
      this.shadowRoot.addEventListener("change", (e) => {
        if (e.target.name === "gruppenwahl") { this._ui.gruppe = e.target.value; this._zeichne(); }
        if (e.target.name === "art_ausloeser" || e.target.name === "umzug") this._formSichtbar();
        if (e.target.dataset.verschieben && e.target.value) this._termin(e.target.dataset.verschieben, "verschieben", e.target.value);
      });
    }
    static getStubConfig() { return { ansicht: "faellig" }; }
    getCardSize() { return 5; }
    getGridOptions() { return { columns: 12, min_columns: 6 }; }
    setConfig(config) {
      if (config.ansicht && !["faellig", "alles"].includes(config.ansicht)) throw new Error("ansicht muss „faellig“ oder „alles“ sein");
      this._config = config;
      this._zeichne();
    }
    set hass(hass) {
      const alt = this._hass;
      this._hass = hass;
      if (alt?.connection !== hass.connection) this._verbinde();
    }
    connectedCallback() { this._verbinde(); }
    disconnectedCallback() { this._trenne(); }
    _trenne() {
      clearTimeout(this._neuer);
      this._marke = null;
      this._ab?.();
      this._ab = null;
    }
    async _verbinde() {
      if (!this._hass || !this.isConnected) return;
      this._trenne();
      const marke = (this._marke = {});
      try {
        const ab = await this._hass.connection.subscribeMessage((daten) => {
          if (marke !== this._marke) return;
          this._d = daten;
          this._fehler = null;
          // Ein offenes Formular nicht unter den Fingern austauschen
          if (!this._ui.form) this._zeichne();
        }, { type: `${DOMAIN}/subscribe` });
        if (marke === this._marke) this._ab = ab; else ab();
      } catch {
        if (marke !== this._marke) return;
        this._fehler = "Die Integration „Gartenplan“ antwortet nicht.";
        this._zeichne();
        this._neuer = setTimeout(() => this._verbinde(), 5000);
      }
    }
    async _ruf(type, daten) {
      try {
        this._fehler = null;
        return (await this._hass.connection.sendMessagePromise({ type: `${DOMAIN}/${type}`, ...daten })) ?? true;
      } catch (err) {
        this._fehler = err?.message || "Das hat nicht geklappt.";
        const box = this.shadowRoot.querySelector("form .fehler");
        if (box) box.textContent = this._fehler; else this._zeichne();
        return false;
      }
    }
    _termin(key, aktion, datum) { return this._ruf("termin", { key, aktion, ...(datum && { datum }) }); }
    get _admin() { return this._hass?.user?.is_admin; }

    /* ------------------------------------------------------------ Bedienung */
    _klick(e) {
      const ziel = e.target.closest("[data-do]");
      if (!ziel) return;
      const { do: was, id } = ziel.dataset;
      const ui = this._ui;
      const setze = (neu) => {
        Object.assign(ui, { frage: "" }, neu);
        this._zeichne();
        // Nach dem Neuzeichnen auf demselben Knopf bleiben
        [...this.shadowRoot.querySelectorAll(`[data-do="${was}"]`)].find((el) => el.dataset.id === id)?.focus({ preventScroll: true });
      };
      const wege = {
        tab: () => setze({ tab: id, offen: "", pflanze: "" }),
        monat: () => setze({ monat: id, offen: "" }),
        offen: () => setze({ offen: ui.offen === id ? "" : id }),
        pflanze: () => setze({ pflanze: ui.pflanze === id ? "" : id }),
        erledigt: () => this._termin(id, "erledigt"),
        zurueck: () => this._termin(id, "zurueck"),
        auslassen: () => { ui.frage = ""; this._termin(id, "auslassen"); },
        frage: () => setze({ frage: id }),
        keinefrage: () => setze({ frage: "" }),
        spaeter: () => this._termin(id, "verschieben", plus(this._d.heute, Number(ziel.dataset.tage))),
        ort: () => this._ruf("umstellen", { pflanze: id, ort: ziel.dataset.ort }),
        aufgabe: () => this._oeffne({ art: "aufgabe", id }),
        pflanzeform: () => this._oeffne({ art: "pflanze", id }),
        zu: () => this._schliesse(),
        notiz: () => this._oeffne({ art: "notiz", id }),
        aufgabeweg: async () => {
          const { art = "loeschen" } = ziel.dataset;
          // Im Formular erst beim zweiten Tippen löschen
          if (ziel.dataset.sicher === "nein") { ziel.dataset.sicher = "ja"; ziel.textContent = "Wirklich löschen?"; return; }
          ui.frage = "";
          if (await this._ruf("aufgabe_weg", { aufgabe: id, art })) this._schliesse();
        },
        pflanzeweg: async () => { if (await this._ruf("pflanze_weg", { pflanze: id })) this._schliesse(); },
        pflanzeher: () => this._ruf("pflanze_weg", { pflanze: id, zurueck: true }),
      };
      wege[was]?.();
    }
    _oeffne(form) { this._ui.form = form; this._zeichne(); this._formSichtbar(); this.scrollIntoView?.({ block: "start" }); }
    _schliesse() { this._ui.form = null; this._zeichne(); }
    _formSichtbar() {
      const form = this.shadowRoot.querySelector("form.gross");
      if (!form) return;
      const an = (name, sichtbar) => { const el = form.querySelector(`[data-nur="${name}"]`); if (el) el.hidden = !sichtbar; };
      an("ausloeser", form.art_ausloeser?.value && form.art_ausloeser.value !== "quartier_unter");
      an("nur", form.art_ausloeser?.value);
      an("umzug", form.umzug?.checked);
    }
    async _sende(form) {
      const f = form.elements;
      const zahl = (el) => (el.value === "" ? null : Number(el.value));
      if (form.dataset.art === "notiz") {
        const titel = f.titel.value.trim();
        const key = form.dataset.id;
        const daten = { ...(key && { key }), titel, datum: f.datum.value || this._d.heute, wie: f.wie?.value || "" };
        if (titel && (await this._ruf("notiz", daten))) { if (key) this._schliesse(); else form.reset(); }
        return;
      }
      const id = form.dataset.id || undefined;
      if (form.dataset.art === "pflanze") {
        const zieht = f.umzug.checked;
        const felder = { name: f.name.value, info: f.info.value, gruppe: f.gruppe.value, topf: f.topf.checked || zieht, rein: zieht ? zahl(f.rein) : null, raus: zieht ? zahl(f.raus) : null };
        if (await this._ruf("pflanze", { ...(id && { pflanze: id }), felder })) this._schliesse();
        return;
      }
      const tag = (name) => `${f[`${name}_m`].value}-${f[`${name}_t`].value.padStart(2, "0")}`;
      const art = f.art_ausloeser.value;
      const felder = {
        titel: f.titel.value, gruppe: f.gruppe.value, art: f.art.value, von: tag("von"), bis: tag("bis"), dauer: zahl(f.dauer) || 20,
        alle_tage: zahl(f.alle_tage) || 0, wie: f.wie.value, frostfrei: f.frostfrei.checked, nur_ausloeser: Boolean(art) && f.nur_ausloeser.checked,
        ausloeser: art ? { [art]: zahl(f.grenze) ?? 0 } : null, pflanzen: [...form.querySelectorAll("[name=pflanze]:checked")].map((el) => el.value),
      };
      if (await this._ruf("aufgabe", { ...(id && { aufgabe: id }), felder })) this._schliesse();
    }

    /* ------------------------------------------------------------ Darstellung */
    _zeichne() {
      if (!this._config) return;
      const alles = this._config.ansicht === "alles";
      const d = this._d;
      const ui = this._ui;
      const offen = [...this.shadowRoot.querySelectorAll("details[open]")].map((el) => el.dataset.name);
      let html = "";
      if (!d) html = `<p class="leer">${esc(this._fehler || "Gartenplan wird geladen.")}</p>`;
      else if (ui.form) html = { pflanze: () => this._formPflanze(ui.form.id), notiz: () => this._formNotiz(ui.form.id), aufgabe: () => this._formAufgabe(ui.form.id) }[ui.form.art]();
      else {
        const anzahl = d.termine.filter((t) => t.faellig).length;
        if (alles) html += `<div class="tabs">${TABS.map(([id, name, icon]) => `<button class="tab ${ui.tab === id ? "on" : ""}" data-do="tab" data-id="${id}"><ha-icon icon="${icon}"></ha-icon>${name}${id === "faellig" && anzahl ? `<em>${anzahl}</em>` : ""}</button>`).join("")}</div>`;
        if (this._fehler) html += `<p class="fehler">${esc(this._fehler)}</p>`;
        html += !alles || ui.tab === "faellig" ? this._faellig(alles) : ui.tab === "monat" ? this._monat() : this._pflanzen();
      }
      const titel = this._config.title ?? (alles ? "" : "Garten");
      this.shadowRoot.innerHTML = `<style>${STYLE}</style><ha-card><div class="content">${titel ? `<div class="title">${esc(titel)}</div>` : ""}${html}</div></ha-card>`;
      for (const name of offen) this.shadowRoot.querySelector(`details[data-name="${name}"]`)?.setAttribute("open", "");
    }
    _aufgabe(t) { return this._d.aufgaben[t.aufgabe]; }
    _gruppe(t) { return this._aufgabe(t)?.gruppe || "technik"; }
    _namen(ids) { return ids.map((id) => this._d.pflanzen[id]?.name).filter(Boolean).join(", "); }
    _meta(a) { return a ? `<p class="meta">${esc(this._d.gruppen[a.gruppe])}, ${esc(a.art)}, etwa ${a.dauer} Min.${a.frostfrei ? ", nur bei frostfreiem Wetter" : ""}</p>` : ""; }
    _fenster(a) {
      const [art, wert] = Object.entries(a.ausloeser || {})[0] || [];
      const zeit = `${mmtt(a.von)} bis ${mmtt(a.bis)}`;
      const wdh = a.alle_tage ? `, alle ${a.alle_tage} Tage` : "";
      const temp = art ? `. ${AUSLOESER[art]}${art === "quartier_unter" ? "" : ` ${grad(wert)}`}${a.nur_ausloeser ? "" : `, spätestens am ${mmtt(a.bis)}`}` : "";
      return `${zeit}${wdh}${temp}`;
    }
    _werte() {
      const t = this._d.temperatur;
      const kalt = Object.values(this._d.pflanzen).some((p) => p.gefahr);
      return `<div class="werte">${t.aussen === null ? "" : `<span>Draußen <b>${grad(t.aussen)}</b></span>`}${t.tief === null ? "" : `<span>Nächste zwei Nächte bis <b>${grad(t.tief)}</b></span>`}${t.quartier === null ? "" : `<span class="${kalt ? "bad" : ""}">Winterquartier <b>${grad(t.quartier)}</b></span>`}</div>`;
    }
    _karte(t) {
      const a = this._aufgabe(t);
      return `<div class="karte ${t.eilig ? "eilig" : ""}" style="--c:${farbe(this._gruppe(t))}"><div class="kopf"><i class="sq"></i><span>${esc(t.titel)}</span></div>${this._meta(a)}
        ${t.grund ? `<p class="grund">${esc(t.grund)}</p>` : ""}${t.wie ? `<p class="wie">${esc(t.wie)}</p>` : ""}${t.pflanzen.length ? `<p class="pfl">${esc(this._namen(t.pflanzen))}</p>` : ""}
        <div class="knoepfe"><button class="k voll" data-do="erledigt" data-id="${esc(t.key)}"><ha-icon icon="mdi:check"></ha-icon>Erledigt</button>
        <button class="k" data-do="spaeter" data-tage="1" data-id="${esc(t.key)}">Morgen</button><button class="k" data-do="spaeter" data-tage="3" data-id="${esc(t.key)}">In 3 Tagen</button>
        ${this._werkzeug(t)}</div>${this._frage(t.key, t.aufgabe)}</div>`;
    }
    _zeile(t) {
      const a = this._aufgabe(t);
      const auf = this._ui.offen === t.key;
      const temp = a?.ausloeser && !t.ausgeloest && t.status === "offen";
      const zu = t.status !== "offen";
      const wann = zu && t.am ? kurz(t.am) : temp ? `bis ${kurz(t.datum).slice(3)}` : kurz(t.datum);
      return `<div class="reihe">${this._hakenKnopf(t)}<button class="zeile ${zu ? "zu" : ""}" data-do="offen" data-id="${esc(t.key)}" aria-expanded="${auf}" style="--c:${farbe(this._gruppe(t))}"><span class="wann">${wann}</span><span>${esc(t.titel)}</span><i class="sq"></i></button></div>
        ${auf ? `<div class="mehr">${this._meta(a)}${temp ? `<p class="grund">${esc(this._fenster(a))}</p>` : ""}${t.wie ? `<p class="wie">${esc(t.wie)}</p>` : ""}${t.pflanzen.length ? `<p class="pfl">${esc(this._namen(t.pflanzen))}</p>` : ""}
        <div class="knoepfe">${zu ? `<button class="k" data-do="zurueck" data-id="${esc(t.key)}">Wieder öffnen</button>` : `<button class="k voll" data-do="erledigt" data-id="${esc(t.key)}">Erledigt</button><label class="meta">Verschieben auf <input type="date" min="${this._d.heute}" value="${t.datum}" data-verschieben="${esc(t.key)}"></label>`}
        ${zu ? "" : this._werkzeug(t)}</div>${this._frage(t.key, t.aufgabe)}</div>` : ""}`;
    }
    /* Runder Haken vor der Zeile, erledigte lassen sich damit zurücknehmen */
    _hakenKnopf(t) {
      const zu = t.status !== "offen";
      const text = `${zu ? "Wieder öffnen" : "Erledigt"}: ${t.titel}`;
      return `<button class="haken-knopf ${zu ? "ja" : ""}" data-do="${zu ? "zurueck" : "erledigt"}" data-id="${esc(t.key)}" aria-label="${esc(text)}" title="${zu ? "Wieder öffnen" : "Abhaken"}"><ha-icon icon="${zu ? "mdi:check-circle" : "mdi:checkbox-blank-circle-outline"}"></ha-icon></button>`;
    }
    /* Bearbeiten und Löschen für einen Termin */
    _werkzeug(t) {
      const stift = t.aufgabe ? this._admin && `data-do="aufgabe" data-id="${esc(t.aufgabe)}"` : `data-do="notiz" data-id="${esc(t.key)}"`;
      return `<span class="werkzeug">${stift ? `<button class="rund" ${stift} aria-label="Bearbeiten" title="Bearbeiten"><ha-icon icon="mdi:pencil-outline"></ha-icon></button>` : ""}<button class="rund" data-do="frage" data-id="${esc(t.key)}" aria-label="Löschen" title="Löschen"><ha-icon icon="mdi:trash-can-outline"></ha-icon></button></span>`;
    }
    _frage(key, aufgabe, termin = true) {
      if (this._ui.frage !== key) return "";
      const ganz = aufgabe && this._admin ? `<button class="k rot" data-do="aufgabeweg" data-id="${esc(aufgabe)}">${termin ? "Ganze Aufgabe" : "Löschen"}</button>` : "";
      return `<div class="frage"><p>${termin && ganz ? "Was soll gelöscht werden?" : "Wirklich löschen?"}</p><div class="knoepfe">${termin ? `<button class="k rot" data-do="auslassen" data-id="${esc(key)}">${ganz ? "Nur dieser Termin" : "Löschen"}</button>` : ""}${ganz}<button class="k" data-do="keinefrage" data-id="${esc(key)}">Abbrechen</button></div></div>`;
    }
    _faellig(alles) {
      const d = this._d;
      const dran = d.termine.filter((t) => t.faellig);
      const wartet = d.termine.filter((t) => t.wartet);
      const naechste = d.termine.filter((t) => t.status === "offen" && t.datum > d.heute && (!this._aufgabe(t)?.ausloeser || t.ausgeloest)).sort((a, b) => (a.datum < b.datum ? -1 : 1)).slice(0, alles ? 6 : 3);
      const fertig = d.termine.filter((t) => t.status === "erledigt" && t.am >= plus(d.heute, -7)).sort((a, b) => (a.am < b.am ? 1 : -1));
      return `${this._werte()}${dran.map((t) => this._karte(t)).join("") || `<p class="leer">Heute ist im Garten nichts zu tun.</p>`}
        ${wartet.length ? `<h3>Wartet auf mildes Wetter</h3>${wartet.map((t) => this._zeile(t)).join("")}` : ""}
        ${naechste.length ? `<h3>Als Nächstes</h3>${naechste.map((t) => this._zeile(t)).join("")}` : ""}
        ${alles && fertig.length ? `<h3>Zuletzt erledigt</h3>${fertig.map((t) => this._zeile(t)).join("")}` : ""}
        ${alles ? `<h3>Einmalige Aufgabe eintragen</h3><form class="neu" data-art="notiz"><input type="text" name="titel" aria-label="Was ist zu tun?" placeholder="Was ist zu tun?" maxlength="120" required><input type="date" name="datum" aria-label="Datum" min="${d.heute}" value="${d.heute}"><button class="k voll">Eintragen</button></form>` : ""}`;
    }
    _passt(t) { return !this._ui.gruppe || this._gruppe(t) === this._ui.gruppe; }
    _monat() {
      const d = this._d;
      const ui = this._ui;
      const jetzt = d.heute.slice(0, 7);
      const wahl = ui.monat || jetzt;
      const versetzt = (n) => { const m = alsTag(`${wahl}-01`); return alsIso(new Date(m.getFullYear(), m.getMonth() + n, 1)).slice(0, 7); };
      const abstand = (Number(wahl.slice(0, 4)) - Number(jetzt.slice(0, 4))) * 12 + Number(wahl.slice(5)) - Number(jetzt.slice(5));
      const monat = Number(wahl.slice(5));
      const wann = (t) => (t.status === "erledigt" ? t.am : t.datum);
      const spaetestens = (t) => t.status === "offen" && this._aufgabe(t)?.ausloeser && !t.ausgeloest;
      const fest = d.termine.filter((t) => ["offen", "erledigt"].includes(t.status) && this._passt(t) && !spaetestens(t) && wann(t).startsWith(wahl)).sort((a, b) => (wann(a) < wann(b) ? -1 : 1));
      const inMonat = (a) => { const v = Number(a.von.slice(0, 2)), b = Number(a.bis.slice(0, 2)); return v <= b ? monat >= v && monat <= b : monat >= v || monat <= b; };
      // Schon Erledigtes dieser Saison nicht noch einmal ankündigen
      const steht = (id) => d.termine.find((t) => t.aufgabe === id && spaetestens(t) && t.datum >= `${wahl}-01` && t.datum <= plus(`${wahl}-01`, 150));
      const nachTemp = Object.entries(d.aufgaben).filter(([id, a]) => a.ausloeser && a.aktiv && inMonat(a) && (!ui.gruppe || a.gruppe === ui.gruppe) && (a.nur_ausloeser || steht(id)));
      const offen = fest.filter((t) => t.status === "offen");
      const fertig = fest.filter((t) => t.status === "erledigt");
      const weg = Object.entries(d.aufgaben).filter(([, a]) => a.geloescht).sort((a, b) => a[1].titel.localeCompare(b[1].titel, "de"));
      return `<div class="monat"><button class="rund" data-do="monat" data-id="${versetzt(-1)}" aria-label="Voriger Monat" ${abstand <= -12 ? "disabled" : ""}><ha-icon icon="mdi:chevron-left"></ha-icon></button><h2>${MONATE[monat - 1]} ${wahl.slice(0, 4)}</h2><button class="rund" data-do="monat" data-id="${versetzt(1)}" aria-label="Nächster Monat" ${abstand >= 11 ? "disabled" : ""}><ha-icon icon="mdi:chevron-right"></ha-icon></button></div>
        <div class="wahlzeile"><select name="gruppenwahl" aria-label="Gruppe"><option value="">Alle Gruppen</option>${this._optionen(Object.entries(d.gruppen), ui.gruppe)}</select>${abstand ? `<button class="k" data-do="monat" data-id="${jetzt}">Heute</button>` : ""}</div>
        ${offen.map((t) => this._zeile(t)).join("") || `<p class="leer">${fertig.length ? "Alles erledigt." : "Keine festen Termine."}</p>`}
        ${nachTemp.length ? `<h3>Je nach Temperatur</h3>${nachTemp.map(([id, a]) => this._definition(id, a, steht(id))).join("")}` : ""}
        ${this._admin ? `<div class="knoepfe"><button class="k voll" data-do="aufgabe" data-id=""><ha-icon icon="mdi:plus"></ha-icon>Neue Aufgabe</button></div>` : ""}
        ${fertig.length ? `<details data-name="fertig"><summary>Erledigt (${fertig.length})</summary>${fertig.map((t) => this._zeile(t)).join("")}</details>` : ""}
        ${this._admin && weg.length ? `<details data-name="weg"><summary>Gelöschte Aufgaben (${weg.length})</summary>${weg.map(([id, a]) => `<div class="topf"><div>${esc(a.titel)}</div><button class="k" data-do="aufgabeweg" data-art="zurueckholen" data-id="${esc(id)}">Zurückholen</button></div>`).join("")}</details>` : ""}`;
    }
    _definition(id, a, termin) {
      const auf = this._ui.offen === `def:${id}`;
      return `<div class="reihe">${termin ? this._hakenKnopf(termin) : ""}<button class="zeile" style="--c:${farbe(a.gruppe)};grid-template-columns:1fr auto" data-do="offen" data-id="def:${esc(id)}" aria-expanded="${auf}"><span>${esc(a.titel)}<br><span class="meta">${esc(this._fenster(a))}</span></span><i class="sq"></i></button></div>
        ${auf ? `<div class="mehr"><p>${esc(a.wie)}</p>${a.pflanzen.length ? `<p class="pfl">${esc(this._namen(a.pflanzen))}</p>` : ""}${this._admin ? `<div class="knoepfe"><button class="k" data-do="aufgabe" data-id="${esc(id)}"><ha-icon icon="mdi:pencil-outline"></ha-icon>Bearbeiten</button><button class="k rot" data-do="frage" data-id="def:${esc(id)}"><ha-icon icon="mdi:trash-can-outline"></ha-icon>Löschen</button></div>${this._frage(`def:${id}`, id, false)}` : ""}</div>` : ""}`;
    }
    _pflanzen() {
      const d = this._d;
      const alle = Object.entries(d.pflanzen);
      const umzug = alle.filter(([, p]) => p.umzug).sort(nachName);
      const gruppen = Object.entries(d.gruppen).map(([g, name]) => [g, name, alle.filter(([, p]) => p.gruppe === g).sort(nachName)]).filter(([, , liste]) => liste.length);
      return `<h3>Wo stehen die Töpfe?</h3><p class="meta">Quartier ist die unbeheizte Garage. Töpfe im Haus lösen dort keine Kältewarnung aus.</p>${this._werte()}${umzug.map(([id, p]) => `<div class="topf"><div>${esc(p.name)}${p.gefahr ? `<br><span class="fehler">Hier ist es zu kalt</span>` : ""}</div><div class="wo" role="group" aria-label="${esc(p.name)}">${ORTE.map(([ort, name]) => `<button class="${p.ort === ort ? "on" : ""} ${p.gefahr && ort === "quartier" ? "kalt" : ""}" aria-pressed="${p.ort === ort}" data-do="ort" data-ort="${ort}" data-id="${esc(id)}">${name}</button>`).join("")}</div></div>`).join("")}
        ${gruppen.map(([g, name, liste]) => `<h3><i class="sq" style="--c:${farbe(g)}"></i> ${esc(name)}</h3>${liste.map(([id, p]) => this._pflanze(id, p)).join("")}`).join("")}
        ${this._admin ? `<div class="knoepfe"><button class="k voll" data-do="pflanzeform" data-id=""><ha-icon icon="mdi:plus"></ha-icon>Neue Pflanze</button></div>` : ""}
        ${this._admin && Object.keys(d.abgewaehlt).length ? `<h3>Aus dem Plan genommen</h3>${Object.entries(d.abgewaehlt).map(([id, name]) => `<div class="topf"><div>${esc(name)}</div><button class="k" data-do="pflanzeher" data-id="${esc(id)}">Zurückholen</button></div>`).join("")}` : ""}`;
    }
    _pflanze(id, p) {
      const auf = this._ui.pflanze === id;
      const aufgaben = auf ? Object.entries(this._d.aufgaben).filter(([, a]) => a.aktiv && a.pflanzen.includes(id)).sort((a, b) => (a[1].von < b[1].von ? -1 : 1)) : [];
      return `<button class="pflanze" data-do="pflanze" data-id="${esc(id)}" aria-expanded="${auf}"><b>${esc(p.name)}</b>${p.topf ? ` <span class="meta">im Topf</span>` : ""}<br><span class="meta">${esc(p.info)}</span></button>
        ${auf ? `<div class="mehr">${aufgaben.map(([aid, a]) => this._definition(aid, a)).join("")}${this._admin ? `<div class="knoepfe">${p.eigen ? `<button class="k" data-do="pflanzeform" data-id="${esc(id)}">Pflanze bearbeiten</button>` : ""}<button class="k rot" data-do="pflanzeweg" data-id="${esc(id)}">${p.eigen ? "Pflanze löschen" : "Aus dem Plan nehmen"}</button></div>` : ""}</div>` : ""}`;
    }

    /* ------------------------------------------------------------ Formulare */
    _optionen(werte, aktuell) { return werte.map(([wert, name]) => `<option value="${esc(wert)}" ${String(wert) === String(aktuell) ? "selected" : ""}>${esc(name)}</option>`).join(""); }
    _tagwahl(name, wert, text) {
      const [m, t] = wert.split("-");
      return `<div class="feld">${text}<div class="paar"><select name="${name}_t" aria-label="${text}, Tag">${this._optionen(Array.from({ length: 31 }, (_, i) => [String(i + 1).padStart(2, "0"), i + 1]), t)}</select><select name="${name}_m" aria-label="${text}, Monat">${this._optionen(MONATE.map((n, i) => [String(i + 1).padStart(2, "0"), n]), m)}</select></div></div>`;
    }
    _formAufgabe(id) {
      const d = this._d;
      const a = d.aufgaben[id] || { titel: "", gruppe: this._ui.gruppe || "technik", art: "Pflege", von: d.heute.slice(5), bis: d.heute.slice(5), dauer: 20, alle_tage: 0, wie: "", frostfrei: false, ausloeser: null, nur_ausloeser: false, aktiv: true, pflanzen: [] };
      const [art = "", grenze = 0] = Object.entries(a.ausloeser || {})[0] || [];
      const arten = Object.entries(AUSLOESER).filter(([k]) => !k.startsWith("quartier") || k === art);
      return `<form class="gross" data-art="aufgabe" data-id="${esc(id)}"><h3>${id ? "Aufgabe bearbeiten" : "Neue Aufgabe"}</h3>
        <label class="feld">Was ist zu tun?<input type="text" name="titel" maxlength="120" required value="${esc(a.titel)}"></label>
        <div class="paar"><label class="feld">Gruppe<select name="gruppe">${this._optionen(Object.entries(d.gruppen), a.gruppe)}</select></label><label class="feld">Art<select name="art">${this._optionen(d.arten.map((x) => [x, x]), a.art)}</select></label></div>
        <div class="paar">${this._tagwahl("von", a.von, "Frühestens")}${this._tagwahl("bis", a.bis, "Spätestens")}</div>
        <div class="paar"><label class="feld">Dauer in Minuten<input type="number" name="dauer" min="5" max="600" value="${a.dauer}"></label><label class="feld">Wiederholen alle … Tage (0 = einmal)<input type="number" name="alle_tage" min="0" max="366" value="${a.alle_tage}"></label></div>
        <div class="paar"><label class="feld">Temperatur löst aus<select name="art_ausloeser"><option value="">Nein</option>${this._optionen(arten, art)}</select></label><label class="feld" data-nur="ausloeser">Grenze in °C<input type="number" name="grenze" step="0.5" min="-40" max="50" value="${grenze}"></label></div>
        <label class="haken" data-nur="nur"><input type="checkbox" name="nur_ausloeser" ${a.nur_ausloeser ? "checked" : ""}>Nur bei dieser Temperatur, sonst auslassen</label>
        <label class="haken"><input type="checkbox" name="frostfrei" ${a.frostfrei ? "checked" : ""}>Bei Frost auf mildes Wetter warten</label>
        <label class="feld">Anleitung<textarea name="wie" maxlength="2000">${esc(a.wie)}</textarea></label>
        <details data-name="pflanzen"><summary>Pflanzen (${a.pflanzen.length} gewählt)</summary><div class="wahl">${Object.entries(d.pflanzen).sort(nachName).map(([pid, p]) => `<label><input type="checkbox" name="pflanze" value="${esc(pid)}" ${a.pflanzen.includes(pid) ? "checked" : ""}>${esc(p.name)}</label>`).join("")}</div></details>
        <p class="fehler"></p>
        <div class="knoepfe"><button class="k voll">Speichern</button><button type="button" class="k" data-do="zu">Abbrechen</button>${id ? `<button type="button" class="k rot" data-do="aufgabeweg" data-sicher="nein" data-id="${esc(id)}">Löschen</button>` : ""}${a.geaendert && !a.eigen ? `<button type="button" class="k" data-do="aufgabeweg" data-art="original" data-id="${esc(id)}">Original wiederherstellen</button>` : ""}</div></form>`;
    }
    _formNotiz(key) {
      const t = this._d.termine.find((x) => x.key === key) || { titel: "", wie: "", datum: this._d.heute };
      return `<form class="gross" data-art="notiz" data-id="${esc(key)}"><h3>Einmalige Aufgabe bearbeiten</h3>
        <label class="feld">Was ist zu tun?<input type="text" name="titel" maxlength="120" required value="${esc(t.titel)}"></label>
        <label class="feld">Wann?<input type="date" name="datum" min="${this._d.heute}" value="${t.datum < this._d.heute ? this._d.heute : t.datum}"></label>
        <label class="feld">Notiz<textarea name="wie" maxlength="2000">${esc(t.wie)}</textarea></label><p class="fehler"></p>
        <div class="knoepfe"><button class="k voll">Speichern</button><button type="button" class="k" data-do="zu">Abbrechen</button></div></form>`;
    }
    _formPflanze(id) {
      const d = this._d;
      const p = d.pflanzen[id] || { name: "", info: "", gruppe: "topf", topf: false, rein: null, raus: null };
      const zieht = p.rein !== null || p.raus !== null;
      return `<form class="gross" data-art="pflanze" data-id="${esc(id)}"><h3>${id ? "Pflanze bearbeiten" : "Neue Pflanze"}</h3>
        <label class="feld">Name mit Sorte<input type="text" name="name" maxlength="120" required value="${esc(p.name)}"></label>
        <label class="feld">Was ist das für eine Sorte?<input type="text" name="info" maxlength="500" value="${esc(p.info)}"></label>
        <label class="feld">Gruppe<select name="gruppe">${this._optionen(Object.entries(d.gruppen), p.gruppe)}</select></label>
        <label class="haken"><input type="checkbox" name="topf" ${p.topf ? "checked" : ""}>Steht im Topf</label>
        <label class="haken"><input type="checkbox" name="umzug" ${zieht ? "checked" : ""}>Zieht im Winter ins Quartier</label>
        <div class="paar" data-nur="umzug"><label class="feld">Hinein, wenn es nachts kälter wird als … °C<input type="number" name="rein" step="0.5" min="-40" max="50" value="${p.rein ?? 3}"></label><label class="feld">Hinaus nach 7 Nächten über … °C<input type="number" name="raus" step="0.5" min="-40" max="50" value="${p.raus ?? 5}"></label></div>
        <p class="meta">Die Aufgaben für Einräumen und Ausräumen entstehen von selbst. In vorhandene Aufgaben wie Düngen nimmst du die Pflanze dort unter „Bearbeiten“ auf.</p><p class="fehler"></p>
        <div class="knoepfe"><button class="k voll">Speichern</button><button type="button" class="k" data-do="zu">Abbrechen</button></div></form>`;
    }
  }

  class GartenplanPanel extends HTMLElement {
    constructor() {
      super();
      this.attachShadow({ mode: "open" }).innerHTML = `<style>
        :host { display:block; min-height:100%; background:var(--primary-background-color,#fafafa); }
        header { position:sticky; top:0; z-index:3; display:flex; align-items:center; gap:8px; height:var(--header-height,56px); padding:0 12px; font-size:20px;
          background:var(--app-header-background-color,var(--primary-color,#03a9f4)); color:var(--app-header-text-color,var(--text-primary-color,#fff)); border-bottom:var(--app-header-border-bottom,none); }
        main { max-width:900px; margin:0 auto; padding:16px; }
        @media (max-width:600px) { main { padding:8px; } }
      </style><header><ha-menu-button></ha-menu-button><span>Gartenplan</span></header><main></main>`;
      this._menu = this.shadowRoot.querySelector("ha-menu-button");
      this._card = document.createElement(CARD);
      this._card.setConfig({ ansicht: "alles" });
      this.shadowRoot.querySelector("main").append(this._card);
    }
    connectedCallback() {
      // Vor der Anmeldung des Elements gesetzte Werte übernehmen
      for (const name of ["hass", "narrow"]) {
        if (!Object.hasOwn(this, name)) continue;
        const wert = this[name];
        delete this[name];
        this[name] = wert;
      }
    }
    set hass(hass) { this._menu.hass = this._card.hass = hass; }
    set narrow(narrow) { this._menu.narrow = narrow; }
  }

  customElements.define(CARD, GartenplanCard);
  customElements.define(PANEL, GartenplanPanel);
  window.customCards = window.customCards || [];
  window.customCards.push({ type: CARD, name: "Gartenplan", description: "Fällige Gartenaufgaben zum Abhaken", preview: true });
})();
