/* Série commune — point 10 : le « test du test »
   « node tests/test-du-test.js »

   Un banc d'essai qui ne voit pas les erreurs ne sert à rien. Ce test introduit volontairement de petites
   erreurs dans les calculs (un « + » changé en « − », un « × » en « ÷ », un « < » en « <= », une constante modifiée…),
   relance le banc à chaque fois, et vérifie qu'il les détecte. Le fichier d'origine est toujours remis en place.

   Réglages dans tests/serie.json :
     "mutation": {"fichiers": ["app/engine.js"], "commande": "node tests/banc-calculs.js", "mutants": 30, "seuil": 0.7}
   Vérifie aussi que les bancs refusent bien un cas faussé exprès (SOCLE_FAUX=1, SERIE_FAUX=1).
   Résultat : tests/controle-test-du-test.json (+ la liste des erreurs NON détectées, pour renforcer le banc). */
'use strict';
const fs = require('fs');
const path = require('path');
const {spawnSync} = require('child_process');
/* Python : pas de fichiers .pyc pendant le test du test (une erreur introduite puis retirée dans la même seconde
   pouvait rester en cache et fausser le score). */

const RACINE = process.env.SERIE_RACINE || path.join(__dirname, '..');
const CONF = (() => { try { return JSON.parse(fs.readFileSync(path.join(RACINE, 'tests', 'serie.json'), 'utf8')); } catch (e) { return {}; } })();
const M = Object.assign({mutants: 30, seuil: 0.7, delai: 180000}, CONF.mutation || {});
const SUFFIXE = '.original-test-du-test';

let justes = 0, faux = 0; const echecs = [], infos = [];
function cas(nom, ok, detail) { if (ok) justes++; else { faux++; echecs.push(nom + (detail !== undefined ? ' → ' + JSON.stringify(detail).slice(0, 600) : '')); } }

function lancer(commande, env) {
  const r = spawnSync(commande, {cwd: RACINE, shell: true, env: Object.assign({}, process.env, {PYTHONDONTWRITEBYTECODE: '1'}, env || {}), timeout: M.delai, encoding: 'utf8', maxBuffer: 64 * 1024 * 1024});
  return {code: r.status === null ? 'délai' : r.status, sortie: (r.stdout || '') + (r.stderr || '')};
}

/* Remet en place un original resté d'un test interrompu */
function restaurerTout() {
  for (const f of M.fichiers || []) {
    const p = path.join(RACINE, f);
    if (fs.existsSync(p + SUFFIXE)) { fs.copyFileSync(p + SUFFIXE, p); fs.unlinkSync(p + SUFFIXE); console.log('  · ' + f + ' remis en place (test précédent interrompu)'); }
  }
}

/* Repère les endroits où une petite erreur change le résultat d'un calcul */
const REGLES = [
  {nom: '+ → −', re: /(\w|\))\s\+\s(?=[\w(])/g, rempl: (m) => m.replace(' + ', ' - ')},
  {nom: '− → +', re: /(\w|\))\s-\s(?=[\w(])/g, rempl: (m) => m.replace(' - ', ' + ')},
  {nom: '× → ÷', re: /(\w|\))\s?\*\s?(?=[\w(])/g, rempl: (m) => m.replace('*', '/')},
  {nom: '÷ → ×', re: /(\w|\))\s?\/\s?(?=[\w(])/g, rempl: (m) => m.replace('/', '*')},
  {nom: '< → <=', re: /\s<\s/g, rempl: () => ' <= '},
  {nom: '> → >=', re: /\s>\s/g, rempl: () => ' >= '},
  {nom: '<= → <', re: /\s<=\s/g, rempl: () => ' < '},
  {nom: '>= → >', re: /\s>=\s/g, rempl: () => ' > '},
  {nom: 'constante ×1,1', re: /(?<![\w.$'"#])(\d+\.\d+)(?![\w.])/g, rempl: (m) => String(Math.round(parseFloat(m) * 1.1 * 1e6) / 1e6)},
  {nom: 'Math.max → Math.min', re: /Math\.max\(/g, rempl: () => 'Math.min('},
  {nom: 'Math.min → Math.max', re: /Math\.min\(/g, rempl: () => 'Math.max('}
];

function sites(texte) {
  const lignes = texte.split('\n');
  const res = [];
  let pos = 0, dansCommentaire = false;
  lignes.forEach((l, i) => {
    const t = l.trim();
    const etaitCommentaire = dansCommentaire;
    // commentaires sur plusieurs lignes /* … */ : jamais modifiés
    const ouvre = l.lastIndexOf('/*'), ferme = l.lastIndexOf('*/');
    if (ouvre >= 0 && ouvre > ferme) dansCommentaire = true; else if (ferme >= 0) dansCommentaire = false;
    const ignorer = etaitCommentaire || (ouvre >= 0 && l.slice(0, ouvre).trim() === '') || !t || t.startsWith('#') || /^("""|''')/.test(t) || /^(def |class |import |from )/.test(t) || t.startsWith('//') || t.startsWith('*') || t.startsWith('/*') || /console\.|toFixed|toLocaleString|innerHTML|textContent|querySelector|\.push\(['"`]|\+\s*['"`]|['"`]\s*\+/.test(l) || l.length > 400;
    if (!ignorer) {
      for (const r of REGLES) {
        r.re.lastIndex = 0; let m;
        while ((m = r.re.exec(l))) {
          // pas dans une chaîne de caractères (approximation : nombre de guillemets avant pair)
          const avant = l.slice(0, m.index);
          if (((avant.match(/'/g) || []).length % 2) || ((avant.match(/"/g) || []).length % 2) || ((avant.match(/`/g) || []).length % 2)) continue;
          if (/\/\//.test(avant)) continue;
          res.push({ligne: i + 1, debut: pos + m.index, fin: pos + m.index + m[0].length, avant: m[0], apres: r.rempl(m[0]), regle: r.nom, texte: t.slice(0, 120)});
        }
      }
    }
    pos += l.length + 1;
  });
  return res;
}

function choisir(liste, n) {
  if (liste.length <= n) return liste;
  const pas = liste.length / n, res = [];
  for (let i = 0; i < n; i++) res.push(liste[Math.floor(i * pas + pas / 2)]);
  return res;
}

let interrompu = false;
process.on('SIGINT', () => { interrompu = true; });
process.on('SIGTERM', () => { interrompu = true; });

(function principal() {
  console.log('Test du test — ' + (CONF.logiciel || path.basename(RACINE)));
  restaurerTout();

  /* 1. Les bancs refusent un cas faussé exprès */
  if (fs.existsSync(path.join(RACINE, 'tests', 'banc-socle.js'))) {
    const r = lancer('node tests/banc-socle.js', {SOCLE_FAUX: '1'});
    cas('banc du socle : un cas faussé exprès est détecté', r.code !== 0, r.sortie.split('\n').slice(-3));
  }
  if (M.commande) {
    const r0 = lancer(M.commande);
    cas('banc de calculs juste avant le test (point de départ)', r0.code === 0, r0.sortie.split('\n').slice(-4));
    if (r0.code !== 0) return fin();
  }

  /* 2. Petites erreurs introduites dans les calculs */
  if (!M.fichiers || !M.commande) { infos.push('pas de « mutation » dans tests/serie.json : seuls les cas faussés exprès sont vérifiés'); return fin(); }
  const rapport = [];
  for (const f of M.fichiers) {
    const p = path.join(RACINE, f);
    const original = fs.readFileSync(p, 'utf8');
    let tous = sites(original);
    /* Zone de calcul seulement (fichiers qui mélangent écran et calculs) : "zone": {"debut": "texte", "fin": "texte"} */
    const z = (M.zones || {})[f] || M.zone;
    const fns = (M.fonctions || {})[f];
    if (fns) {
      const plages = [];
      for (const nom of fns) {
        const i = original.search(new RegExp('function\\s+' + nom + '\\s*\\('));
        if (i < 0) { infos.push(f + ' : fonction ' + nom + ' introuvable'); continue; }
        let j = original.indexOf('{', original.indexOf(')', i)), n = 0, k = j;
        for (; k < original.length; k++) { const c = original[k]; if (c === '{') n++; else if (c === '}') { n--; if (!n) break; } }
        plages.push([j, k]);
      }
      tous = tous.filter((x) => plages.some(([a, b]) => x.debut >= a && x.fin <= b));
    }
    if (z) { const a = original.indexOf(z.debut), b = original.indexOf(z.fin, a + 1); if (a >= 0 && b > a) tous = tous.filter((x) => x.debut >= a && x.fin <= b); else infos.push(f + ' : zone de calcul introuvable (' + z.debut + ' … ' + z.fin + ')'); }
    const choisis = choisir(tous, Math.max(1, Math.round(M.mutants / M.fichiers.length)));
    infos.push(f + ' : ' + tous.length + ' endroits modifiables, ' + choisis.length + ' essayés');
    fs.copyFileSync(p, p + SUFFIXE);
    try {
      for (const s of choisis) {
        if (interrompu) break;
        const mutant = original.slice(0, s.debut) + s.apres + original.slice(s.fin);
        fs.writeFileSync(p, mutant);
        const r = lancer(M.commande);
        const detecte = r.code !== 0;
        rapport.push({fichier: f, ligne: s.ligne, regle: s.regle, code: s.texte, detecte});
        process.stdout.write(detecte ? '✔' : '·');
      }
    } finally {
      fs.writeFileSync(p, original);
      fs.unlinkSync(p + SUFFIXE);
    }
    process.stdout.write('\n');
  }
  const detectes = rapport.filter((x) => x.detecte).length;
  const score = rapport.length ? detectes / rapport.length : 1;
  cas('le banc détecte au moins ' + Math.round(M.seuil * 100) + ' % des erreurs introduites (' + detectes + '/' + rapport.length + ' = ' + Math.round(score * 100) + ' %)', score >= M.seuil);
  if (M.objectif && score < M.objectif) infos.push('Objectif : ' + Math.round(M.objectif * 100) + ' % — le seuil ne doit jamais baisser, et se relève à chaque cas ajouté (« seuil » dans tests/serie.json).');
  const survivants = rapport.filter((x) => !x.detecte);
  if (survivants.length) {
    infos.push('Erreurs NON détectées (à couvrir par de nouveaux cas) :');
    survivants.slice(0, 15).forEach((x) => infos.push('   ' + x.fichier + ':' + x.ligne + ' [' + x.regle + '] ' + x.code));
  }
  try { fs.writeFileSync(path.join(RACINE, 'tests', 'controle-test-du-test.json'), JSON.stringify({date: new Date().toISOString(), score, detectes, total: rapport.length, survivants}, null, 2)); } catch (e) { /* lecture seule */ }
  fin();
})();

function fin() {
  if (process.env.SERIE_FAUX === '1') cas('Test du test · cas faussé exprès', false);
  infos.forEach((t) => console.log('  · ' + t));
  echecs.forEach((e) => console.log('  ✘ ' + e));
  console.log((faux ? '❌' : '✅') + ' Test du test : ' + justes + ' cas justes, ' + faux + ' faux');
  process.exit(faux ? 1 : 0);
}
