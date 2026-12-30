(function (root, factory) {
  'use strict';
  if (typeof module === 'object' && module.exports) {
    module.exports = factory(require('../vendor/exceljs-4.4.0-force-full-calc.min.js'));
  } else {
    root.FinancialWorkbook = factory(root.ExcelJS);
  }
}(typeof globalThis !== 'undefined' ? globalThis : this, function (ExcelJS) {
  'use strict';

  const CURRENCY_FORMAT = '"$"#,##0;("$"#,##0);-';
  const COLORS = {
    navy: '000000', ink: '000000', muted: '000000', pale: 'FFFFFF', white: 'FFFFFF', line: '000000'
  };

  function safeText(value) {
    const text = String(value == null ? '' : value);
    return /^[=+\-@]/.test(text) ? `'${text}` : text;
  }

  // Keep source values and IDs intact; only relocate category totals.
  // Headings identify groups, while existing subtotals retain their order.
  function traditionalRows(rows) {
    const pending = [];
    const result = [];
    for (const row of rows) {
      while (pending.length && Number(row.level) <= Number(pending[pending.length - 1].level)) result.push(pending.pop());
      if (row.row_type === 'section') {
        pending.push({ ...row, label: /^Total\b/i.test(row.label) ? row.label : `Total ${row.label}` });
      } else {
        result.push(row.row_type === 'heading' ? { ...row, values: {} } : row);
      }
    }
    while (pending.length) result.push(pending.pop());
    return result;
  }

  function monthlyReconStatus(metadata) {
    const verified = metadata && metadata.basis === 'GP fiscal-period module closure';
    const status = verified && ['completed', 'open', 'mixed', 'unknown'].includes(metadata.status)
      && (metadata.status !== 'completed' || metadata.completed === true) ? metadata.status : 'unknown';
    const explanations = {
      completed: 'Completed — GP fiscal-period modules closed.',
      open: 'Open — GP fiscal-period modules remain open.',
      mixed: 'Mixed — GP module or origin closure evidence has differing states.',
      unknown: 'Unknown — GP closure evidence unavailable or unverified.'
    };
    return { status, completed: status === 'completed', explanation: explanations[status] };
  }

  function statementSpec(report, type, month) {
    const year = Number(report.meta.fiscal_year);
    const prior = Number(report.comparison && report.comparison.fiscal_year) || year - 1;
    if (type === 'income' && report.full_year) {
      const annual=report.full_year;
      return {title:'Income Statement',rows:report.income,subtitle:`Jan–Dec ${year} · ${annual.available}/12 months available · monthly activity, not YTD`,keys:annual.keys,headers:['',...annual.headers]};
    }
    if (type === 'income') {
      return {
        title: 'Income Statement', rows: report.income,
        subtitle: `For the period ended ${month} ${year}`,
        keys: ['current_period', 'current_ytd', 'prior_period', 'prior_ytd'],
        headers: ['', `${month} ${year}`, `YTD ${year}`, `${month} ${prior}`, `YTD ${prior}`]
      };
    }
    return {
      title: 'Balance Sheet', rows: report.balance,
      subtitle: `As of ${month} ${year}`,
      keys: ['current_balance', 'prior_balance'],
      headers: ['', `${month} ${year}`, `${month} ${prior}`]
    };
  }

  function styleStatement(workbook, report, type, month) {
    const spec = statementSpec(report, type, month);
    const sheet = workbook.addWorksheet(spec.title, {
      properties: { defaultRowHeight: 18 },
      pageSetup: {
        paperSize: type==='income'&&report.full_year?8:1, orientation: type==='income'&&report.full_year?'landscape':'portrait', fitToPage: true,
        fitToWidth: 1, fitToHeight: 1,
        margins: { left: 0.35, right: 0.35, top: 0.55, bottom: 0.55, header: 0.2, footer: 0.2 }
      },
      views: [{ state: 'normal' }]
    });
    sheet.headerFooter.oddFooter = '';
    sheet.columns = [{ width: 48 }, ...spec.keys.map(() => ({ width: 18 }))];
    sheet.addRow([safeText(report.meta.company_name)]);
    sheet.addRow([spec.title]);
    sheet.addRow([spec.subtitle]);
    sheet.addRow([report.scope_note || 'Summary of All Units']);
    if (report.scope_note) { sheet.getRow(4).height = 44; sheet.getCell('A4').alignment = { wrapText: true, vertical: 'middle' }; }
    const recon = monthlyReconStatus(report.monthly_recon);
    sheet.addRow([type==='income'&&report.full_year ? (report.full_year.available===12?'All 12 months available; availability does not establish closure.':`Incomplete year — unavailable months: ${report.full_year.missing.join(', ')}. Year totals are blank.`) : `${recon.completed ? '☑' : '☐'} Monthly recon completed · ${month} ${report.meta.fiscal_year}`]);
    sheet.mergeCells(5, 1, 5, spec.headers.length);
    sheet.getCell('A5').alignment = { horizontal: 'right', vertical: 'middle', wrapText: true };
    sheet.getCell('A5').font = { name: 'Arial', size: 8, color: { argb: COLORS.muted } };
    sheet.addRow(spec.headers);
    sheet.mergeCells(1, 1, 1, spec.headers.length);
    sheet.mergeCells(2, 1, 2, spec.headers.length);
    sheet.mergeCells(3, 1, 3, spec.headers.length);
    sheet.mergeCells(4, 1, 4, spec.headers.length);

    sheet.getRow(1).height = 23;
    sheet.getRow(2).height = 20;
    sheet.getRow(5).height = 18;
    sheet.getCell('A1').font = { name: 'Arial', size: 11, bold: true, color: { argb: COLORS.ink } };
    sheet.getCell('A2').font = { name: 'Arial', size: 10, bold: true, color: { argb: COLORS.navy } };
    for (const address of ['A3', 'A4']) {
      sheet.getCell(address).font = { name: 'Arial', size: 9, color: { argb: COLORS.muted } };
    }
    for(const address of ['A1','A2','A3','A4'])sheet.getCell(address).alignment={horizontal:'center',vertical:'middle',wrapText:true};
    const header = sheet.getRow(6);
    header.height = 30;
    header.eachCell(cell => {
      cell.font = { name: 'Arial', size: 9, bold: false, color: { argb: COLORS.ink } };
      cell.fill = { type: 'pattern', pattern: 'none' };
      cell.alignment = { vertical: 'middle', horizontal: cell.col === 1 ? 'left' : 'center', wrapText: true };
    });

    const rowNumbers = {};
    for (const source of traditionalRows(spec.rows)) {
      const level = Math.max(0, Math.min(2, Number(source.level) || 0));
      const name = `${'  '.repeat(level)}${source.label || ''}`;
      const values = spec.keys.map(key => {
        const value = source.values && source.values[key];
        return value == null ? null : Number(value);
      });
      const row = sheet.addRow([safeText(name), ...values]);
      rowNumbers[source.id] = row.number;
      row.height = source.row_type === 'heading' ? 13 : 11;
      row.eachCell({ includeEmpty: true }, (cell, col) => {
        cell.font = { name: 'Arial', size: 9, bold: false, color: { argb: COLORS.ink } };
        cell.alignment = { vertical: 'middle', horizontal: col === 1 ? 'left' : 'right' };
        if (col > 1) cell.numFmt = CURRENCY_FORMAT;
        if (source.row_type === 'heading') cell.fill = { type: 'pattern', pattern: 'none' };
        if (source.row_type === 'section' && col > 1) cell.border = { top: { style: 'thin', color: { argb: COLORS.line } } };
        if (source.row_type === 'subtotal' && col > 1) {
          cell.border = { top: { style: 'thin', color: { argb: COLORS.line } }, bottom: { style: 'double', color: { argb: COLORS.line } } };
        }
      });
    }
    // Grouped financial statements must not be filtered or sorted: controls obscure period labels and can detach totals from their accounts.
    sheet.pageSetup.printTitlesRow = '1:6';
    sheet.pageSetup.fitToHeight = 1;
    sheet.pageSetup.printArea = `A1:${sheet.getColumn(spec.headers.length).letter}${sheet.rowCount}`;
    return { sheet, rowNumbers };
  }

  function buildFinancialWorkbook(report, labels) {
    if (!ExcelJS || !ExcelJS.Workbook) throw new Error('ExcelJS is unavailable.');
    const month = labels && labels.month ? safeText(labels.month) : `Period ${report.meta.fiscal_period}`;
    const workbook = new ExcelJS.Workbook();
    workbook.creator = '360 Solutions LLC';
    workbook.company = safeText(report.meta.company_name);
    workbook.title = `${safeText(report.meta.company_name)} Financial Statements`;
    workbook.subject = 'Comparative lender financial statements';
    workbook.created = new Date(0);
    workbook.modified = new Date(0);
    workbook.calcProperties.fullCalcOnLoad = true;
    workbook.calcProperties.forceFullCalc = true;
    styleStatement(workbook, report, 'income', month);
    const balance = styleStatement(workbook, report, 'balance', month);
    const detail = workbook.addWorksheet('Account Detail', { views: [{ state: 'normal' }] });
    detail.columns = [{width:24},{width:20},{width:18},{width:46}, ...Array.from({length:4},()=>({width:19}))];
    detail.addRow([safeText(report.meta.company_name)]);
    detail.addRow(['Raw GP debit/credit, not statement display signs. Current and prior-year account detail.']);
    detail.addRow(['Statement','Comparison','Account','Description','Period debit','Period credit','YTD debit','YTD credit']);
    for (const [type, rows] of [['Income',report.income],['Balance',report.balance]]) {
      for (const comparison of ['Current','Prior year']) {
        const seen = new Set();
        for (const row of rows || []) for (const raw of (comparison==='Current'?row.detail:row.prior_detail)||[]) {
          if(seen.has(raw.account_number)) continue;
          seen.add(raw.account_number);
          detail.addRow([type,comparison,safeText(raw.account_number),safeText(raw.account_description),
            ...['period_debit','period_credit','ytd_debit','ytd_credit'].map(key=>raw[key]==null?null:Number(raw[key]))]);
        }
      }
    }
    detail.getRow(3).font = { bold: true };
    detail.autoFilter = { from:'A3',to:`H${Math.max(3,detail.rowCount)}` };
    for(let column=5;column<=8;column++) detail.getColumn(column).numFmt = CURRENCY_FORMAT;
    detail.pageSetup = { orientation:'landscape',paperSize:1,fitToPage:true,fitToWidth:1,fitToHeight:0,printTitlesRow:'1:3' };
    const controls = workbook.addWorksheet('Controls', { state: 'hidden' });
    controls.state = 'hidden';
    controls.addRow(['Control', 'Variance']);
    const assets = balance.rowNumbers.total_assets;
    const liabilitiesEquity = balance.rowNumbers.total_liabilities_and_equity;
    controls.addRow([report.meta.branch_code ? 'Unallocated branch difference — no balancing plug' : 'Current Assets = Liabilities & Equity', { formula: `'Balance Sheet'!B${assets}-'Balance Sheet'!B${liabilitiesEquity}` }]);
    controls.addRow(['Prior Assets = Liabilities & Equity', { formula: `'Balance Sheet'!C${assets}-'Balance Sheet'!C${liabilitiesEquity}` }]);
    controls.getColumn(2).numFmt = CURRENCY_FORMAT;
    return workbook;
  }

  return { buildFinancialWorkbook, traditionalRows, monthlyReconStatus, CURRENCY_FORMAT };
}));
