import { tr } from '/i18n.js';
import { el, nf } from '/ui.js';

const reasons = {
  palette: tr('La paleta difiere.', 'The palette differs.'),
  assignment: tr('Asignaciones distintas.', 'Assignments differ.'),
  invalid_material: tr('Material desconocido.', 'Unknown material.'),
  count: tr('El total difiere.', 'The total differs.'),
  components: tr('Componentes distintos.', 'Components differ.'),
  triangles: tr('Los triángulos difieren.', 'Triangles differ.'),
  color_group: tr('Grupo de color incorrecto.', 'Incorrect colour group.'),
  paint_encoding: tr('Código de pintura incorrecto.', 'Incorrect paint encoding.'),
  base_material: tr('Material base incorrecto.', 'Incorrect base material.'),
  overrides: tr('Pintura adicional en las caras.', 'Additional paint on faces.'),
  volume_ranges: tr('Intervalo de caras incorrecto.', 'Incorrect face range.'),
  unreadable: tr('No se pudo leer la asignación.', 'Could not read the assignments.'),
};

function counts(report) {
  const faces = report.unit === 'faces';
  const columns = [tr('Color', 'Colour'), ...(faces ? [tr('Pintadas', 'Painted'), tr('Previstas', 'Expected')] :
    [tr('Sólidos previstos', 'Expected solids')]), '3MF'];
  const body = report.colors.map(color => {
    const swatch = el('i', { 'aria-hidden': 'true' });
    swatch.style.backgroundColor = color.hex;
    return el('tr', { class: color.actual !== color.expected ? 'material-issue' : '' },
      el('th', { scope: 'row' }, swatch, color.slot + ' ' + color.hex),
      faces ? el('td', {}, nf.format(color.painted)) : null, el('td', {}, nf.format(color.expected)),
      el('td', {}, nf.format(color.actual)));
  });
  return el('table', {}, el('thead', {}, el('tr', {}, columns.map(c => el('th', { scope: 'col' }, c)))),
    el('tbody', {}, body));
}

export function materialReport(checks) {
  if (!checks?.length) return null;
  const good = checks.filter(c => c.verified).length;
  return el('section', { class: 'material-checks' },
    el('strong', {}, tr(`Los materiales coinciden en ${good} de ${checks.length}`, `Materials match in ${good} of ${checks.length}`)),
    el('p', {}, tr('Se han vuelto a abrir los archivos 3MF. No se ha ejecutado el laminador.',
      'The 3MF files were reopened. No slicer was run.')),
    checks.map((report, index) => {
      const unit = report.unit === 'faces' ? tr('Cara ', 'Face ') : tr('Sólido ', 'Solid ');
      return el('details', { open: !report.verified || (index === 0 && good === checks.length) },
        el('summary', { class: report.verified ? '' : 'material-issue' },
          el('strong', {}, report.verified ? tr('Coincide', 'Match') : tr('Revisar', 'Review')), report.file),
        report.problems.map(code => el('p', { class: 'material-issue' }, reasons[code] || code)),
        report.colors ? counts(report) : null,
        report.unpainted_faces ? el('p', {}, tr('Caras sin pintar que toman el color 1', 'Unpainted faces using colour 1') +
          ': ' + nf.format(report.unpainted_faces)) : null,
        report.differences ? el('p', {}, tr('Diferencias', 'Differences') + ': ' + nf.format(report.differences)) : null,
        (report.examples || []).map(c => el('p', {}, unit + nf.format(c.number) + ': ' + c.expected + ' → ' + c.actual)));
    }));
}
