/* EnkiFlux : logique commune du suivi IaC et Azure (accueil et page iac.html).
   Données : versions.json, produit sans IA par scripts/versions.py.
   Principe : peu d'éléments à la fois, des jours plutôt que des dates, le rouge réservé à ce qui demande une action,
   un bouton « Vu » qui vide la liste. Un élément vu revient seulement si son échéance passe sous 30 jours. */
(function(){
  const MOIS = ["janv.","févr.","mars","avr.","mai","juin","juil.","août","sept.","oct.","nov.","déc."];
  const VU_KEY = "enkiflux-iac-vu-v1";
  const HOT = ["Version majeure","Changement cassant"];
  const todayISO = new Date().toLocaleDateString("en-CA", {timeZone: "America/Toronto"});
  const thisYear = Number(todayISO.slice(0,4));
  const toDate = d => new Date((d.length === 10 ? d : d + "-28") + "T00:00:00Z");
  const age = d => Math.round((toDate(todayISO) - toDate(d)) / 86400000);   // jours écoulés depuis d
  const until = d => -age(d);                                                 // jours restants jusqu'à d

  let vu = {};
  try{ vu = JSON.parse(localStorage.getItem(VU_KEY) || "{}") || {}; }catch(e){}
  const saveVu = () => { try{ localStorage.setItem(VU_KEY, JSON.stringify(vu)); }catch(e){} };

  function dateText(d){
    const [y,m,j] = d.split("-").map(Number);
    const yr = y !== thisYear ? " " + y : "";
    return d.length === 10 ? j + " " + MOIS[m-1] + yr : "fin " + MOIS[m-1] + " " + y;
  }

  // Un élément du suivi, retrait Azure ou changement d'outil, sous une forme unique
  function fromRetirement(r){
    const left = r.due ? until(r.due) : null;
    let action;
    if(r.k === "Retrait") action = left == null ? "Préparer la migration (date à confirmer)" : left < 0 ? "Échu : vérifier que la migration est faite" : "Migrer avant le " + dateText(r.due);
    else action = r.due ? "Vérifier l’impact avant le " + dateText(r.due) : "Vérifier l’impact sur tes déploiements";
    const hot = left != null && left >= 0 && left <= 90;
    return {id: "r-" + String(r.id).replace(/[^\w-]/g, ""), type: "retrait", k: r.k, u: r.u, action, subject: r.t,
      x: r.x, api: !!r.api, tags: r.cats || [], due: r.due || null, left, d: r.d, seen: r.seen || r.d, hot,
      urgent: left != null && left >= 0 && left <= 30, raw: r};
  }
  function fromEvent(e){
    const major = e.v.split(".")[0];
    const action = {
      "Version majeure": "Lire le guide de migration " + e.label + " " + major + ".x",
      "Changement cassant": "Vérifier avant de passer à " + e.label + " " + e.v,
      "Dépréciation": "Remplacer ce qui est déprécié dans " + e.label + " " + e.v,
      "Note de migration": "Lire les notes de migration de " + e.label + " " + e.v,
      "Nouvelle version": e.label + " " + e.v + " est disponible",
      "Version d'API": e.label + " " + e.v + " : nouvelles versions d’API Azure"
    }[e.k] || e.label + " " + e.v;
    const a = age(e.d);
    return {id: ("e-" + e.tool + "-" + e.v + "-" + e.k).toLowerCase().normalize("NFD").replace(/[^\w.-]+/g, "-"),
      type: "changement", k: e.k, u: e.u, action, subject: e.label + " " + e.v, notes: e.notes || [], more: e.more || 0,
      guide: e.guide, tool: e.tool, d: e.d, age: a, seen: e.seen || e.d, hot: HOT.includes(e.k) && a <= 30,
      urgent: HOT.includes(e.k) && a <= 7, raw: e};
  }

  function isVu(it){
    const rec = vu[it.id];
    if(!rec) return false;
    // un retrait vu revient quand son échéance passe sous 30 jours (s'il a été vu avant)
    if(it.left != null && it.left >= 0 && it.left <= 30 && (rec.left == null || rec.left > 30)) return false;
    return true;
  }
  function setVu(it, on){
    if(on) vu[it.id] = {at: todayISO, left: it.left == null ? null : it.left};
    else delete vu[it.id];
    saveVu();
  }

  function build(V){
    const retraits = V.retirements.map(fromRetirement);
    const changements = V.events.map(fromEvent);
    const all = [...retraits, ...changements];
    const actions = all.filter(it => it.hot && !isVu(it))
      .sort((a,b) => (b.urgent - a.urgent) || ((a.left ?? 999) - (b.left ?? 999)) || (a.age ?? 999) - (b.age ?? 999));
    // éléments « à surveiller » (gris) pour compléter le radar quand il y a de la place
    const watch = all.filter(it => !it.hot && !isVu(it) && (
        (it.type === "retrait" && it.left != null && it.left > 90 && it.left <= 180) ||
        (it.type === "changement" && it.k === "Dépréciation" && it.age <= 14)))
      .sort((a,b) => (a.left ?? 999) - (b.left ?? 999));
    const next = retraits.filter(r => r.left != null && r.left >= 0).sort((a,b) => a.left - b.left)[0] || null;
    return {retraits, changements, all, actions, watch, next};
  }

  // Colonne gauche d'un élément : jours restants (retrait) ou âge (changement)
  function whenParts(it){
    if(it.type === "retrait"){
      if(it.left == null) return {big: "?", small: "date à confirmer", cls: ""};
      if(it.left < 0) return {big: "échu", small: dateText(it.due), cls: "past"};
      return {big: it.left === 0 ? "auj." : it.left + " j", small: dateText(it.due), cls: it.left <= 90 ? "hot" : ""};
    }
    return {big: it.age <= 0 ? "auj." : it.age === 1 ? "hier" : it.age + " j", small: "publiée le " + dateText(it.d), cls: it.hot ? "hot" : ""};
  }

  function constraint(t){
    const [maj, min] = t.latest.v.split(".");
    return t.id === "terraform" ? `required_version = "~> ${maj}.${min}"` : `version = "~> ${maj}.${min}"`;
  }

  function load(){
    return fetch("versions.json", {cache: "no-store"}).then(r => r.ok ? r.json() : null).then(v => v && v.tools ? v : null).catch(() => null);
  }

  window.EnkiIAC = {MOIS, HOT, todayISO, age, until, dateText, build, isVu, setVu, whenParts, constraint, load};
})();
