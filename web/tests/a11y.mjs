import { chromium } from 'playwright';
import AxeBuilder from '@axe-core/playwright';

const BASE = new URL(process.env.QG_WEB_URL || 'http://127.0.0.1:4173/');
const routes = ['', 'history/', 'verify/', 'wallet/', 'security/', 'docs/'];
const browser = await chromium.launch({ headless: true, args: ['--no-sandbox'] });
let failures = 0;

for (const path of routes) {
  const ctx = await browser.newContext({ viewport: { width: 1280, height: 900 } });
  const page = await ctx.newPage();
  await page.goto(new URL(path, BASE).href, { waitUntil: 'networkidle' });
  await page.waitForTimeout(600);
  const results = await new AxeBuilder({ page })
    .withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa'])
    .analyze();
  const violations = results.violations.filter((v) => ['serious', 'critical'].includes(v.impact));
  if (violations.length) {
    failures += 1;
    console.error(`[FAIL] a11y ${path || 'home'}: ${violations.length} serious/critical violation(s)`);
    for (const v of violations) {
      console.error(`  - ${v.id} (${v.impact}): ${v.help} [${v.nodes.length} node(s)]`);
      for (const n of v.nodes.slice(0, 3)) console.error(`      ${n.target.join(' ')}`);
    }
  } else {
    console.log(`[PASS] a11y ${path || 'home'}: no serious/critical WCAG A/AA violations`);
  }
  await ctx.close();
}

await browser.close();
if (failures) process.exit(1);
console.log(`a11y: all ${routes.length} routes passed`);
