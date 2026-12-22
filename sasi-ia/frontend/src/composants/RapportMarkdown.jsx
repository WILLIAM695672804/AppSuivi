import React from 'react';

function enLigne(texte) {
  return String(texte).split(/(\*\*[^*]+\*\*|`[^`]+`)/).map((morceau, i) => {
    if (/^\*\*[^*]+\*\*$/.test(morceau)) return <b key={i}>{morceau.slice(2, -2)}</b>;
    if (/^`[^`]+`$/.test(morceau)) return <code key={i}>{morceau.slice(1, -1)}</code>;
    return <React.Fragment key={i}>{morceau}</React.Fragment>;
  });
}

const cellules = (ligne) => ligne.trim().replace(/^\||\|$/g, '').split('|').map((c) => c.trim());

/**
 * Rapport Markdown rendu en titres, paragraphes, listes et TABLEAUX : le
 * rapport de validation se lit enfin, au lieu d'un bloc de texte brut.
 */
export default function RapportMarkdown({ texte }) {
  const lignes = String(texte || '').split('\n');
  const blocs = [];
  let i = 0;
  while (i < lignes.length) {
    const ligne = lignes[i];
    if (/^\s*\|/.test(ligne) && /^\s*\|?\s*:?-{3,}/.test(lignes[i + 1] || '')) {
      const entete = cellules(ligne);
      const corps = [];
      i += 2;
      while (i < lignes.length && /^\s*\|/.test(lignes[i])) { corps.push(cellules(lignes[i])); i += 1; }
      blocs.push(
        <div className="defile" key={blocs.length}>
          <table className="tableau-rapport">
            <thead><tr>{entete.map((c, j) => <th key={j} scope="col">{enLigne(c)}</th>)}</tr></thead>
            <tbody>{corps.map((l, k) => (
              <tr key={k}>{l.map((c, j) => <td key={j}>{enLigne(c)}</td>)}</tr>))}</tbody>
          </table>
        </div>);
      continue;
    }
    const titre = /^(#{1,4})\s+(.*)$/.exec(ligne);
    if (titre) {
      const Balise = `h${Math.min(titre[1].length + 1, 4)}`;
      blocs.push(<Balise key={blocs.length} className="titre-rapport">{enLigne(titre[2])}</Balise>);
    } else if (/^\s*[-*]\s+/.test(ligne)) {
      const elements = [];
      while (i < lignes.length && /^\s*[-*]\s+/.test(lignes[i])) {
        elements.push(lignes[i].replace(/^\s*[-*]\s+/, ''));
        i += 1;
      }
      blocs.push(<ul key={blocs.length} className="liste-rapport">
        {elements.map((e, k) => <li key={k}>{enLigne(e)}</li>)}</ul>);
      continue;
    } else if (ligne.trim()) {
      blocs.push(<p key={blocs.length}>{enLigne(ligne)}</p>);
    }
    i += 1;
  }
  return <div className="rapport-lisible">{blocs}</div>;
}
