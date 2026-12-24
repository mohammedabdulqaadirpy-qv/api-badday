/**
 * @license
 * SPDX-License-Identifier: Apache-2.0
 */

import { useEffect, useState } from 'react';
import { Check, Copy, Play, RefreshCw, ShieldCheck, Terminal } from 'lucide-react';
import type { DemoRun, LocalhostGuardResult, TestRunResult } from './types';

type TabKey = 'demo' | 'tests' | 'files';
type ScenarioChoice = 'all' | 'none' | 'rate-limit';

const ROADMAP = [
  { name: 'none', status: 'Built (Step 1)', description: 'Pass-through mode — forwards every request unchanged.' },
  { name: 'rate-limit', status: 'Built (Step 1)', description: 'Returns HTTP 429 with a Retry-After header.' },
  { name: 'slow', status: 'Planned (Step 2)', description: 'Delays the reply by a configurable number of seconds.' },
  { name: 'server-error', status: 'Planned (Step 2)', description: 'Returns HTTP 500 or 503.' },
  { name: 'cut-off', status: 'Planned (Step 2)', description: 'Ends the response partway through.' },
  { name: 'bad-json', status: 'Planned (Step 2)', description: 'Returns malformed JSON.' },
  { name: 'missing-field', status: 'Planned (Step 2)', description: 'Removes a chosen field from a JSON reply.' },
  { name: 'stream-stop', status: 'Planned (Step 2)', description: 'Stops a streaming reply midway.' },
];

const TIPS: Record<'none' | 'rate-limit', string> = {
  none: 'Pass-through mode sends every request straight to the target API without changing it. Use it first to confirm your app works normally through the proxy.',
  'rate-limit':
    'When an API replies with 429 Too Many Requests, read the Retry-After header, wait at least that long, then retry a limited number of times with small jitter. Never retry in a tight loop.',
};

function formatStatusTone(status: number, injected: boolean): string {
  if (status >= 200 && status < 300) {
    return 'text-emerald-700 font-semibold';
  }
  if (injected || status === 429) {
    return 'text-amber-700 font-semibold';
  }
  return 'text-rose-700 font-semibold';
}

export default function App() {
  const [activeTab, setActiveTab] = useState<TabKey>('demo');

  // Demo controls
  const [scenario, setScenario] = useState<ScenarioChoice>('all');
  const [ratePercent, setRatePercent] = useState<number>(50);
  const [seed, setSeed] = useState<number>(42);
  const [retryAfter, setRetryAfter] = useState<number>(1);
  const [retries, setRetries] = useState<number>(2);

  // Live results
  const [runs, setRuns] = useState<DemoRun[]>([]);
  const [demoLoading, setDemoLoading] = useState<boolean>(false);
  const [demoError, setDemoError] = useState<string | null>(null);
  const [expandedRaw, setExpandedRaw] = useState<Record<number, boolean>>({});
  const [copiedCmd, setCopiedCmd] = useState<boolean>(false);

  // Test & guard results
  const [testResult, setTestResult] = useState<TestRunResult | null>(null);
  const [testLoading, setTestLoading] = useState<boolean>(false);
  const [guardResult, setGuardResult] = useState<LocalhostGuardResult | null>(null);
  const [guardLoading, setGuardLoading] = useState<boolean>(false);

  // Source viewer
  const [files, setFiles] = useState<string[]>([]);
  const [selectedFile, setSelectedFile] = useState<string>('README.md');
  const [fileContent, setFileContent] = useState<string>('');
  const [fileLoading, setFileLoading] = useState<boolean>(false);

  const cliCommand =
    scenario === 'none'
      ? 'python3 -m api_badday --target http://127.0.0.1:9000 --scenario none'
      : `python3 -m api_badday --target http://127.0.0.1:9000 --scenario rate-limit --rate ${ratePercent}% --seed ${seed} --retry-after ${retryAfter}`;

  async function runDemo(overrideScenario?: ScenarioChoice) {
    const chosen = overrideScenario ?? scenario;
    setDemoLoading(true);
    setDemoError(null);
    try {
      const response = await fetch('/api/run-demo', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          scenario: chosen,
          rate: ratePercent / 100,
          seed,
          retryAfter,
          retries,
        }),
      });
      const data = await response.json();
      if (!response.ok) {
        setDemoError(data.stderr || data.error || 'Demo failed to run.');
        return;
      }
      setRuns(Array.isArray(data.runs) ? data.runs : []);
    } catch {
      setDemoError('Could not reach the local workbench server.');
    } finally {
      setDemoLoading(false);
    }
  }

  async function runUnitTests() {
    setTestLoading(true);
    try {
      const response = await fetch('/api/run-tests', { method: 'POST' });
      const data = (await response.json()) as TestRunResult;
      setTestResult(data);
    } finally {
      setTestLoading(false);
    }
  }

  async function runGuardCheck() {
    setGuardLoading(true);
    try {
      const response = await fetch('/api/check-localhost-guard', { method: 'POST' });
      const data = (await response.json()) as LocalhostGuardResult;
      setGuardResult(data);
    } finally {
      setGuardLoading(false);
    }
  }

  async function loadFile(relPath: string) {
    setSelectedFile(relPath);
    setFileLoading(true);
    try {
      const response = await fetch(`/api/file?path=${encodeURIComponent(relPath)}`);
      const data = await response.json();
      setFileContent(typeof data.content === 'string' ? data.content : '');
    } finally {
      setFileLoading(false);
    }
  }

  async function copyCommand() {
    try {
      await navigator.clipboard.writeText(cliCommand);
      setCopiedCmd(true);
      window.setTimeout(() => setCopiedCmd(false), 1600);
    } catch {
      setCopiedCmd(false);
    }
  }

  useEffect(() => {
    void runDemo('all');
    void runUnitTests();
    void fetch('/api/files')
      .then((r) => r.json())
      .then((data: { files?: string[] }) => {
        if (Array.isArray(data.files) && data.files.length > 0) {
          setFiles(data.files);
          void loadFile(data.files[0]);
        }
      });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const totalSecretsLeaked = runs.reduce((sum, r) => sum + r.secretsLeaked.length, 0);

  return (
    <div className="min-h-screen bg-slate-50 text-slate-900">
      {/* Top Bar Contract: 1-line brand, single-line nav links, 1 primary action */}
      <header className="sticky top-0 z-20 border-b border-slate-200 bg-white">
        <div className="mx-auto flex max-w-6xl items-center justify-between gap-8 px-6 py-4">
          <a
            href="#top"
            onClick={(e) => {
              e.preventDefault();
              setActiveTab('demo');
            }}
            className="font-mono text-base font-semibold tracking-tight text-slate-900 whitespace-nowrap shrink-0"
          >
            api-badday
          </a>

          <nav className="flex items-center gap-6 text-sm font-medium text-slate-600" aria-label="Workspace views">
            <button
              type="button"
              onClick={() => setActiveTab('demo')}
              className={`pb-0.5 transition-colors whitespace-nowrap shrink-0 cursor-pointer ${
                activeTab === 'demo'
                  ? 'border-b-2 border-slate-900 text-slate-900'
                  : 'border-b-2 border-transparent hover:text-slate-900'
              }`}
            >
              Live Demo
            </button>
            <button
              type="button"
              onClick={() => setActiveTab('tests')}
              className={`pb-0.5 transition-colors whitespace-nowrap shrink-0 cursor-pointer ${
                activeTab === 'tests'
                  ? 'border-b-2 border-slate-900 text-slate-900'
                  : 'border-b-2 border-transparent hover:text-slate-900'
              }`}
            >
              Unit Tests
            </button>
            <button
              type="button"
              onClick={() => setActiveTab('files')}
              className={`pb-0.5 transition-colors whitespace-nowrap shrink-0 cursor-pointer ${
                activeTab === 'files'
                  ? 'border-b-2 border-slate-900 text-slate-900'
                  : 'border-b-2 border-transparent hover:text-slate-900'
              }`}
            >
              Source Files
            </button>
          </nav>

          <button
            type="button"
            onClick={() => {
              setActiveTab('demo');
              void runDemo();
            }}
            disabled={demoLoading}
            className="inline-flex items-center gap-2 rounded-md bg-slate-900 px-4 py-2 text-xs font-semibold text-white transition-colors hover:bg-slate-800 disabled:opacity-60 whitespace-nowrap shrink-0 cursor-pointer"
          >
            {demoLoading ? <RefreshCw className="h-3.5 w-3.5 animate-spin" /> : <Play className="h-3.5 w-3.5" />}
            Run Python Demo
          </button>
        </div>
      </header>

      <main id="top" className="mx-auto max-w-6xl px-6 py-10">
        {/* Intro */}
        <section className="mb-8 border-b border-slate-200 pb-6">
          <div className="mb-2 flex flex-wrap items-center gap-2 text-xs text-slate-500">
            <span>Step 1 of 2</span>
            <span aria-hidden="true">·</span>
            <span>Python 3.11 stdlib only</span>
            <span aria-hidden="true">·</span>
            <span>Localhost development only</span>
            <span aria-hidden="true">·</span>
            <span>MIT License</span>
          </div>
          <h1 className="max-w-3xl text-balance text-2xl font-semibold tracking-tight text-slate-900 sm:text-3xl">
            Local API failure proxy — pass-through and rate-limit
          </h1>
          <p className="mt-2 max-w-2xl text-sm leading-6 text-slate-600">
            This workbench runs the real Python <span className="font-mono text-slate-800">api-badday</span> proxy,
            offline fake API, and sample client app right on your machine. Headers, cookies, query values, and request
            bodies are forwarded cleanly and never logged or saved.
          </p>
        </section>

        {activeTab === 'demo' && (
          <div className="space-y-8">
            {/* CLI Controls */}
            <section className="rounded-lg border border-slate-200 bg-white p-5">
              <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-5">
                <label className="block text-xs font-medium text-slate-700">
                  Scenario
                  <select
                    value={scenario}
                    onChange={(e) => setScenario(e.target.value as ScenarioChoice)}
                    className="mt-1.5 block w-full rounded-md border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 focus:border-slate-900 focus:outline-none"
                  >
                    <option value="all">All 3 Step 1 runs</option>
                    <option value="none">none (pass-through)</option>
                    <option value="rate-limit">rate-limit (HTTP 429)</option>
                  </select>
                </label>

                <label className="block text-xs font-medium text-slate-700">
                  Failure rate ({ratePercent}%)
                  <input
                    type="range"
                    min={0}
                    max={100}
                    step={10}
                    value={ratePercent}
                    disabled={scenario === 'none'}
                    onChange={(e) => setRatePercent(Number(e.target.value))}
                    className="mt-3 block w-full accent-slate-900 disabled:opacity-40"
                  />
                </label>

                <label className="block text-xs font-medium text-slate-700">
                  Random seed
                  <input
                    type="number"
                    min={0}
                    max={999999}
                    value={seed}
                    disabled={scenario === 'none'}
                    onChange={(e) => setSeed(Number(e.target.value) || 0)}
                    className="mt-1.5 block w-full rounded-md border border-slate-300 bg-white px-3 py-2 font-mono text-sm tabular-nums text-slate-900 focus:border-slate-900 focus:outline-none disabled:bg-slate-100 disabled:opacity-60"
                  />
                </label>

                <label className="block text-xs font-medium text-slate-700">
                  Retry-After header
                  <select
                    value={retryAfter}
                    disabled={scenario === 'none'}
                    onChange={(e) => setRetryAfter(Number(e.target.value))}
                    className="mt-1.5 block w-full rounded-md border border-slate-300 bg-white px-3 py-2 font-mono text-sm tabular-nums text-slate-900 focus:border-slate-900 focus:outline-none disabled:bg-slate-100 disabled:opacity-60"
                  >
                    <option value={0}>0 seconds</option>
                    <option value={1}>1 second</option>
                    <option value={2}>2 seconds</option>
                  </select>
                </label>

                <label className="block text-xs font-medium text-slate-700">
                  Sample app retries
                  <select
                    value={retries}
                    disabled={scenario === 'all' || scenario === 'none'}
                    onChange={(e) => setRetries(Number(e.target.value))}
                    className="mt-1.5 block w-full rounded-md border border-slate-300 bg-white px-3 py-2 font-mono text-sm tabular-nums text-slate-900 focus:border-slate-900 focus:outline-none disabled:bg-slate-100 disabled:opacity-60"
                  >
                    <option value={0}>0 (no retry)</option>
                    <option value={1}>1 retry</option>
                    <option value={2}>2 retries</option>
                    <option value={3}>3 retries</option>
                  </select>
                </label>
              </div>

              <div className="mt-4 flex flex-wrap items-center justify-between gap-3 border-t border-slate-100 pt-4">
                <div className="flex min-w-0 flex-1 items-center gap-2 font-mono text-xs text-slate-700">
                  <Terminal className="h-3.5 w-3.5 shrink-0 text-slate-400" />
                  <span className="truncate">{cliCommand}</span>
                </div>
                <button
                  type="button"
                  onClick={() => void copyCommand()}
                  className="inline-flex items-center gap-1.5 rounded-md border border-slate-200 px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50 whitespace-nowrap shrink-0 cursor-pointer"
                >
                  {copiedCmd ? <Check className="h-3.5 w-3.5 text-emerald-700" /> : <Copy className="h-3.5 w-3.5" />}
                  {copiedCmd ? 'Copied' : 'Copy command'}
                </button>
              </div>
            </section>

            {/* Summary Strip */}
            {runs.length > 0 && (
              <section className="grid grid-cols-2 gap-4 border-y border-slate-200 py-4 sm:grid-cols-4">
                <div>
                  <div className="text-xs text-slate-500">Runs executed</div>
                  <div className="mt-1 font-mono text-lg font-semibold tabular-nums text-slate-900">{runs.length}</div>
                </div>
                <div>
                  <div className="text-xs text-slate-500">Requests observed</div>
                  <div className="mt-1 font-mono text-lg font-semibold tabular-nums text-slate-900">
                    {runs.reduce((sum, r) => sum + r.records.length, 0)}
                  </div>
                </div>
                <div>
                  <div className="text-xs text-slate-500">429 failures injected</div>
                  <div className="mt-1 font-mono text-lg font-semibold tabular-nums text-slate-900">
                    {runs.reduce((sum, r) => sum + r.records.filter((rec) => rec.injected).length, 0)}
                  </div>
                </div>
                <div>
                  <div className="text-xs text-slate-500">Secret markers leaked</div>
                  <div
                    className={`mt-1 inline-flex items-center gap-1.5 font-mono text-lg font-semibold tabular-nums ${
                      totalSecretsLeaked === 0 ? 'text-emerald-700' : 'text-rose-700'
                    }`}
                  >
                    <ShieldCheck className="h-4 w-4" />
                    {totalSecretsLeaked}
                  </div>
                </div>
              </section>
            )}

            {demoError && (
              <div className="rounded-lg border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-800">
                {demoError}
              </div>
            )}

            {demoLoading && runs.length === 0 && (
              <div className="space-y-4">
                <div className="h-40 animate-pulse rounded-lg border border-slate-200 bg-white" />
                <div className="h-40 animate-pulse rounded-lg border border-slate-200 bg-white" />
              </div>
            )}

            {/* Run Cards */}
            <div className="space-y-6">
              {runs.map((run, idx) => {
                const injectedCount = run.records.filter((r) => r.injected).length;
                const retryCount = run.records.filter((r) => r.retriedBySeq !== null).length;
                const isRawOpen = Boolean(expandedRaw[idx]);

                return (
                  <section key={`${run.title}-${idx}`} className="overflow-hidden rounded-lg border border-slate-200 bg-white">
                    <div className="flex flex-wrap items-baseline justify-between gap-4 border-b border-slate-200 px-5 py-4">
                      <div>
                        <h2 className="text-base font-semibold text-slate-900">{run.title}</h2>
                        <div className="mt-1 flex flex-wrap items-center gap-2 text-xs text-slate-500">
                          <span>Scenario: {run.scenario}</span>
                          <span aria-hidden="true">·</span>
                          <span className="tabular-nums">Rate: {Math.round(run.failureRate * 100)}%</span>
                          <span aria-hidden="true">·</span>
                          <span className="tabular-nums">Seed: {run.seed ?? 'random'}</span>
                          <span aria-hidden="true">·</span>
                          <span className="tabular-nums">Client retries: {run.clientRetries}</span>
                          <span aria-hidden="true">·</span>
                          <span className={run.secretsLeaked.length === 0 ? 'text-emerald-700' : 'text-rose-700'}>
                            {run.secretsLeaked.length === 0 ? '0 secrets leaked' : `${run.secretsLeaked.length} leaked`}
                          </span>
                        </div>
                      </div>
                      <button
                        type="button"
                        onClick={() => setExpandedRaw((prev) => ({ ...prev, [idx]: !prev[idx] }))}
                        className="text-xs font-medium text-slate-600 underline-offset-4 hover:text-slate-900 hover:underline whitespace-nowrap shrink-0 cursor-pointer"
                      >
                        {isRawOpen ? 'Hide raw output' : 'Show raw output'}
                      </button>
                    </div>

                    <div className="overflow-x-auto">
                      <table className="w-full border-collapse text-left text-xs">
                        <thead>
                          <tr className="border-b border-slate-100 bg-slate-50 text-slate-500">
                            <th className="px-5 py-2.5 font-medium">#</th>
                            <th className="px-3 py-2.5 font-medium">Method</th>
                            <th className="px-3 py-2.5 font-medium">Sanitized path</th>
                            <th className="px-3 py-2.5 font-medium text-right">Status</th>
                            <th className="px-3 py-2.5 font-medium text-right">Time</th>
                            <th className="px-3 py-2.5 font-medium">Result</th>
                            <th className="px-5 py-2.5 font-medium">Retry observation</th>
                          </tr>
                        </thead>
                        <tbody className="divide-y divide-slate-100 font-mono">
                          {run.records.map((rec) => {
                            let retryText = '—';
                            if (rec.injected) {
                              if (rec.retriedBySeq !== null) {
                                retryText = rec.retrySucceeded
                                  ? `Retried at #${rec.retriedBySeq} (2xx)`
                                  : `Retried at #${rec.retriedBySeq} (failed again)`;
                              } else {
                                retryText = 'No retry observed';
                              }
                            } else if (rec.retryOfSeq !== null && rec.retryDelayS !== null) {
                              retryText = `Retry of #${rec.retryOfSeq} after ${rec.retryDelayS.toFixed(2)}s`;
                            }
                            if (rec.retryOfSeq !== null && rec.retryDelayS !== null && rec.injected) {
                              const ra =
                                rec.respectedRetryAfter === true
                                  ? ', waited Retry-After'
                                  : rec.respectedRetryAfter === false
                                    ? ', too early'
                                    : '';
                              retryText = `Retry of #${rec.retryOfSeq} (${rec.retryDelayS.toFixed(2)}s${ra})`;
                            }

                            return (
                              <tr key={rec.seq} className="hover:bg-slate-50/70">
                                <td className="px-5 py-2.5 tabular-nums text-slate-500">
                                  {String(rec.seq).padStart(2, '0')}
                                </td>
                                <td className="px-3 py-2.5 font-medium text-slate-800">{rec.method}</td>
                                <td className="px-3 py-2.5 text-slate-700">{rec.safePath}</td>
                                <td className={`px-3 py-2.5 text-right tabular-nums ${formatStatusTone(rec.statusCode, rec.injected)}`}>
                                  {rec.statusCode}
                                </td>
                                <td className="px-3 py-2.5 text-right tabular-nums text-slate-600">
                                  {rec.durationMs.toFixed(1)}ms
                                </td>
                                <td className="px-3 py-2.5 font-sans text-slate-700">
                                  {rec.injected ? `Injected ${rec.scenarioApplied}` : 'Pass-through'}
                                </td>
                                <td className="px-5 py-2.5 font-sans text-slate-600">{retryText}</td>
                              </tr>
                            );
                          })}
                        </tbody>
                      </table>
                    </div>

                    <div className="space-y-1.5 border-t border-slate-100 bg-slate-50/60 px-5 py-3.5 text-xs leading-5 text-slate-600">
                      <p>
                        <strong className="font-semibold text-slate-800">Observation: </strong>
                        {injectedCount === 0
                          ? 'No failure was injected in this run, so failure handling was not tested.'
                          : `Injected ${injectedCount} failure(s); observed a retry after ${retryCount}. The proxy cannot see inside the app, so an unretried 429 does not prove whether the app showed a clear error or crashed.`}
                      </p>
                      <p>
                        <strong className="font-semibold text-slate-800">Tip ({run.scenario}): </strong>
                        {TIPS[run.scenario]}
                      </p>
                    </div>

                    {isRawOpen && (
                      <div className="border-t border-slate-200 bg-slate-900 p-5 font-mono text-xs leading-5 text-slate-100">
                        <div className="mb-1 text-slate-400">Sample app output</div>
                        <pre className="whitespace-pre-wrap break-words">{run.appOutput}</pre>
                        <div className="mb-1 mt-4 text-slate-400">Proxy live log &amp; summary</div>
                        <pre className="whitespace-pre-wrap break-words">
                          {run.proxyOutput}
                          {'\n'}
                          {run.reportSummary}
                        </pre>
                      </div>
                    )}
                  </section>
                );
              })}
            </div>

            {/* Scenario Roadmap */}
            <section className="rounded-lg border border-slate-200 bg-white">
              <div className="border-b border-slate-200 px-5 py-4">
                <h2 className="text-base font-semibold text-slate-900">Scenario roadmap</h2>
                <p className="mt-1 text-xs text-slate-500">
                  Built in small steps: Step 1 implements pass-through and rate-limit. Remaining scenarios wait for your
                  go-ahead before being added.
                </p>
              </div>
              <div className="overflow-x-auto">
                <table className="w-full border-collapse text-left text-xs">
                  <thead>
                    <tr className="border-b border-slate-100 bg-slate-50 text-slate-500">
                      <th className="px-5 py-2.5 font-medium">Scenario</th>
                      <th className="px-3 py-2.5 font-medium">Status</th>
                      <th className="px-5 py-2.5 font-medium">What it does</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {ROADMAP.map((item) => (
                      <tr key={item.name}>
                        <td className="px-5 py-2.5 font-mono font-medium text-slate-900">{item.name}</td>
                        <td
                          className={`px-3 py-2.5 font-medium ${
                            item.status.startsWith('Built') ? 'text-emerald-700' : 'text-slate-500'
                          }`}
                        >
                          {item.status}
                        </td>
                        <td className="px-5 py-2.5 text-slate-600">{item.description}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </section>
          </div>
        )}

        {activeTab === 'tests' && (
          <div className="space-y-6">
            <section className="rounded-lg border border-slate-200 bg-white p-5">
              <div className="flex flex-wrap items-center justify-between gap-4 border-b border-slate-100 pb-4">
                <div>
                  <h2 className="text-base font-semibold text-slate-900">Python unit &amp; integration tests</h2>
                  <p className="mt-1 text-xs text-slate-500 font-mono">
                    python3 -m unittest discover -s tests -t . -v
                  </p>
                </div>
                <button
                  type="button"
                  onClick={() => void runUnitTests()}
                  disabled={testLoading}
                  className="inline-flex items-center gap-2 rounded-md bg-slate-900 px-4 py-2 text-xs font-semibold text-white hover:bg-slate-800 disabled:opacity-60 whitespace-nowrap shrink-0 cursor-pointer"
                >
                  {testLoading ? <RefreshCw className="h-3.5 w-3.5 animate-spin" /> : <Play className="h-3.5 w-3.5" />}
                  Re-run tests
                </button>
              </div>
              {testResult ? (
                <div className="mt-4">
                  <div className={`mb-3 text-xs font-semibold ${testResult.passed ? 'text-emerald-700' : 'text-rose-700'}`}>
                    {testResult.passed ? 'All tests passed (exit code 0)' : `Tests failed (exit code ${testResult.exitCode})`}
                  </div>
                  <pre className="overflow-x-auto rounded-md bg-slate-900 p-4 font-mono text-xs leading-5 text-slate-100">
                    {testResult.output}
                  </pre>
                </div>
              ) : (
                <p className="mt-4 text-xs text-slate-500">Click “Re-run tests” to execute the unittest suite.</p>
              )}
            </section>

            <section className="rounded-lg border border-slate-200 bg-white p-5">
              <div className="flex flex-wrap items-center justify-between gap-4 border-b border-slate-100 pb-4">
                <div>
                  <h2 className="text-base font-semibold text-slate-900">Localhost-only guard check</h2>
                  <p className="mt-1 text-xs text-slate-500 font-mono">
                    python3 -m api_badday --target http://127.0.0.1:9000 --host 0.0.0.0 --scenario none
                  </p>
                </div>
                <button
                  type="button"
                  onClick={() => void runGuardCheck()}
                  disabled={guardLoading}
                  className="inline-flex items-center gap-2 rounded-md border border-slate-300 bg-white px-4 py-2 text-xs font-semibold text-slate-800 hover:bg-slate-50 disabled:opacity-60 whitespace-nowrap shrink-0 cursor-pointer"
                >
                  {guardLoading ? <RefreshCw className="h-3.5 w-3.5 animate-spin" /> : <ShieldCheck className="h-3.5 w-3.5" />}
                  Test 0.0.0.0 refusal
                </button>
              </div>
              {guardResult && (
                <div className="mt-4">
                  <div className={`mb-2 text-xs font-semibold ${guardResult.blocked ? 'text-emerald-700' : 'text-rose-700'}`}>
                    {guardResult.blocked
                      ? `Blocked non-localhost bind as expected (exit code ${guardResult.exitCode})`
                      : 'Unexpectedly allowed non-localhost bind'}
                  </div>
                  <pre className="overflow-x-auto rounded-md bg-slate-900 p-4 font-mono text-xs leading-5 text-slate-100">
                    {guardResult.message}
                  </pre>
                </div>
              )}
            </section>
          </div>
        )}

        {activeTab === 'files' && (
          <section className="grid grid-cols-1 gap-6 lg:grid-cols-[260px_1fr]">
            <aside className="rounded-lg border border-slate-200 bg-white p-3">
              <div className="px-2 pb-2 text-xs font-semibold text-slate-700">api-badday/</div>
              <ul className="space-y-0.5">
                {files.map((rel) => (
                  <li key={rel}>
                    <button
                      type="button"
                      onClick={() => void loadFile(rel)}
                      className={`w-full rounded-md px-2.5 py-1.5 text-left font-mono text-xs transition-colors truncate cursor-pointer ${
                        selectedFile === rel
                          ? 'bg-slate-900 font-medium text-white'
                          : 'text-slate-700 hover:bg-slate-100'
                      }`}
                    >
                      {rel}
                    </button>
                  </li>
                ))}
              </ul>
            </aside>
            <div className="min-w-0 overflow-hidden rounded-lg border border-slate-200 bg-white">
              <div className="border-b border-slate-200 px-4 py-3 font-mono text-xs font-medium text-slate-700">
                api-badday/{selectedFile}
              </div>
              {fileLoading ? (
                <div className="p-6 text-xs text-slate-500">Loading file…</div>
              ) : (
                <pre className="max-h-[680px] overflow-auto bg-slate-900 p-5 font-mono text-xs leading-5 text-slate-100">
                  {fileContent}
                </pre>
              )}
            </div>
          </section>
        )}
      </main>
    </div>
  );
}
