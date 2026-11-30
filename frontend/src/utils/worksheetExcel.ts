import ExcelJS from 'exceljs';
import { emptyReview, reviewed, statuses, type Worksheet, type Clause, type BidDocument } from './worksheet';
import { downloadBlob } from '../api/worksheets';

const dark = 'FF20354B';
const blue = 'FF285B85';

function header(row: ExcelJS.Row) {
  row.height = 26;
  row.eachCell((cell) => {
    cell.font = { bold: true, color: { argb: 'FFFFFFFF' } };
    cell.fill = { type: 'pattern', pattern: 'solid', fgColor: { argb: dark } };
    cell.alignment = { vertical: 'middle' };
  });
}

// Text is always written as data. Only the application-generated source links are formulas.
function pieces(value: string): string[] {
  return value.match(/[\s\S]{1,16000}/gu) || [''];
}

function sourceLink(tab: string, row: number, label: string) {
  return { formula: `HYPERLINK("#'${tab}'!A${row}","${label.replace(/"/g, '""')}")`, result: label };
}

function addWrapped(sheet: ExcelJS.Worksheet, values: string[]) {
  const chunks = values.map(pieces);
  const first = sheet.rowCount + 1;
  for (let part = 0; part < Math.max(...chunks.map((c) => c.length)); part++) {
    const row = sheet.addRow(chunks.map((c) => c[part] || null));
    row.alignment = { vertical: 'top', wrapText: true };
    let lines = 1;
    row.eachCell((cell, index) => {
      const width = sheet.getColumn(index).width || 14;
      const count = String(cell.value)
        .split('\n')
        .reduce((n, line) => n + Math.max(1, Math.ceil((line.length * 2) / width)), 0);
      lines = Math.max(lines, count);
    });
    row.height = Math.min(405, Math.max(28, 15 * lines + 6));
  }
  return first;
}

export async function exportWorksheet(
  project: Worksheet,
  clauses: Clause[],
  documents: BidDocument[] = [],
  filtered = false,
) {
  const book = new ExcelJS.Workbook();
  const sheet = book.addWorksheet('条款响应表', { views: [{ state: 'frozen', xSplit: 2, ySplit: 3 }] });
  const source = book.addWorksheet('原文', { views: [{ state: 'frozen', ySplit: 2 }] });
  const bid = project.role
    ? book.addWorksheet('成稿佐证', { views: [{ state: 'frozen', ySplit: 1 }] })
    : null;
  if (bid) {
    [10, 32, 24, 34, 27, 95].forEach((w, i) => {
      bid.getColumn(i + 1).width = w;
    });
    header(bid.addRow(['条款序号', '条款', '成稿版本', '成稿文件', '证据位置', '成稿原文']));
  }
  const widths = [9, 32, 32, 46, 42, 44, 14, 14, 36, 25, ...(bid ? [36, 38, 34, 32] : [])];
  widths.forEach((width, i) => {
    sheet.getColumn(i + 1).width = width;
  });
  sheet.mergeCells(bid ? 'A1:N1' : 'A1:J1');
  sheet.getCell('A1').value = project.title + (filtered ? ' · 条款响应表（当前筛选）' : ' · 条款响应表');
  sheet.getCell('A1').font = { bold: true, size: 16, color: { argb: dark } };
  sheet.getRow(1).height = 33;
  sheet.mergeCells(bid ? 'A2:N2' : 'A2:J2');
  sheet.getCell('A2').value =
    project.filename +
    '　·　' +
    clauses.length +
    ' 条　·　已核验 ' +
    clauses.filter((row) => project.reviews[row.id]?.status === '已核验').length +
    ' 条　·　空栏表示尚未提取或补录该项依据。';
  sheet.getRow(2).height = 24;
  header(
    sheet.addRow([
      '序号',
      '条款 / 事项',
      '章节',
      '评分点及分值',
      '废标条件',
      '所需材料',
      '负责人',
      '核验状态',
      '核验备注',
      '定位原文',
      ...(bid ? ['投标成稿佐证', '无需成稿佐证的理由', '替代补遗位置', '接续原文位置'] : []),
    ]),
  );
  source.getColumn(1).width = 27;
  source.getColumn(2).width = 110;
  source.mergeCells('A1:B1');
  source.getCell('A1').value = project.filename;
  source.getCell('A1').font = { bold: true, size: 14, color: { argb: dark } };
  source.getRow(1).height = 28;
  header(source.addRow(['原文位置', '招标文件原文']));
  const locations = project.blocks.map((block) => addWrapped(source, [block.location, block.text]));
  clauses.forEach((row, i) => {
    const review = project.reviews[row.id] || emptyReview;
    const values = reviewed(row, review);
    const position = project.blocks[row.id].location;
    const references = (review.evidence || []).map((ref) => {
      const doc = documents.find((d) => d.revision === ref.revision);
      const block = doc?.blocks[ref.block];
      if (!doc || !block) throw new Error('成稿佐证未完整读取，请重新导出。');
      return { doc, block, label: 'V' + ref.revision + ' · ' + block.location };
    });
    const firstEvidence = bid ? bid.rowCount + 1 : 0;
    if (bid)
      for (const { doc, block } of references) {
        const version =
          'V' + doc.revision + (doc.revision === project.documents?.[0]?.revision ? '（当前）' : '（旧版）');
        addWrapped(bid, [
          String(i + 1),
          row.title,
          version,
          block.volume_name || doc.filename,
          block.location,
          block.text,
        ]);
      }
    const at = addWrapped(sheet, [
      String(i + 1),
      row.title,
      row.section,
      values.scoring,
      values.rejection,
      values.materials,
      review.owner,
      review.status,
      review.note,
      position,
      ...(bid
        ? [
            references.map((r) => r.label).join('\n'),
            review.exemption || '',
            review.superseded_by != null ? project.blocks[review.superseded_by].location : '',
            (row.continuations || []).map((id) => project.blocks[id].location).join('\n'),
          ]
        : []),
    ]);
    sheet.getCell(at, 1).value = i + 1;
    const link = sheet.getCell(at, 10);
    // The label and row number come from format-specific locators, never from user-entered text.
    link.value = sourceLink('原文', locations[row.id], position);
    link.font = { underline: true, color: { argb: blue } };
    if (bid && review.superseded_by != null) {
      const index = review.superseded_by;
      const label = project.blocks[index].location;
      sheet.getCell(at, 13).value = sourceLink('原文', locations[index], label);
      sheet.getCell(at, 13).font = { underline: true, color: { argb: blue } };
    }
    if (bid && references.length) {
      const cell = sheet.getCell(at, 11);
      const label = references.length + ' 处 · ' + references[0].label;
      cell.value = sourceLink('成稿佐证', firstEvidence, label);
      cell.font = { underline: true, color: { argb: blue } };
    }
    sheet.getCell(at, 8).dataValidation = {
      type: 'list',
      allowBlank: false,
      formulae: ['"' + statuses.join(',') + '"'],
    };
  });
  sheet.autoFilter = { from: 'A3', to: { row: sheet.rowCount, column: widths.length } };
  const bytes = await book.xlsx.writeBuffer();
  downloadBlob(
    new Blob([bytes], { type: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet' }),
    project.title + (filtered ? '-条款响应表（筛选）.xlsx' : '-条款响应表.xlsx'),
  );
}
