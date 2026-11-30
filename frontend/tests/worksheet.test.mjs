import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { compileClauses, emptyReview, reconcileReview, reviewed } from '../src/utils/worksheet.ts';

test('多人核验保留独立改动，同一栏的两个版本可以对照', () => {
  const latest = { ...emptyReview, version: 4, owner: '李', note: '需补签章', evidence: [{ revision: 2, block: 0 }] };
  const mine = { ...emptyReview, note: '已补合同', evidence: [], exemption: '' };
  const { result, overlapping } = reconcileReview(emptyReview, mine, latest);
  assert.deepEqual(result, { ...latest, note: mine.note });
  assert.deepEqual(overlapping, [{ key: 'note', label: '核验备注', mine: mine.note, theirs: latest.note }]);
  assert.deepEqual(reconcileReview(emptyReview, { ...mine, note: latest.note }, latest).overlapping, []);
});

const blocks = (text) =>
  text
    .split('\n')
    .map((text, i) => ({ text, location: `第 ${i + 1} 行` }))
    .filter((b) => b.text.trim());

test('样例中的分值、关联废标依据和证明材料可定位到各自原文', () => {
  const source = blocks(
    readFileSync(
      new URL('../../backend/data/sample_tenders/sample_tender_001_smart_park.md', import.meta.url),
      'utf8',
    ),
  );
  const clauses = compileClauses(source);
  const target = clauses.find((row) => row.title === '★设备接入管理方案');
  assert.match(target.scoring, /^10 分 · 支持不少于200种设备协议/);
  assert.match(source[target.id].text, /★设备接入管理方案/);
  assert.match(source[target.rejectionSource].text, /未响应实质性技术要求/);
  assert.equal(source[target.rejectionSource].location, '第 200 行');
  assert.match(
    clauses.find((r) => r.title.includes('不低于200万元')).materials,
    /合同关键页、中标通知书或验收证明/,
  );
  assert.equal(new Set(clauses.map((r) => r.id)).size, clauses.length);
});

test('相同文本按位置独立，未明示的星号不会自动成为废标条件', () => {
  const rows = compileClauses(
    blocks(
      '## 技术要求\n1. ★支持离线检索\n1. ★支持离线检索\n不作为废标条件。\n响应时限为30分钟。\n架构评分：8分。',
    ),
  );
  assert.equal(rows.length, 5);
  assert.notEqual(rows[0].id, rows[1].id);
  assert.equal(rows[0].rejection, '');
  assert.equal(rows[2].rejection, '');
  assert.equal(rows[3].scoring, '');
  assert.match(rows[4].scoring, /8分/);
});

test('不同列顺序下评分、材料与废标条件仍按表头对应，人工更正可以清空', () => {
  const fields = [
    ['评分项', '所需材料', '废标条件', '分值', '评分标准'],
    ['交付方案', '验收报告或合同', '缺件则投标无效', '7.5', '完整得7.5分'],
  ];
  const row = compileClauses(
    fields.map((cells, i) => ({ cells, text: cells.join(' | '), location: '表 1 第 ' + (i + 1) + ' 行' })),
  )[0];
  assert.deepEqual(reviewed(row, emptyReview), {
    scoring: '7.5 分 · 完整得7.5分',
    rejection: '缺件则投标无效',
    materials: '验收报告或合同',
  });
  assert.deepEqual(reviewed(row, { ...emptyReview, rejection: '', materials: '补充原件' }), {
    scoring: row.scoring,
    rejection: '',
    materials: '补充原件',
  });
});

test('跨页评分表保留权重、续页材料与补遗的独立范围', () => {
  const block = (page, row, cells) => ({
    page,
    row_in_table: row,
    grid: [0, 2, 4, 6, 8],
    cells,
    text: cells.join(' | '),
    location: '第 ' + page + ' 页 第 ' + row + ' 行',
  });
  const rows = compileClauses([
    block(5, 1, ['', '序号', '评审因\n素', '权重\n(%)', '评分准则']),
    block(5, 2, ['', '1', '业绩', '20', '一个案例得10分。须提供证明材料。']),
    { text: '-5-', location: '第 5 页末' },
    block(6, 1, ['', '', '', '', '须同时提供验收报告。']),
    block(6, 2, ['', '2', '实施方案', '15', '按团队资质（60 分）等标准计分。']),
    { text: '补遗项目★适配要求', location: '补遗第1行', supplement: 1 },
  ]);
  assert.equal(rows[0].title, '业绩');
  assert.match(rows[0].scoring, /^20% 权重/);
  assert.deepEqual(rows[0].continuations, [3]);
  assert.match(rows[0].materials, /验收报告/);
  assert.deepEqual(
    rows.map((r) => r.id),
    [1, 4, 5],
  );
  assert.equal(rows[1].title, '实施方案');
  assert.match(rows[1].scoring, /^15% 权重/);
  assert.equal(rows[2].rejection, '');
});

test('资格要求按编号合并折行，保留历史批注、页码和后续独立的符合性检查', () => {
  const source = blocks(
    '申请人的资格要求：\n1.提供营业执\n— 13 —\n照或事业单位法人证书；\n2.须提交承诺函。\n注：查询方式\n符合性审查表',
  );
  source.forEach((b, i) => {
    b.page = i < 3 ? 13 : 14;
  });
  source.push(
    { cells: ['序号', '内容'], text: '序号：内容', location: '表 1 第 1 行' },
    { cells: ['1', '不得拆包投标'], text: '1：不得拆包投标', location: '表 1 第 2 行' },
  );
  const rows = compileClauses(source, { 3: { ...emptyReview, note: '旧版已标注', version: 1 } });
  assert.deepEqual(
    rows.filter((r) => r.check === 'qualification').map((r) => r.title),
    ['提供营业执照或事业单位法人证书；', '须提交承诺函。'],
  );
  assert.deepEqual(rows.find((r) => r.id === 1).continuations, [3]);
  assert.ok(rows.some((r) => r.id === 3 && !r.check));
  assert.equal(rows.filter((r) => r.check === 'conformity')[0].title, '不得拆包投标');
});

test('搜索优先显示材料原文且不会自动核验', async () => {
  const { rankEvidence } = await import('../src/utils/evidenceRank.ts');
  const source = blocks('采购项目说明\n中标通知书：项目甲\n验收报告：合同履约结果\n人员培训安排');
  assert.deepEqual(rankEvidence('须提供验收报告', source), [2]);
  assert.deepEqual(rankEvidence('ISO 27001 认证', source), []);
});
