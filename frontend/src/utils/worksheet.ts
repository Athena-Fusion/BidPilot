export interface SourceBlock {
  location: string;
  text: string;
  cells?: string[];
  heading?: boolean;
  page?: number;
  grid?: number[];
  row_in_table?: number;
  method?: string;
  confidence?: number;
  supplement?: number;
  volume?: number;
  volume_name?: string;
  scored?: {
    item: string;
    score: number;
    unit: string;
    description: string;
    location: string;
    category: boolean;
    continuations: number[];
  };
  score_continuation?: boolean;
  starred?: { text: string; continuations: number[] };
}

export const statuses = ['待核验', '核验中', '需补材料', '已核验'] as const;
export type Status = (typeof statuses)[number];

export type Evidence = { revision: number; block: number };
export interface BidDocument {
  revision: number;
  filename: string;
  blocks: SourceBlock[];
}
export type Role = 'owner' | 'editor' | 'viewer';

export interface Review {
  evidence?: Evidence[];
  superseded_by?: number | null;
  source_revision?: number;
  exemption?: string;
  owner: string;
  status: Status;
  note: string;
  scoring: string | null;
  rejection: string | null;
  materials: string | null;
  version: number;
}

export const emptyReview: Review = {
  owner: '',
  status: '待核验',
  note: '',
  scoring: null,
  rejection: null,
  materials: null,
  version: 0,
};

// Reapply only fields that changed in this draft, using the latest saved version.
export function reconcileReview(base: Review, draft: Review, latest: Review) {
  const result = { ...latest };
  const overlapping = [];
  const labels = {
    owner: '负责人', status: '核验状态', note: '核验备注', scoring: '评分点及分值',
    rejection: '废标条件', materials: '所需材料', evidence: '成稿佐证',
    exemption: '免附佐证理由', superseded_by: '替代补遗',
  };
  for (const key of Object.keys(labels) as (keyof typeof labels)[]) {
    const fallback = key === 'evidence' ? [] : key === 'exemption' ? '' : null;
    const before = JSON.stringify(base[key] ?? fallback);
    const mine = JSON.stringify(draft[key] ?? fallback);
    const theirs = JSON.stringify(latest[key] ?? fallback);
    if (mine === before) continue;
    if (theirs !== before && theirs !== mine) {
      overlapping.push({ key, label: labels[key], mine: draft[key], theirs: latest[key] });
    }
    Object.assign(result, { [key]: draft[key] });
  }
  return { result, overlapping };
}

export interface ImportJob {
  id: string;
  kind: 'documents' | 'supplements';
  state: 'queued' | 'running' | 'failed' | 'done';
  total: number;
  progress: number;
  message: string;
  created: string;
}

export interface Worksheet {
  imports?: ImportJob[];
  id: string;
  title: string;
  tender_id: string;
  filename: string;
  blocks: SourceBlock[];
  originalText?: string;
  role?: Role;
  supplements?: { revision: number; filename: string; start_block: number }[];
  members?: { name: string; role: Role }[];
  documents?: { revision: number; filename: string; block_count: number }[];
  reviews: Record<number, Review>;
}

export interface Clause {
  id: number;
  check?: 'qualification' | 'conformity';
  section: string;
  title: string;
  scoring: string;
  rejectionSource?: number;
  continuations?: number[];
  rejection: string;
  materials: string;
}

const scoreHeader = /^(分值|满分|分数|得分|标准分|最高分)(?:[（(]分[）)])?$/;
const weightHeader = /^权重(?:[（(]?[％%][）)]?)?$/;
const titleHeader =
  /^(?:评分项(?:目)?|评分因素|评审因素|评分内容|评审项目|评审内容|评分指标|评分点|条款名称)$/;
const criteriaHeader = /^(?:评分标准|评分细则|评审标准|评分准则|得分规则|评分办法|评分说明)$/;
const materialHeader = /^(?:所需材料|证明材料|材料要求|佐证材料|提交材料)$/;
const rejectHeader = /^(?:废标条件|否决条件|无效情形)$/;
const rejectWord =
  /废标|无效(?:投标|响应|标)|(?:投标|响应)(?:文件)?(?:将|为|将被视为|视为|作|按|属于|被认定为)?无效|否决(?:其)?投标|投标被否决|不予受理|取消投标资格/;
const rejectHeading = /废标|无效投标|投标无效|否决投标|无效响应|否决条件/;
const negative =
  /(?:不作为|不构成|视为不|不视为|不会导致|不得作为|不属于|不作|不予)[^，。；]{0,10}(?:废标|无效|否决)/;
const materialWord =
  /证明|证书|执照|凭证|复印件|扫描件|原件|材料|承诺函|授权书|声明函|报告|记录表|报价表|报价一览表|清单|合同关键页|验收单|中标通知书|响应文件|操作手册|培训教材/;

function evidence(text: string): string {
  // Retain alternatives and modifiers such as “或” and “加盖公章”.
  const clauses = text.split(/[；;。\n]/).filter((part) => materialWord.test(part));
  if (clauses.length) return clauses.map((clause) => clause.trim()).join('；');
  const certificate = text.match(/(?:CMMI|ISO)[^，。（）\n]{0,60}(?:认证|资质)/i);
  return certificate ? `建议核验：${certificate[0]}的有效凭据（原文未指定材料形式）` : '';
}

const numberedRequirement = /^(?:[（(]\d+[）)]|\d{1,3}[.．、](?!\d))\s*/;
const printedPage = /^(?:[—–-]\s*\d+\s*[—–-]|第\s*\d+\s*页(?:\s*共\s*\d+\s*页)?)$/;
const qualificationHeading =
  /^(?:[一二三四五六七八九十]+[、.．])?(?:申请人|供应商|投标人)?的?资格(?:要求|条件)[：:]?$/;

function printedLabel(text: string) {
  const pairs = text.match(/(.)\1/g)?.length || 0;
  return pairs >= 2 && pairs * 2 >= text.length * 0.8 ? text.replace(/(.)\1/g, '$1') : text;
}

// Keep physical source IDs for audit links while treating wrapped numbered requirements as a single task.
function* sourceRows(blocks: SourceBlock[], reviews: Worksheet['reviews']) {
  let check: Clause['check'];
  let table = false;
  let scope: number | undefined;
  const included = new Set<number>();
  for (const [id, block] of blocks.entries()) {
    const text = block.text.trim();
    if (scope !== block.supplement) check = undefined;
    scope = block.supplement;
    if (included.has(id)) {
      if (reviews[id]) yield { id, block, check: undefined, continuations: undefined };
      continue;
    }
    if (block.starred?.continuations.length) {
      const { text, continuations } = block.starred;
      for (const source of continuations) included.add(source);
      yield { id, block: { ...block, text }, check, continuations };
      continue;
    }
    if (!block.cells && /^(?:投标文件)?(?:资格性|符合性)审查表[：:]?$/.test(text)) {
      check = text.includes('资格性') ? 'qualification' : 'conformity';
      table = true;
      if (!reviews[id]) continue;
    } else if (!block.cells && qualificationHeading.test(printedLabel(text.replace(/\s/g, '')))) {
      check = 'qualification';
      table = false;
      if (!reviews[id]) continue;
    }
    if (check && table && block.cells) {
      const fields = block.cells.map((s) => s.trim()).filter(Boolean);
      if (/^\d+$/.test(fields[0]) && fields.length > 1) {
        yield { id, block, check, continuations: undefined };
        continue;
      }
      if (fields.includes('序号') && !reviews[id]) continue;
    }
    if (check && !table && !block.cells && numberedRequirement.test(text)) {
      const continuations: number[] = [];
      let joined = text;
      for (let j = id + 1; block.page && j < blocks.length; j++) {
        const next = blocks[j];
        const line = next.text.trim();
        if (
          next.supplement !== scope ||
          next.cells ||
          next.heading ||
          !next.page ||
          next.method !== block.method
        )
          break;
        if (printedPage.test(line)) continue;
        if (
          numberedRequirement.test(line) ||
          /^(?:注[：:]|说明[：:]|第[一二三四五六七八九十]+[章节]|[一二三四五六七八九十]+[、.．])/.test(
            printedLabel(line),
          )
        )
          break;
        if (/[。；;]$/.test(joined)) break;
        joined += /[a-z0-9]$/i.test(joined) && /^[a-z0-9]/i.test(line) ? ' ' + line : line;
        continuations.push(j);
        included.add(j);
      }
      yield { id, block: { ...block, text: joined }, check, continuations };
      continue;
    }
    if (printedPage.test(text) && !reviews[id]) continue;
    check = undefined;
    yield { id, block, check, continuations: undefined };
  }
}

export function compileClauses(blocks: SourceBlock[], reviews: Worksheet['reviews'] = {}): Clause[] {
  const rows: Clause[] = [];
  let chapter = '';
  let heading = '';
  let rejecting = false;
  let headers: string[] = [];
  let document = 0;
  let tableContext: { page: number; grid: string; headers: string[]; last?: Clause } | undefined;
  for (const { id, block, check, continuations } of sourceRows(blocks, reviews)) {
    if ((block.supplement || 0) !== document) {
      document = block.supplement || 0;
      chapter = '';
      heading = '';
      rejecting = false;
      headers = [];
      tableContext = undefined;
    }
    const text = block.text.trim();
    if (block.score_continuation && !reviews[id]) continue;
    if (block.scored) {
      const { item, score, unit, description, category, continuations } = block.scored;
      const scoring = [unit === '%' ? score + '% 权重' : score + ' 分', description]
        .filter(Boolean)
        .join(' · ');
      rows.push({
        id,
        section: category ? '评分分类' : '评分细则',
        title: item,
        scoring,
        rejection: description
          .split(/[；;。]/)
          .filter((s) => rejectWord.test(s) && !negative.test(s))
          .join('；'),
        materials: evidence(description),
        continuations,
      });
      tableContext = undefined;
      continue;
    }
    const rawCells =
      block.cells ??
      (text.includes('|')
        ? text
            .replace(/^\||\|$/g, '')
            .split('|')
            .map((s) => s.trim())
        : text.includes('\t')
          ? text.split('\t').map((s) => s.trim())
          : []);
    const cells = rawCells.map((cell) =>
      cell.replace(/(?<=[\p{Script=Han}\d])\s*\n\s*(?=[\p{Script=Han}\d])/gu, '').trim(),
    );
    const headerCells = cells.map((c) => c.replace(/\s+/g, ''));
    const grid = block.grid?.join(',');
    const continues = !!(
      grid &&
      tableContext &&
      tableContext.grid === grid &&
      block.page === tableContext.page + 1 &&
      block.row_in_table === 1
    );
    if (block.row_in_table === 1) headers = continues ? tableContext!.headers : [];
    if (cells.length && cells.every((cell) => /^:?-+:?$/.test(cell) || !cell)) continue;
    if (
      headerCells.some(
        (cell) =>
          scoreHeader.test(cell) ||
          weightHeader.test(cell) ||
          criteriaHeader.test(cell) ||
          materialHeader.test(cell) ||
          rejectHeader.test(cell),
      ) &&
      headerCells.some(
        (cell) => titleHeader.test(cell) || /^(条款|事项|项目|要求|名称|序号|内容|招标要求)$/.test(cell),
      )
    ) {
      headers = headerCells;
      if (grid && block.page) tableContext = { grid, page: block.page, headers };
      continue;
    }
    if (!cells.length) headers = [];
    const title = text.replace(/^#{1,6}\s+/, '');
    const isObligation = /必须|不得|应当|须|提供|提交|否则|得\s*\d+分|[：:][^\s]/.test(title);
    const major = /^第[一二三四五六七八九十百\d]+[章节]/.test(title) || /^#{1,2}\s/.test(text);
    const isHeading =
      block.heading ||
      major ||
      /^#{1,6}\s|^\d+(?:\.\d+)+[ \t]+/.test(text) ||
      /^(?:评分标准|技术要求|资格(?:条件|要求)|商务条款|(?:无效投标|废标|否决)(?:情形|条件|条款)|所需材料)[：:]?$/.test(
        text,
      );
    if (!cells.length && isHeading && !isObligation && title.length < 150 && !/[。；]/.test(title)) {
      if (major) chapter = title;
      heading = major ? '' : title;
      rejecting = rejectHeading.test(title);
      continue;
    }
    if (!text || /^[-=_*]{3,}$/.test(text)) continue;
    if (rejectWord.test(text) && /[：:]$/.test(text) && !negative.test(text)) {
      rejecting = true;
      continue;
    }
    const section = [chapter, heading].filter(Boolean).join(' / ');
    const content = text.replace(/^\s*(?:[-*]\s+|\d+[.、)]\s*)/, '');
    const field = (pattern: RegExp) => {
      const index = headers.findIndex((header) => pattern.test(header));
      return index >= 0 ? cells[index] || '' : '';
    };
    // Government procurement templates often put the full score directly in the factor name.
    const embeddedAt = cells.findIndex(
      (cell, i) =>
        (i < cells.length - 1 || !criteriaHeader.test(headers[i] || '')) &&
        /^.{1,80}?[（(]\s*\d+(?:\.\d+)?\s*分\s*[）)][\s）)。.]{0,4}$/s.test(cell),
    );
    const embedded =
      embeddedAt < 0 ? null : cells[embeddedAt].match(/^(.{1,80}?)[（(]\s*(\d+(?:\.\d+)?)\s*分\s*[）)]/s);
    const weight = field(weightHeader);
    const weightIndex = headers.findIndex((h) => weightHeader.test(h));
    const categoryWeight =
      weightIndex >= 0 &&
      cells.length >= 5 &&
      !/^\d+(?:\.\d+)?$/.test(weight) &&
      /^\d+(?:\.\d+)?$/.test(cells[cells.length - 1]) &&
      !/^\d+$/.test(cells[1])
        ? cells[cells.length - 1]
        : '';
    const score = field(scoreHeader) || embedded?.[2] || '';
    const criteria = embedded
      ? cells
          .slice(embeddedAt + 1)
          .filter(Boolean)
          .join('；')
      : field(criteriaHeader);
    const name = (categoryWeight ? cells[1] : embedded?.[1].trim() || field(titleHeader)).replace(/\n/g, '');
    const point = categoryWeight
      ? categoryWeight + '% 权重'
      : /^\d+(?:\.\d+)?$/.test(weight)
        ? weight + '% 权重'
        : /^\d+(?:\.\d+)?\s*分?$/.test(score)
          ? score.replace(/\s*分?$/, '') + ' 分'
          : score;
    const scoring =
      [point, categoryWeight ? '' : criteria].filter(Boolean).join(' · ') ||
      (/\d+(?:\.\d+)?\s*分(?!钟|贝|米|项)|(?:计|满|最高|分值|加)分?[：:\s]*\d+(?:\.\d+)?\s*分|价格得分|评分点|评分项/.test(
        content,
      ) || /评分标准|评分办法/.test(section)
        ? content
        : '');
    const statements = (cells.length ? cells.join('；') : content)
      .split(/[；;。]/)
      .map((s) => s.trim())
      .filter(Boolean);
    const rejected = statements.filter((s) => rejectWord.test(s) && !negative.test(s));
    const rejection =
      field(rejectHeader) || (rejecting && !negative.test(content) ? content : rejected.join('；'));
    const materials = field(materialHeader) || evidence(cells.length ? cells.join('；') : content);
    const previous = tableContext?.last;
    if (continues && previous && previous.scoring && !point && criteria && !cells.slice(0, 2).some(Boolean)) {
      previous.continuations = [...(previous.continuations || []), id];
      previous.scoring += '\n' + criteria;
      if (name) previous.title += name;
      if (materials) previous.materials = [previous.materials, materials].filter(Boolean).join('；');
      if (rejection) previous.rejection = [previous.rejection, rejection].filter(Boolean).join('；');
      tableContext = { grid: grid!, page: block.page!, headers, last: previous };
      continue;
    }
    const checkName = check && cells.length ? cells.filter((s) => s && !/^\d+$/.test(s)).join('；') : '';
    const sourceSection =
      check === 'qualification'
        ? cells.length
          ? '资格性审查表'
          : '资格要求'
        : check === 'conformity'
          ? '符合性审查表'
          : section;
    const row = {
      id,
      section: sourceSection,
      title: checkName || name || content,
      scoring,
      rejection,
      materials,
      check,
      continuations,
    };
    rows.push(row);
    if (grid && block.page) tableContext = { grid, page: block.page, headers, last: row };
  }
  const starRules = new Map<number, Clause>();
  for (const row of rows) {
    const doc = blocks[row.id].supplement || 0;
    if (
      !starRules.has(doc) &&
      row.rejection &&
      /(?:带|标有|标注|加注|标记)?[“"‘]?★[”"’]?(?:号|标记|条款|项)/.test(row.rejection) &&
      /未响应|不响应|不满足|未满足|负偏离/.test(row.rejection)
    )
      starRules.set(doc, row);
  }
  for (const row of rows) {
    const rule = starRules.get(blocks[row.id].supplement || 0);
    if (!row.rejection && rule && /★/.test(row.title)) {
      row.rejection = rule.rejection + '（' + blocks[rule.id].location + '）';
      row.rejectionSource = rule.id;
    }
  }
  // Older versions exposed headings and continuation lines individually. Always retain saved decisions.
  const visible = new Set(rows.map((row) => row.id));
  for (const key of Object.keys(reviews)) {
    const id = Number(key);
    if (blocks[id] && !visible.has(id))
      rows.push({ id, section: '', title: blocks[id].text, scoring: '', materials: '', rejection: '' });
  }
  rows.sort((a, b) => a.id - b.id);
  return rows;
}

export function reviewed(row: Clause, review: Review) {
  return {
    scoring: review.scoring ?? row.scoring,
    rejection: review.rejection ?? row.rejection,
    materials: review.materials ?? row.materials,
  };
}
