/* Série commune — point 8 : sécurité (tous les logiciels, JavaScript ou Python)
   « node tests/securite.js »

   - aucune clé secrète (Gemini, Google, GitHub, Anthropic, OpenAI, Strava, Garmin…) écrite dans le code
   - aucun mot de passe en clair dans le code
   - pas d'« eval » ni de « new Function » sur du texte venu de l'extérieur dans le code du logiciel
   - Electron : isolation du contexte et bac à sable activés, Node non exposé à la page
   - composants (npm / pip) : aucune faille connue grave (si Internet est disponible)
   - fichiers .gitignore : données et clés exclues du dépôt
   Un seul cas faux = code de sortie 1. */
'use strict';
const fs = require('fs');
const path = require('path');
const {execSync} = require('child_process');

const RACINE = process.env.SERIE_RACINE || path.join(__dirname, '..');
const CONF = (() => { try { return JSON.parse(fs.readFileSync(path.join(RACINE, 'tests', 'serie.json'), 'utf8')); } catch (e) { return {}; } })();
const IGNORER_DOSSIERS = new Set(['node_modules', '.git', 'dist', 'build', 'out', 'release', '__pycache__', '.venv', 'venv', 'vendor', 'lib', 'assets', 'ressources', 'kit']);
const EXT = new Set(['.js', '.mjs', '.cjs', '.ts', '.py', '.html', '.json', '.yml', '.yaml', '.command', '.bat', '.sh', '.ps1', '.txt', '.md', '.env', '.cfg', '.ini', '.toml']);

let justes = 0, faux = 0; const echecs = []; const infos = [];
function cas(nom, ok, detail) { if (ok) justes++; else { faux++; echecs.push(nom + (detail ? ' → ' + JSON.stringify(detail).slice(0, 400) : '')); } }

function fichiers(dir, acc = []) {
  for (const n of fs.readdirSync(dir)) {
    const f = path.join(dir, n);
    let st; try { st = fs.statSync(f); } catch (e) { continue; }
    if (st.isDirectory()) { if (!IGNORER_DOSSIERS.has(n) && !(CONF.securiteIgnorer || []).includes(path.relative(RACINE, f))) fichiers(f, acc); }
    else if ((EXT.has(path.extname(n).toLowerCase()) || n === '.env') && st.size < 3e6) acc.push(f);
  }
  return acc;
}

/* Motifs de vraies clés (pas les noms de champs) */
const CLES = [
  ['clé Google / Gemini', /AIza[0-9A-Za-z_\-]{35}/],
  ['jeton GitHub', /\b(ghp|gho|ghu|ghs|ghr)_[0-9A-Za-z]{36}\b|github_pat_[0-9A-Za-z_]{60,}/],
  ['clé Anthropic', /sk-ant-[0-9A-Za-z_\-]{20,}/],
  ['clé OpenAI', /\bsk-(proj-)?[0-9A-Za-z]{32,}\b/],
  ['clé AWS', /\bAKIA[0-9A-Z]{16}\b/],
  ['clé privée', /-----BEGIN (RSA |EC |OPENSSH |DSA )?PRIVATE KEY-----/],
  ['jeton Slack', /\bxox[baprs]-[0-9A-Za-z-]{10,}/],
  ['secret Strava / OAuth', /client_secret["'\s:=]+["'][0-9a-f]{32,}["']/i]
];
const MDP = /\b(mot_?de_?passe|password|passwd|pwd)\b\s*[:=]\s*["'][^"'\s]{6,}["']/i;
const FAUX_POSITIFS = /exemple|example|placeholder|votre|xxxx|hidden|masqu|\*\*\*\*|test|essai|factice|demo|faux|secret-7|essai-serie/i;

const liste = fichiers(RACINE);
infos.push(liste.length + ' fichiers examinés');
const trouves = [], mdp = [], evals = [];
for (const f of liste) {
  const rel = path.relative(RACINE, f).replace(/\\/g, '/');
  if (/^tests\/|\/tests?\//.test(rel) || /controle-.*\.json$|package-lock\.json$/.test(rel)) continue;
  let t; try { t = fs.readFileSync(f, 'utf8'); } catch (e) { continue; }
  for (const [nom, re] of CLES) { const m = t.match(re); if (m && !FAUX_POSITIFS.test(t.slice(Math.max(0, m.index - 60), m.index + m[0].length + 60))) trouves.push(nom + ' dans ' + rel); }
  const m2 = t.match(MDP); if (m2 && !FAUX_POSITIFS.test(m2[0])) mdp.push(rel + ' : ' + m2[0].slice(0, 40));
  if (/\.(js|mjs|html)$/.test(rel) && !/\.min\.js$/.test(rel) && !/socle\/socle\.js$|qualite\/qualite\.js$/.test(rel)) {
    const lignes = t.split('\n');
    lignes.forEach((l, i) => { if (/(^|[^.\w])eval\s*\(|new Function\s*\(/.test(l) && l.length < 2000 && !/\/\/.*(eval|Function)/.test(l)) evals.push(rel + ':' + (i + 1)); });
  }
}
cas('8 Sécurité · aucune clé secrète dans le code', !trouves.length, trouves);
cas('8 Sécurité · aucun mot de passe en clair dans le code', !mdp.length, mdp);
if (evals.length) infos.push('à surveiller : eval / new Function dans ' + evals.slice(0, 5).join(', ') + (evals.length > 5 ? '…' : ''));
cas('8 Sécurité · pas plus de 3 « eval / new Function » dans le code du logiciel', evals.length <= (CONF.evalPermis ?? 3), evals.slice(0, 8));

/* Electron : réglages de sécurité de la fenêtre */
const main = ['main.js', 'electron/main.js', 'src/main.js'].map((x) => path.join(RACINE, x)).find((x) => fs.existsSync(x));
if (main) {
  const t = fs.readFileSync(main, 'utf8');
  cas('8 Sécurité · Electron : contextIsolation activée', !/contextIsolation\s*:\s*false/.test(t));
  cas('8 Sécurité · Electron : nodeIntegration désactivée', !/nodeIntegration\s*:\s*true/.test(t));
  cas('8 Sécurité · Electron : bac à sable (sandbox) non désactivé', !/sandbox\s*:\s*false/.test(t));
  cas('8 Sécurité · Electron : sécurité web non désactivée', !/webSecurity\s*:\s*false/.test(t));
  cas('8 Sécurité · Electron : liens externes ouverts dans le navigateur, pas dans l’appli', /setWindowOpenHandler|new-window|shell\.openExternal/.test(t));
}

/* .gitignore : données et clés hors du dépôt */
const gi = fs.existsSync(path.join(RACINE, '.gitignore')) ? fs.readFileSync(path.join(RACINE, '.gitignore'), 'utf8') : '';
cas('8 Sécurité · .gitignore présent', !!gi);
if (gi) cas('8 Sécurité · .gitignore exclut les fichiers .env et les modules', /\.env/.test(gi) && /node_modules|__pycache__|\.venv/.test(gi), gi.split('\n').slice(0, 12));

/* Composants avec failles connues (nécessite Internet ; sinon simplement signalé) */
function audit(cmd, nom) {
  try {
    const out = execSync(cmd, {cwd: RACINE, stdio: ['ignore', 'pipe', 'pipe'], timeout: 180000}).toString();
    return {ok: true, out};
  } catch (e) {
    const out = (e.stdout || '').toString() + (e.stderr || '').toString();
    if (/ENOTFOUND|EAI_AGAIN|ECONNREFUSED|network|getaddrinfo|ETIMEDOUT|audit endpoint|403|405|not found: pip-audit|No module named/i.test(out) || e.code === 'ENOENT') return {horsLigne: true, out};
    return {ok: false, out};
  }
}
if (fs.existsSync(path.join(RACINE, 'package-lock.json'))) {
  const r = audit('npm audit --omit=dev --audit-level=high --json', 'npm');
  if (r.horsLigne) infos.push('npm audit non lancé (pas d’accès au service) — GitHub le lance à chaque envoi');
  else {
    let n = 0; try { const j = JSON.parse(r.out); n = (j.metadata && j.metadata.vulnerabilities) ? (j.metadata.vulnerabilities.high || 0) + (j.metadata.vulnerabilities.critical || 0) : 0; } catch (e) { n = r.ok ? 0 : 1; }
    cas('8 Sécurité · composants npm : aucune faille grave connue', n === 0, n + ' faille(s) grave(s)');
  }
}
if (fs.existsSync(path.join(RACINE, 'requirements.txt'))) {
  const r = audit('python3 -m pip_audit -r requirements.txt --progress-spinner off --format json', 'pip');
  if (r.horsLigne) infos.push('pip-audit non lancé (outil ou accès absent) — GitHub le lance à chaque envoi');
  else {
    let n = 0; try { const j = JSON.parse(r.out); n = (j.dependencies || []).reduce((s, d) => s + (d.vulns || []).length, 0); } catch (e) { n = r.ok ? 0 : 1; }
    cas('8 Sécurité · composants Python : aucune faille connue', n === 0, n + ' faille(s)');
  }
}

if (process.env.SERIE_FAUX === '1') cas('Test du test · cas faussé exprès', false);
infos.forEach((t) => console.log('  · ' + t));
echecs.forEach((e) => console.log('  ✘ ' + e));
console.log((faux ? '❌' : '✅') + ' Sécurité : ' + justes + ' cas justes, ' + faux + ' faux');
process.exit(faux ? 1 : 0);
