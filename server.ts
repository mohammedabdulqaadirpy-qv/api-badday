import { execFile } from 'node:child_process';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import express, { type Request, type Response } from 'express';
import { createServer as createViteServer } from 'vite';

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const API_BADDAY_DIR = path.resolve(__dirname, 'api-badday');

const ALLOWED_FILES = [
  'README.md',
  'LICENSE',
  'pyproject.toml',
  'api_badday/__init__.py',
  'api_badday/__main__.py',
  'api_badday/cli.py',
  'api_badday/proxy.py',
  'api_badday/report.py',
  'api_badday/safety.py',
  'api_badday/scenarios.py',
  'demo/fake_api.py',
  'demo/sample_app.py',
  'demo/run_step1_demo.py',
  'tests/test_step1.py',
] as const;

const ALLOWED_SCENARIOS = new Set(['none', 'rate-limit', 'all']);

function runPython(args: string[], timeoutMs = 15000): Promise<{ stdout: string; stderr: string; exitCode: number }> {
  return new Promise((resolve) => {
    execFile(
      'python3',
      args,
      {
        cwd: API_BADDAY_DIR,
        timeout: timeoutMs,
        maxBuffer: 1024 * 1024,
        env: {
          ...process.env,
          PYTHONDONTWRITEBYTECODE: '1',
          PYTHONUNBUFFERED: '1',
        },
      },
      (error, stdout, stderr) => {
        if (error) {
          const code = typeof (error as { code?: unknown }).code === 'number' ? (error as { code: number }).code : 1;
          resolve({
            stdout: String(stdout ?? ''),
            stderr: String(stderr ?? error.message),
            exitCode: code,
          });
          return;
        }
        resolve({
          stdout: String(stdout ?? ''),
          stderr: String(stderr ?? ''),
          exitCode: 0,
        });
      },
    );
  });
}

function clampInt(value: unknown, min: number, max: number, fallback: number): number {
  const num = Number(value);
  if (!Number.isFinite(num)) {
    return fallback;
  }
  return Math.max(min, Math.min(max, Math.round(num)));
}

function clampFloat(value: unknown, min: number, max: number, fallback: number): number {
  const num = Number(value);
  if (!Number.isFinite(num)) {
    return fallback;
  }
  return Math.max(min, Math.min(max, num));
}

async function startServer() {
  const app = express();
  app.use(express.json({ limit: '16kb' }));

  app.get('/api/health', (_req: Request, res: Response) => {
    res.json({ ok: true });
  });

  app.get('/api/files', (_req: Request, res: Response) => {
    const existing = ALLOWED_FILES.filter((rel) => {
      const resolved = path.resolve(API_BADDAY_DIR, rel);
      return resolved.startsWith(API_BADDAY_DIR + path.sep) && fs.existsSync(resolved);
    });
    res.json({ files: existing });
  });

  app.get('/api/file', (req: Request, res: Response) => {
    const rel = typeof req.query.path === 'string' ? req.query.path : '';
    if (!ALLOWED_FILES.includes(rel as (typeof ALLOWED_FILES)[number])) {
      res.status(400).json({ error: 'File is not in the allowlist.' });
      return;
    }
    const resolved = path.resolve(API_BADDAY_DIR, rel);
    if (!resolved.startsWith(API_BADDAY_DIR + path.sep)) {
      res.status(400).json({ error: 'Invalid file path.' });
      return;
    }
    try {
      const content = fs.readFileSync(resolved, 'utf-8');
      res.json({ path: rel, content });
    } catch {
      res.status(404).json({ error: 'File not found.' });
    }
  });

  app.post('/api/run-demo', async (req: Request, res: Response) => {
    const body = (req.body && typeof req.body === 'object' ? req.body : {}) as Record<string, unknown>;
    const rawScenario = typeof body.scenario === 'string' ? body.scenario : 'all';
    if (!ALLOWED_SCENARIOS.has(rawScenario)) {
      res.status(400).json({ error: 'Step 1 supports only none, rate-limit, or all.' });
      return;
    }

    const rate = clampFloat(body.rate, 0, 1, 0.5);
    const seed = clampInt(body.seed, 0, 999999, 42);
    const retryAfter = clampInt(body.retryAfter, 0, 2, 1);
    const retries = clampInt(body.retries, 0, 3, 2);

    const args = [
      'demo/run_step1_demo.py',
      '--scenario',
      rawScenario,
      '--rate',
      String(rate),
      '--seed',
      String(seed),
      '--retry-after',
      String(retryAfter),
      '--retries',
      String(retries),
      '--json',
    ];

    const result = await runPython(args, 20000);
    if (result.exitCode !== 0) {
      res.status(500).json({
        error: 'Python demo exited with an error.',
        stderr: result.stderr.trim() || result.stdout.trim(),
      });
      return;
    }

    try {
      const parsed = JSON.parse(result.stdout) as { runs: unknown[] };
      res.json(parsed);
    } catch {
      res.status(500).json({ error: 'Could not parse demo output.' });
    }
  });

  app.post('/api/run-tests', async (_req: Request, res: Response) => {
    const result = await runPython(
      ['-m', 'unittest', 'discover', '-s', 'tests', '-t', '.', '-v'],
      15000,
    );
    const combined = [result.stdout.trim(), result.stderr.trim()].filter(Boolean).join('\n');
    res.json({
      exitCode: result.exitCode,
      output: combined,
      passed: result.exitCode === 0,
    });
  });

  app.post('/api/check-localhost-guard', async (_req: Request, res: Response) => {
    const result = await runPython(
      ['-m', 'api_badday', '--target', 'http://127.0.0.1:9000', '--host', '0.0.0.0', '--scenario', 'none'],
      8000,
    );
    res.json({
      exitCode: result.exitCode,
      message: (result.stderr || result.stdout).trim(),
      blocked: result.exitCode !== 0,
    });
  });

  const isProduction = process.env.NODE_ENV === 'production';
  if (!isProduction) {
    const vite = await createViteServer({
      server: { middlewareMode: true },
      appType: 'spa',
    });
    app.use(vite.middlewares);
  } else {
    const distDir = path.resolve(__dirname, 'dist');
    app.use(express.static(distDir));
    app.use((_req: Request, res: Response) => {
      res.sendFile(path.join(distDir, 'index.html'));
    });
  }

  const port = Number(process.env.PORT) || 3000;
  app.listen(port, '0.0.0.0', () => {
    console.log(`api-badday workbench listening on http://localhost:${port}`);
  });
}

startServer().catch((err) => {
  console.error(err);
  process.exit(1);
});
