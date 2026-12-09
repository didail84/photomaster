/* Lance TOUTE la série de tests d'un logiciel, dans l'ordre, et donne un seul verdict.
   « node tests/serie.js »  (ou « npm run test:serie »)

     1. banc commun du socle (tests/banc-socle.js)
     1. bancs propres au logiciel (liste "bancs" de tests/serie.json, + banc sans fenêtre si "bancNoeud")
     8. sécurité (tests/securite.js)
     2 à 9. série commune dans le navigateur (tests/serie-commune.js) ou dans la fenêtre Python (tests/serie_commune.py)
    10. test du test (tests/test-du-test.js) — seulement avec --complet ou SERIE_COMPLET=1 (plus long)

   Écrit controle-serie-complete.json. Un seul échec = code de sortie 1. */
'use strict';
const fs = require('fs');
const path = require('path');
const {spawnSync} = require('child_process');

const RACINE = process.env.SERIE_RACINE || path.join(__dirname, '..');
const CONF = (() => { try { return JSON.parse(fs.readFileSync(path.join(RACINE, 'tests', 'serie.json'), 'utf8')); } catch (e) { return {}; } })();
const complet = process.argv.includes('--complet') || process.env.SERIE_COMPLET === '1';
const PY = process.env.PYTHON || (process.platform === 'win32' ? 'python' : 'python3');
const ici = (f) => fs.existsSync(path.join(RACINE, f));

const etapes = [];
if (ici('tests/banc-socle.js')) etapes.push(['1 Banc du socle', 'node tests/banc-socle.js']);
for (const b of CONF.bancs || []) etapes.push(['1 Banc du logiciel', b.replace(/^python3? /, PY + ' ')]);
if (CONF.bancNoeud) etapes.push(['1 Banc sans fenêtre', 'node tests/banc-noeud.js']);
etapes.push(['8 Sécurité', 'node tests/securite.js']);
if (CONF.fenetre) etapes.push(['2-9 Série commune (fenêtre)', PY + ' tests/serie_commune.py']);
else etapes.push(['2-9 Série commune (navigateur)', 'node tests/serie-commune.js']);
if (complet) etapes.push(['10 Test du test', 'node tests/test-du-test.js']);

const res = [];
for (const [nom, cmd] of etapes) {
  console.log('\n━━━ ' + nom + ' — ' + cmd);
  const t0 = Date.now();
  const r = spawnSync(cmd, {cwd: RACINE, shell: true, stdio: 'inherit', env: Object.assign({}, process.env, {SERIE_RACINE: RACINE})});
  res.push({etape: nom, commande: cmd, ok: r.status === 0, duree_s: Math.round((Date.now() - t0) / 100) / 10});
}
console.log('\n━━━ Bilan');
res.forEach((r) => console.log((r.ok ? '  ✔ ' : '  ✘ ') + r.etape + ' (' + r.duree_s + ' s)'));
const ok = res.every((r) => r.ok);
const pkg = (() => { try { return JSON.parse(fs.readFileSync(path.join(RACINE, 'package.json'), 'utf8')); } catch (e) { return {}; } })();
try {
  fs.writeFileSync(path.join(RACINE, 'controle-serie-complete.json'), JSON.stringify({logiciel: CONF.logiciel || pkg.productName || path.basename(RACINE), version: pkg.version || null,
    date: new Date().toISOString(), systeme: process.platform, complet, ok, etapes: res}, null, 2));
} catch (e) { /* lecture seule */ }
console.log((ok ? '✅ Série complète réussie' : '❌ Série complète en échec') + ' — ' + (CONF.logiciel || pkg.productName || path.basename(RACINE)));
process.exit(ok ? 0 : 1);
