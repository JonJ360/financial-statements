(function (root, factory) {
  'use strict';
  if (typeof module === 'object' && module.exports) module.exports = factory();
  else root.MercantileLayout = factory();
}(typeof globalThis !== 'undefined' ? globalThis : this, function () {
  'use strict';
  const VALUE_KEYS = Object.freeze(['current_period', 'current_ytd', 'prior_period', 'prior_ytd']);
  const GROUPS = Object.freeze([
    ['mercantile_cam', 'CAM Expenses'],
    ['mercantile_apartment', 'Apartment Expenses'],
    ['mercantile_depreciation_interest', 'Depreciation & Interest'],
    ['mercantile_other', 'Other Operating Expenses']
  ]);

  function groupId(row) {
    if (['606-00-00', '623-00-00'].includes(row.account_number)) return 'mercantile_depreciation_interest';
    if (['612-00-00', '619-00-00'].includes(row.account_number) || /\bCAM\b/i.test(row.label)) return 'mercantile_cam';
    if (/\bAPT\b/i.test(row.label)) return 'mercantile_apartment';
    return 'mercantile_other';
  }

  // Published GP presentation amounts have five decimal places. Sum exactly;
  // never round or rewrite original account values (including prior-year data).
  function units(value) {
    const match = /^(-?)(\d+)(?:\.(\d{1,5}))?$/.exec(String(value));
    if (!match) throw new Error('Mercantile layout received an invalid financial amount.');
    return (match[1] ? -1n : 1n) * (BigInt(match[2]) * 100000n + BigInt((match[3] || '').padEnd(5, '0')));
  }
  function amount(value) {
    const absolute = value < 0n ? -value : value;
    return `${value < 0n ? '-' : ''}${absolute / 100000n}.${String(absolute % 100000n).padStart(5, '0')}`;
  }

  function apply(report, selection) {
    if (selection !== 'property' || report?.meta?.company_code !== 'DMERC') return report;
    const rows = report.income;
    const section = rows.find(row => row.id === 'other_operating_expenses' && row.row_type === 'section');
    if (!section) throw new Error('Mercantile operating expense presentation is unavailable.');
    const accounts = rows.filter(row => row.row_type === 'account' && row.parent_id === section.id);
    const groups = GROUPS.map(([id, label]) => {
      const children = accounts.filter(row => groupId(row) === id).map(row => ({ ...row, parent_id: id }));
      const values = Object.fromEntries(VALUE_KEYS.map(key => [key, amount(children.reduce((sum, row) => sum + units(row.values[key]), 0n))]));
      return [
        { id: `${id}_heading`, parent_id: null, row_type: 'heading', level: 0, label, values: {} },
        { id, parent_id: null, row_type: 'section', level: 0, label, values },
        ...children
      ];
    });
    const income = [];
    for (const row of rows) {
      if (row.id === 'other_operating_expenses_heading') continue;
      if (row === section) income.push(...groups.flat());
      else if (!(row.row_type === 'account' && row.parent_id === section.id)) income.push(row);
    }
    return { ...report, income };
  }
  return Object.freeze({ apply, groupId, VALUE_KEYS });
}));
