import type { SourceBlock } from './worksheet';

const documentTypes =
  /中小企业声明函|残疾人福利性单位声明函|政府采购投标及履约承诺函|履约承诺函|法定代表人授权书|授权委托书|营业执照|验收报告|验收证明|中标通知书|合同关键页|合同首页|签章页|分项报价表|投标函|社保证明|资质证书|检测报告|审计报告|报价一览表|[a-z]{2,}[ -]?\d{2,}(?:[-.:]\d+)?/gi;
const common = new Set([
  '投标',
  '供应',
  '应商',
  '提供',
  '按照',
  '根据',
  '标人',
  '标文',
  '文件',
  '要求',
  '采购',
  '项目',
  '相关',
  '材料',
  '必须',
  '评分',
  '证明',
  '提交',
  '内容',
  '响应',
  '得分',
  '方案',
  '部分',
]);
const clean = (s: string) => s.toLowerCase().replace(/\s+/g, '');

export function rankEvidence(clue: string, blocks: SourceBlock[]): number[] {
  if (!clue || !blocks.length) return [];
  const text = clean(clue);
  const phrases = new Set(Array.from(text.matchAll(documentTypes), (m) => clean(m[0])));
  const grams = new Set<string>();
  for (const [word] of text.matchAll(/[\p{Script=Han}]{2,}|[a-z][a-z0-9_-]{2,}/gu)) {
    if (/^[a-z]/.test(word)) grams.add(word);
    else
      for (let i = 0; i < word.length - 1; i++) {
        const term = word.slice(i, i + 2);
        if (!common.has(term)) grams.add(term);
      }
    if (grams.size >= 64) break;
  }
  const terms = [...new Set([...phrases, ...grams])].slice(0, 80);
  const counts = new Map<string, number>();
  const matches = blocks.map((b) => {
    if (b.method === 'manual') return [];
    const body = clean(b.text);
    const found = terms.filter((t) => body.includes(t));
    for (const t of found) counts.set(t, (counts.get(t) || 0) + 1);
    return found;
  });
  return matches
    .flatMap((found, index) => {
      const specific = found.some((t) => phrases.has(t));
      if (!specific && found.length < 3) return [];
      const score = found.reduce(
        (sum, t) => sum + (phrases.has(t) ? 5 : 1) * Math.log1p(blocks.length / (counts.get(t) || 1)),
        0,
      );
      return [{ index, score }];
    })
    .sort((a, b) => b.score - a.score || a.index - b.index)
    .slice(0, 5)
    .map((r) => r.index);
}
