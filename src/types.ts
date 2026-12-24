export interface DemoRecord {
  seq: number;
  method: string;
  safePath: string;
  scenarioApplied: string;
  injected: boolean;
  statusCode: number;
  durationMs: number;
  detail: string;
  retryOfSeq: number | null;
  retryDelayS: number | null;
  retriedBySeq: number | null;
  retrySucceeded: boolean | null;
  respectedRetryAfter: boolean | null;
}

export interface DemoRun {
  title: string;
  scenario: 'none' | 'rate-limit';
  failureRate: number;
  seed: number | null;
  retryAfter: number;
  clientRetries: number;
  proxyOutput: string;
  reportSummary: string;
  appOutput: string;
  secretsLeaked: string[];
  records: DemoRecord[];
}

export interface TestRunResult {
  exitCode: number;
  output: string;
  passed: boolean;
}

export interface LocalhostGuardResult {
  exitCode: number;
  message: string;
  blocked: boolean;
}
