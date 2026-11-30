import assert from 'node:assert/strict';
import { mkdtemp, rm } from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import net from 'node:net';
import { spawn, execFileSync } from 'node:child_process';
import { once } from 'node:events';
import { fileURLToPath } from 'node:url';
import { webkit } from 'playwright-core';
import ExcelJS from 'exceljs';

const root = fileURLToPath(new URL('../../../', import.meta.url));
const tmp = await mkdtemp(path.join(os.tmpdir(), 'bidpilot-webkit-'));
const python = process.env.BIDPILOT_TEST_PYTHON || 'python3';
const env = { ...process.env, OUTPUT_DIR: path.join(tmp, 'outputs'), MOCK_MODE: 'true' };
const children = [];
const errors = [];

async function port() {
  const server = net.createServer();
  server.listen(0, '127.0.0.1');
  await once(server, 'listening');
  const n = server.address().port;
  await new Promise((resolve) => server.close(resolve));
  return n;
}
function start(cmd, args, vars = env, cwd = root) {
  const child = spawn(cmd, args, { cwd, env: vars, stdio: ['ignore', 'ignore', 'pipe'] });
  child.stderr.on('data', (b) => {
    if (process.env.DEBUG) process.stderr.write(b);
  });
  children.push(child);
  return child;
}
async function ready(url) {
  for (let i = 0; i < 120; i++) {
    try {
      if ((await fetch(url)).ok) return;
    } catch {}
    if (children.some((c) => c.exitCode !== null)) throw new Error('测试服务提前退出');
    await new Promise((r) => setTimeout(r, 150));
  }
  throw new Error('测试服务启动超时');
}
let browser;
try {
  const apiPort = await port(),
    webPort = await port();
  const api = 'http://127.0.0.1:' + apiPort + '/api',
    base = 'http://127.0.0.1:' + webPort;
  const people = ['项目负责人', '复核同事'];
  const keys = people.map((name) =>
    execFileSync(python, ['-m', 'backend.services.workspace', 'add', name], {
      cwd: root,
      env,
      encoding: 'utf8',
    }).trim(),
  );
  start(python, ['-m', 'uvicorn', 'backend.main:app', '--host', '127.0.0.1', '--port', String(apiPort)]);
  const output = path.join(tmp, 'frontend');
  execFileSync(process.execPath, ['node_modules/vite/bin/vite.js', 'build', '--outDir', output], {
    cwd: path.join(root, 'frontend'),
    env: { ...env, VITE_API_BASE_URL: api },
    stdio: 'pipe',
  });
  start(python, ['-m', 'http.server', String(webPort), '--bind', '127.0.0.1', '--directory', output]);
  await Promise.all([ready(api + '/health'), ready(base)]);
  browser = await webkit.launch({ headless: true });
  const visitor = await browser.newPage({ viewport: { width: 320, height: 640 } });
  visitor.setDefaultTimeout(12000);
  visitor.on('pageerror', (error) => errors.push(error.message));
  await visitor.route('**/sample-tenders', route => route.abort(), { times: 1 });
  await visitor.goto(base);
  await visitor.getByRole('button', { name: '重新读取' }).click();
  await visitor.locator('.home-samples li').first().waitFor();
  const menu = visitor.getByRole('button', { name: '打开导航' });
  await menu.focus();
  await visitor.keyboard.press('Enter');
  await visitor.getByRole('navigation', { name: '工作台导航' }).waitFor();
  await visitor.keyboard.press('Escape');
  assert(await menu.evaluate(el => el === document.activeElement));
  await visitor.keyboard.press('Shift+Tab');
  const skip = visitor.getByRole('link', { name: '跳至主要内容' });
  if (!await skip.evaluate(el => el === document.activeElement)) {
    // With macOS keyboard navigation off, Option+Tab includes links.
    await menu.focus();
    await visitor.keyboard.press('Alt+Shift+Tab');
  }
  assert(await skip.evaluate(el => el === document.activeElement));
  await visitor.keyboard.press('Enter');
  assert.equal(await visitor.evaluate(() => document.activeElement.id), 'main-content');
  await visitor.goto(base + '/#/missing-page');
  await visitor.getByRole('link', { name: '返回工作台' }).click();
  await visitor.getByRole('heading', { name: '投标工作台' }).waitFor();
  await visitor.goto(base + '/#/workspace');
  const keyInput = visitor.getByLabel('成员访问密钥', { exact: true });
  const submitKey = visitor.getByRole('button', { name: '进入工作区' });
  await submitKey.click();
  await visitor.getByRole('alert').filter({ hasText: '请先输入' }).waitFor();
  assert(await keyInput.evaluate(el => el === document.activeElement));
  await keyInput.fill('invalid-member');
  await visitor.getByRole('button', { name: '显示密钥' }).click();
  assert.equal(await keyInput.getAttribute('type'), 'text');
  await visitor.getByRole('button', { name: '隐藏密钥' }).click();
  assert.equal(await keyInput.getAttribute('type'), 'password');
  await keyInput.press('Enter');
  await visitor.getByRole('alert').filter({hasText: '密钥无效'}).waitFor();
  assert.equal(await keyInput.getAttribute('aria-invalid'), 'true');
  let release;
  const hold = new Promise(resolve => { release = resolve; });
  await visitor.route('**/workspace/me', async route => { await hold; await route.abort(); }, {times: 1});
  await keyInput.fill(keys[0]);
  await submitKey.click();
  assert(await visitor.getByRole('button', { name: '正在登录…' }).isDisabled());
  release();
  await visitor.getByRole('alert').filter({hasText: '检查网络后重试'}).waitFor();
  assert.equal(await keyInput.getAttribute('aria-invalid'), 'false');
  await visitor.route('**/worksheets', route => route.abort(), {times: 1});
  await visitor.getByRole('button', { name: '进入工作区' }).click();
  await visitor.getByRole('button', { name: '重新读取项目' }).click();
  await visitor.getByRole('heading', { name: '还没有响应表' }).waitFor();
  await visitor.close();
  async function member(index, width) {
    const ctx = await browser.newContext({ viewport: { width, height: 900 }, acceptDownloads: true });
    const page = await ctx.newPage();
    page.setDefaultTimeout(12000);
    page.on('pageerror', (e) => errors.push(e.message));
    await page.goto(base + '/#/workspace');
    await page.getByLabel('成员访问密钥').fill(keys[index]);
    await page.getByRole('button', { name: '进入工作区' }).click();
    await page.waitForURL('**/#/responses');
    await page.getByRole('heading', { name: '条款响应表', exact: true }).waitFor();
    return page;
  }
  const owner = await member(0, 1366);
  await owner.route('**/tenders/analysis-jobs', route => route.abort(), { times: 1 });
  await owner.goto(base + '/#/analysis');
  await owner.getByRole('button', { name: '重新读取记录' }).click();
  await owner.getByRole('button', { name: '重新读取记录' }).waitFor({state:'hidden'});
  await owner.locator('input[type=file]').setInputFiles({
    name: '标书原件.txt',
    mimeType: 'text/plain',
    buffer: Buffer.from('项目名称：软件投标验收\n须提交合同关键页及验收报告。\n实施计划最高得8分。'),
  });
  await owner.getByText('分析对象：标书原件.txt').waitFor();
  await owner.locator('input[type=file]').setInputFiles({
    name: '错误格式.jpg', mimeType: 'image/jpeg', buffer: Buffer.from('invalid format'),
  });
  await owner.getByRole('alert').filter({ hasText: '仅支持' }).waitFor();
  await owner.getByText('分析对象：标书原件.txt').waitFor();
  await owner.getByRole('button', { name: '开始分析' }).click();
  await owner.getByRole('link', { name: '进入条款响应表' }).waitFor();
  await owner.goto(base + '/#/strategy');
  const material = owner.getByRole('checkbox').first();
  await material.check();
  await owner.reload();
  assert(await material.isChecked());
  await owner.goto(base + '/#/document');
  const word = owner.waitForEvent('download');
  await owner.getByRole('button', { name: '下载可编辑 Word' }).click();
  const wordDownload = await word;
  assert.match(wordDownload.suggestedFilename(), /投标工作稿\.docx$/);
  assert((await wordDownload.path()));
  await owner.goto(base + '/#/responses');
  await owner.getByRole('button', { name: '创建响应表' }).click();
  await owner.getByRole('button', { name: '导出 Excel' }).waitFor();
  const project = owner.url();
  await owner.getByRole('button', { name: /项目成员/ }).click();
  await owner.getByLabel('工作区成员姓名').fill(people[1]);
  await owner.getByRole('button', { name: '保存成员权限' }).click();
  await owner.getByText('复核同事 · 只读', { exact: true }).waitFor();
  const reviewer = await member(1, 390);
  await reviewer.goto(project);
  await reviewer
    .getByRole('button', { name: '导出 Excel' })
    .waitFor()
    .catch(async (err) => {
      throw Error((await reviewer.locator('body').innerText()) + ' ' + err.message);
    });
  await reviewer.getByRole('button', { name: /查看核验 · 须提交合同/ }).click();
  assert.equal(await reviewer.getByLabel('负责人', { exact: true }).isDisabled(), true);
  assert.equal(await reviewer.getByRole('button', { name: '保存核验' }).count(), 0);
  await reviewer.getByRole('button', { name: '关闭', exact: true }).click();
  await owner.getByLabel('成员权限').selectOption('editor');
  await owner.getByRole('button', { name: '保存成员权限' }).click();
  await owner.getByText('复核同事 · 可编辑', { exact: true }).waitFor();
  await reviewer.reload();
  async function upload(page, tab, button, name, text, finished) {
    await page.getByRole('button', { name: tab }).click();
    const chooser = page.waitForEvent('filechooser');
    await page.getByRole('button', { name: button, exact: true }).click();
    const files = (Array.isArray(name) ? name : [name]).map((n, i) => ({
      name: n,
      mimeType: 'text/plain',
      buffer: Buffer.from(Array.isArray(text) ? text[i] : text),
    }));
    await (await chooser).setFiles(files);
    await page.getByText(finished, { exact: true }).waitFor();
  }
  await upload(
    reviewer,
    /^投标成稿$/,
    '上传投标成稿',
    ['合同.txt', '验收.txt'],
    ['合同关键页已盖章。', '项目验收报告原件。'],
    'V1 · 投标成稿（2册）.zip（当前）',
  );
  await reviewer.getByRole('button', { name: /编辑核验 · 须提交合同/ }).click();
  let dialog = reviewer.getByRole('dialog');
  await dialog.getByText('选取当前成稿中的佐证').click();
  await dialog
    .locator('.ws-evidence-item')
    .filter({ hasText: '合同关键页已盖章。' })
    .getByRole('button', { name: '关联此处' })
    .click();
  await dialog
    .locator('.ws-evidence-item')
    .filter({ hasText: '项目验收报告原件。' })
    .getByRole('button', { name: '关联此处' })
    .click();
  const original = reviewer.waitForEvent('download');
  await dialog.getByRole('button', { name: '下载此分册' }).first().click();
  assert.match((await original).suggestedFilename(), /^(?:合同|验收)\.txt$/);
  await dialog.getByLabel('核验状态', { exact: true }).selectOption('已核验');
  await dialog.getByLabel('负责人', { exact: true }).fill(people[1]);
  await dialog.getByLabel('核验备注').fill('=已对照原件');
  await dialog.getByRole('button', { name: '保存核验' }).click();
  await reviewer.getByText('核验记录已保存。').waitFor();
  const completed = reviewer.waitForEvent('download');
  await reviewer.getByRole('button', { name: '导出 Excel' }).click();
  const xlsx = path.join(tmp, '核验表.xlsx');
  await (await completed).saveAs(xlsx);
  const book = new ExcelJS.Workbook();
  await book.xlsx.readFile(xlsx);
  assert.deepEqual(
    book.worksheets.map((s) => s.name),
    ['条款响应表', '原文', '成稿佐证'],
  );
  assert.equal(book.worksheets[2].getCell('D2').value, '合同.txt');
  assert.equal(book.worksheets[2].getCell('D3').value, '验收.txt');
  assert.equal(book.worksheets[2].getCell('F2').value, '合同关键页已盖章。');
  assert.equal(book.worksheets[2].getCell('F3').value, '项目验收报告原件。');
  const record = book.worksheets[0].getRow(5);
  assert.equal(record.getCell(9).value, '=已对照原件');
  assert.match(record.getCell(11).formula, /成稿佐证.*A2/);
  await upload(
    reviewer,
    /^招标补遗/,
    '追加补遗文件',
    '补遗一.txt',
    '验收报告改为签章证明。',
    '补遗 1 · 补遗一.txt',
  );
  await reviewer.getByRole('button', { name: /编辑核验 · 须提交合同/ }).click();
  dialog = reviewer.getByRole('dialog');
  assert.equal(await dialog.getByLabel('核验状态', { exact: true }).inputValue(), '核验中');
  await dialog.getByLabel('替代本条的补遗').selectOption('3');
  await dialog.getByRole('button', { name: '原文定位', exact: true }).click();
  await dialog.getByRole('button', { name: /查看替代本条的补遗/ }).click();
  assert.match(await dialog.locator('.ws-excerpt.active').innerText(), /验收报告改为签章证明/);
  await dialog.getByRole('button', { name: '核验记录', exact: true }).click();
  await dialog.getByLabel('核验状态', { exact: true }).selectOption('已核验');
  await dialog.getByRole('button', { name: '保存核验' }).click();
  await reviewer.getByText('核验记录已保存。').waitFor();
  await reviewer.getByRole('button', { name: '操作记录' }).click();
  await reviewer
    .getByText(/追加招标补遗/)
    .first()
    .waitFor();
  assert(await reviewer.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
  // Two editors started with the same version; the second editor keeps their
  // personal draft and the first editor's independent change after reconciliation.
  await owner.reload();
  await owner.getByRole('button', { name: /编辑核验 · 须提交合同/ }).click();
  await reviewer.getByRole('button', { name: /编辑核验 · 须提交合同/ }).click();
  await reviewer.getByRole('dialog').getByLabel('核验备注').fill('二次核验保留备注');
  await owner.getByRole('dialog').getByLabel('负责人', { exact: true }).fill(people[0]);
  await owner.getByRole('button', { name: '保存核验' }).click();
  await owner.getByRole('dialog').waitFor({state:'hidden'});
  await reviewer.getByRole('button', { name: '保存核验' }).click();
  await reviewer.getByRole('button', { name: '保留我的修改并对照新版' }).click();
  assert.equal(await reviewer.getByRole('dialog').getByLabel('负责人', { exact: true }).inputValue(),people[0]);
  assert.equal(await reviewer.getByRole('dialog').getByLabel('核验备注').inputValue(),'二次核验保留备注');
  await reviewer.getByRole('button', { name: '保存核验' }).click();
  await reviewer.getByRole('dialog').waitFor({ state:'hidden' });
  await reviewer.reload();
  await reviewer.getByRole('button', { name: /编辑核验 · 须提交合同/ }).click();
  assert.equal(await reviewer.getByRole('dialog').getByLabel('核验备注').inputValue(),'二次核验保留备注');
  await reviewer.getByRole('button', {name:'关闭',exact:true}).click();
  // A new supplement arrived after the editor started checking this clause.
  await owner.getByRole('button', { name: /编辑核验 · 实施计划/ }).click();
  const verification = owner.getByRole('dialog');
  await verification.getByLabel('核验备注').fill('已逐项对照实施计划');
  await verification.getByLabel('无需成稿佐证的理由').fill('仅记录评审分值');
  await verification.getByLabel('核验状态', { exact: true }).selectOption('已核验');
  await upload(reviewer, /^招标补遗/, '追加补遗文件', '补遗二.txt', '实施计划调整为最高6分。', '补遗 2 · 补遗二.txt');
  const stale = owner.waitForResponse(r => r.request().method() === 'PUT' && r.status() === 412);
  await verification.getByRole('button', { name: '保存核验' }).click();
  await stale;
  await verification.getByRole('button', { name: '保留我的修改并对照新版' }).click();
  assert.match(await verification.locator('.ws-excerpt.active').innerText(), /实施计划调整为最高6分/);
  assert.equal(await verification.getByLabel('核验状态', { exact: true }).inputValue(), '核验中');
  assert.equal(await verification.getByLabel('核验备注').inputValue(), '已逐项对照实施计划');
  await verification.getByLabel('核验状态', { exact: true }).selectOption('已核验');
  await verification.getByRole('button', { name: '保存核验' }).click();
  await verification.waitFor({ state: 'hidden' });
  await owner.reload();
  await owner.getByRole('button', { name: /编辑核验 · 实施计划.*已核验/ }).waitFor();
  await owner.getByRole('button', {name:/项目成员 · /}).click();
  await owner.getByRole('button', { name: '移除 复核同事' }).click();
  await owner.getByRole('button', { name: /项目成员 · 1/ }).waitFor();
  await reviewer.reload();
  await reviewer.getByRole('alert').filter({ hasText: '没有该项目的访问权限' }).waitFor();
  assert.equal(await reviewer.getByRole('button', { name: '导出 Excel' }).count(), 0);
  await owner.goto(base + '/#/responses/demo-sample_001');
  await owner.getByRole('button', { name: '导出 Excel' }).waitFor();
  await owner.getByLabel('搜索条款或负责人').fill('不存在的材料___');
  await owner.getByRole('button', { name: '清除全部筛选' }).click();
  assert.equal(await owner.getByLabel('搜索条款或负责人').inputValue(), '');
  await owner.locator('.ws-table tbody tr').first().waitFor();
  assert.deepEqual(errors, []);
  console.log(
    'WebKit passed: upload recovery, analysis, checklist persistence, Word and Excel, shared evidence, concurrent editing, stale supplement recovery, revocation and local demo.',
  );
} finally {
  await browser?.close();
  await Promise.all(
    children.map(async (c) => {
      if (c.exitCode === null && c.signalCode === null) {
        const stopped = once(c, 'exit');
        c.kill();
        await stopped;
      }
    }),
  );
  await rm(tmp, { recursive: true, force: true });
}
