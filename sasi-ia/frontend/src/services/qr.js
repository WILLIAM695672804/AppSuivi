/**
 * Encodeur de code QR (ISO/IEC 18004), sans dépendance.
 *
 * Pourquoi ici plutôt qu'un service en ligne : le code QR de la double
 * authentification contient la clé secrète du compte. Il est calculé dans le
 * navigateur et n'en sort jamais.
 *
 * Périmètre volontairement réduit : mode octet (UTF-8), correction d'erreur M
 * (15 % de modules récupérables), versions 1 à 10, soit 213 octets au plus,
 * largement assez pour une adresse otpauth://. Le masque est choisi par les
 * quatre pénalités de la norme. Algorithme d'après le générateur de référence
 * de Project Nayuki (MIT) ; résultat comparé à python-qrcode, module par module
 * (src/tests/qr.test.js).
 */

// Correction M, versions 1 à 10 : octets de correction par bloc, nombre de blocs.
const CORRECTION_PAR_BLOC = [0, 10, 16, 26, 18, 24, 16, 18, 22, 22, 26];
const BLOCS = [0, 1, 1, 1, 2, 2, 4, 4, 4, 5, 5];
const BITS_FORMAT_M = 0;
export const VERSION_MAX = 10;

function modulesDeDonnees(version) {
  let n = (16 * version + 128) * version + 64;
  if (version >= 2) {
    const alignements = Math.floor(version / 7) + 2;
    n -= (25 * alignements - 10) * alignements - 55;
    if (version >= 7) n -= 36;
  }
  return n;
}

function capacite(version) {
  return Math.floor(modulesDeDonnees(version) / 8)
    - CORRECTION_PAR_BLOC[version] * BLOCS[version];
}

// --------------------------------------------------------------- Reed-Solomon
function multiplier(x, y) {
  let z = 0;
  for (let i = 7; i >= 0; i--) {
    z = (z << 1) ^ ((z >>> 7) * 0x11d);
    z ^= ((y >>> i) & 1) * x;
  }
  return z;
}

function diviseur(degre) {
  const resultat = new Array(degre).fill(0);
  resultat[degre - 1] = 1;
  let racine = 1;
  for (let i = 0; i < degre; i++) {
    for (let j = 0; j < resultat.length; j++) {
      resultat[j] = multiplier(resultat[j], racine);
      if (j + 1 < resultat.length) resultat[j] ^= resultat[j + 1];
    }
    racine = multiplier(racine, 0x02);
  }
  return resultat;
}

function reste(donnees, div) {
  const resultat = div.map(() => 0);
  for (const octet of donnees) {
    const facteur = octet ^ resultat.shift();
    resultat.push(0);
    div.forEach((coef, i) => { resultat[i] ^= multiplier(coef, facteur); });
  }
  return resultat;
}

// --------------------------------------------------------------- données
function octetsDeDonnees(texte, version) {
  const octets = Array.from(new TextEncoder().encode(texte));
  const bits = [];
  const ajouter = (valeur, longueur) => {
    for (let i = longueur - 1; i >= 0; i--) bits.push((valeur >>> i) & 1);
  };
  ajouter(0b0100, 4);                                   // mode octet
  ajouter(octets.length, version <= 9 ? 8 : 16);
  octets.forEach((o) => ajouter(o, 8));
  const total = capacite(version) * 8;
  ajouter(0, Math.min(4, total - bits.length));         // terminateur
  ajouter(0, (8 - (bits.length % 8)) % 8);
  const resultat = [];
  for (let i = 0; i < bits.length; i += 8) {
    resultat.push(bits.slice(i, i + 8).reduce((a, b) => (a << 1) | b, 0));
  }
  for (let remplissage = 0xec; resultat.length < capacite(version); remplissage ^= 0xec ^ 0x11) {
    resultat.push(remplissage);
  }
  return resultat;
}

function entrelacer(donnees, version) {
  const nbBlocs = BLOCS[version];
  const correction = CORRECTION_PAR_BLOC[version];
  const brut = Math.floor(modulesDeDonnees(version) / 8);
  const courts = nbBlocs - (brut % nbBlocs);
  const longueurCourte = Math.floor(brut / nbBlocs);
  const div = diviseur(correction);
  const blocs = [];
  for (let i = 0, k = 0; i < nbBlocs; i++) {
    const bloc = donnees.slice(k, k + longueurCourte - correction + (i < courts ? 0 : 1));
    k += bloc.length;
    const ecc = reste(bloc, div);
    if (i < courts) bloc.push(0);
    blocs.push(bloc.concat(ecc));
  }
  const resultat = [];
  for (let i = 0; i < blocs[0].length; i++) {
    blocs.forEach((bloc, j) => {
      if (i !== longueurCourte - correction || j >= courts) resultat.push(bloc[i]);
    });
  }
  return resultat;
}

// --------------------------------------------------------------- matrice
function positionsAlignement(version, taille) {
  if (version === 1) return [];
  const n = Math.floor(version / 7) + 2;
  const pas = Math.floor((version * 8 + n * 3 + 5) / (n * 4 - 4)) * 2;
  const resultat = [6];
  for (let pos = taille - 7; resultat.length < n; pos -= pas) resultat.splice(1, 0, pos);
  return resultat;
}

function grille(version) {
  const taille = version * 4 + 17;
  const modules = Array.from({ length: taille }, () => new Array(taille).fill(false));
  const fonction = Array.from({ length: taille }, () => new Array(taille).fill(false));
  const poser = (x, y, sombre) => { modules[y][x] = sombre; fonction[y][x] = true; };

  for (let i = 0; i < taille; i++) { poser(6, i, i % 2 === 0); poser(i, 6, i % 2 === 0); }
  [[3, 3], [taille - 4, 3], [3, taille - 4]].forEach(([cx, cy]) => {
    for (let dy = -4; dy <= 4; dy++) {
      for (let dx = -4; dx <= 4; dx++) {
        const d = Math.max(Math.abs(dx), Math.abs(dy));
        const x = cx + dx;
        const y = cy + dy;
        if (x >= 0 && x < taille && y >= 0 && y < taille) poser(x, y, d !== 2 && d !== 4);
      }
    }
  });
  const alignements = positionsAlignement(version, taille);
  alignements.forEach((ay, i) => alignements.forEach((ax, j) => {
    const coin = (i === 0 && j === 0) || (i === 0 && j === alignements.length - 1)
      || (i === alignements.length - 1 && j === 0);
    if (coin) return;
    for (let dy = -2; dy <= 2; dy++) {
      for (let dx = -2; dx <= 2; dx++) {
        poser(ax + dx, ay + dy, Math.max(Math.abs(dx), Math.abs(dy)) !== 1);
      }
    }
  }));
  poserFormat(modules, fonction, 0);                    // réserve les emplacements
  if (version >= 7) {
    let r = version;
    for (let i = 0; i < 12; i++) r = (r << 1) ^ ((r >>> 11) * 0x1f25);
    const bits = (version << 12) | r;
    for (let i = 0; i < 18; i++) {
      const sombre = ((bits >>> i) & 1) !== 0;
      const a = taille - 11 + (i % 3);
      const b = Math.floor(i / 3);
      poser(a, b, sombre); poser(b, a, sombre);
    }
  }
  return { taille, modules, fonction };
}

function poserFormat(modules, fonction, masque) {
  const taille = modules.length;
  const donnees = (BITS_FORMAT_M << 3) | masque;
  let r = donnees;
  for (let i = 0; i < 10; i++) r = (r << 1) ^ ((r >>> 9) * 0x537);
  const bits = ((donnees << 10) | r) ^ 0x5412;
  const bit = (i) => ((bits >>> i) & 1) !== 0;
  const poser = (x, y, sombre) => { modules[y][x] = sombre; fonction[y][x] = true; };
  for (let i = 0; i <= 5; i++) poser(8, i, bit(i));
  poser(8, 7, bit(6)); poser(8, 8, bit(7)); poser(7, 8, bit(8));
  for (let i = 9; i < 15; i++) poser(14 - i, 8, bit(i));
  for (let i = 0; i < 8; i++) poser(taille - 1 - i, 8, bit(i));
  for (let i = 8; i < 15; i++) poser(8, taille - 15 + i, bit(i));
  poser(8, taille - 8, true);                           // module sombre fixe
}

function placer(modules, fonction, octets) {
  const taille = modules.length;
  let i = 0;
  for (let droite = taille - 1; droite >= 1; droite -= 2) {
    if (droite === 6) droite = 5;
    for (let v = 0; v < taille; v++) {
      for (let j = 0; j < 2; j++) {
        const x = droite - j;
        const montant = ((droite + 1) & 2) === 0;
        const y = montant ? taille - 1 - v : v;
        if (!fonction[y][x] && i < octets.length * 8) {
          modules[y][x] = ((octets[i >>> 3] >>> (7 - (i & 7))) & 1) !== 0;
          i++;
        }
      }
    }
  }
}

const MASQUES = [
  (x, y) => (x + y) % 2 === 0,
  (x, y) => y % 2 === 0,
  (x) => x % 3 === 0,
  (x, y) => (x + y) % 3 === 0,
  (x, y) => (Math.floor(x / 3) + Math.floor(y / 2)) % 2 === 0,
  (x, y) => ((x * y) % 2) + ((x * y) % 3) === 0,
  (x, y) => (((x * y) % 2) + ((x * y) % 3)) % 2 === 0,
  (x, y) => (((x + y) % 2) + ((x * y) % 3)) % 2 === 0,
];

function masquer(modules, fonction, masque) {
  const regle = MASQUES[masque];
  modules.forEach((ligne, y) => ligne.forEach((_, x) => {
    if (!fonction[y][x] && regle(x, y)) ligne[x] = !ligne[x];
  }));
}

/** Les quatre pénalités de la norme (§ 7.8.3) : le masque le moins pénalisé gagne. */
export function penalite(modules) {
  const taille = modules.length;
  let score = 0;
  const lignes = [];
  for (let i = 0; i < taille; i++) {
    lignes.push(modules[i]);
    lignes.push(modules.map((ligne) => ligne[i]));
  }
  const motif = [true, false, true, true, true, false, true];
  for (const l of lignes) {
    for (let x = 0, debut = 0; x <= taille; x++) {           // N1 : séries de 5 et plus
      if (x === taille || l[x] !== l[debut]) {
        if (x - debut >= 5) score += 3 + (x - debut - 5);
        debut = x;
      }
    }
    for (let x = 0; x + 7 <= taille; x++) {                  // N3 : faux repère
      if (!motif.every((m, k) => l[x + k] === m)) continue;
      const clair = (a, b) => {
        for (let k = a; k < b; k++) if (k >= 0 && k < taille && l[k]) return false;
        return true;
      };
      if (clair(x - 4, x)) score += 40;
      if (clair(x + 7, x + 11)) score += 40;
    }
  }
  for (let y = 0; y + 1 < taille; y++) {                     // N2 : carrés 2 × 2
    for (let x = 0; x + 1 < taille; x++) {
      const c = modules[y][x];
      if (c === modules[y][x + 1] && c === modules[y + 1][x] && c === modules[y + 1][x + 1]) {
        score += 3;
      }
    }
  }
  const sombres = modules.reduce((n, l) => n + l.filter(Boolean).length, 0);
  const total = taille * taille;                             // N4 : équilibre
  score += (Math.ceil(Math.abs(sombres * 20 - total * 10) / total) - 1) * 10;
  return score;
}

/**
 * Code QR d'un texte : { version, taille, masque, modules } où modules[y][x]
 * vaut true pour un module sombre. `masque` impose un masque (essais).
 */
export function encoderQR(texte, { masque = null } = {}) {
  const longueur = new TextEncoder().encode(texte).length;
  let version = 1;
  while (version <= VERSION_MAX
         && 4 + (version <= 9 ? 8 : 16) + 8 * longueur > capacite(version) * 8) version++;
  if (version > VERSION_MAX) throw new Error('Texte trop long pour un code QR de version 10.');
  const { taille, modules, fonction } = grille(version);
  placer(modules, fonction, entrelacer(octetsDeDonnees(texte, version), version));
  const essayer = (m) => {
    const copie = modules.map((l) => l.slice());
    masquer(copie, fonction, m);
    poserFormat(copie, fonction, m);
    return copie;
  };
  let choisi = masque;
  let resultat = null;
  if (choisi === null) {
    let meilleur = Infinity;
    for (let m = 0; m < 8; m++) {
      const essai = essayer(m);
      const p = penalite(essai);
      if (p < meilleur) { meilleur = p; choisi = m; resultat = essai; }
    }
  } else {
    resultat = essayer(choisi);
  }
  return { version, taille, masque: choisi, modules: resultat };
}

/** Tracé SVG (un seul chemin), marge de quatre modules comme l'exige la norme. */
export function cheminQR(modules) {
  let d = '';
  modules.forEach((ligne, y) => ligne.forEach((sombre, x) => {
    if (sombre) d += `M${x + 4} ${y + 4}h1v1h-1z`;
  }));
  return d;
}
