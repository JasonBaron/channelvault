// Only the second CI run loads this build. Never instrument the shipped site.
import { after } from 'node:test';
import { resolve } from 'node:path';
import { readFileSync } from 'node:fs';
import coverage from 'istanbul-lib-coverage';
import report from 'istanbul-lib-report';
import reports from 'istanbul-reports';

const enabled = process.env.CV_BROWSER_COVERAGE === '1';
export const assets = enabled ? 'dist/browser-test' : 'dist';
const combined = coverage.createCoverageMap({});

export async function collectCoverage(page) {
  if (enabled) combined.merge(await page.evaluate(() => window.__coverage__));
}

async function instrument() {
  const { build } = await import('vite');
  const { createInstrumenter } = await import('istanbul-lib-instrument');
  const transform = createInstrumenter({
    parserPlugins: ['typescript', 'jsx'],
    esModules: true,
    compact: false,
  });
  await build({
    logLevel: 'error',
    build: { outDir: assets, sourcemap: false, minify: false },
    plugins: [
      {
        name: 'browser-coverage',
        enforce: 'pre',
        transform(source, id) {
          if (id.startsWith(resolve('src') + '/') && /\.tsx?$/.test(id)) {
            return { code: transform.instrumentSync(source, id), map: null };
          }
        },
      },
    ],
  });
}

function writeReport() {
  // One LCOV entry per source. Keep existing unit coverage for shared files.
  const unit = new Set(
    readFileSync('lcov.info', 'utf8')
      .split('\n')
      .filter(s => s.startsWith('SF:'))
      .map(s => resolve('..', s.slice(3))),
  );
  combined.filter(file => file.startsWith(resolve('src') + '/') && !unit.has(file));
  if (!combined.files().length) throw Error('No browser source coverage found');
  const context = report.createContext({ dir: resolve('dist'), coverageMap: combined });
  reports.create('lcovonly', { file: 'chrome.info', projectRoot: resolve('..') }).execute(context);
}
if (enabled) {
  await instrument();
  after(writeReport);
}
