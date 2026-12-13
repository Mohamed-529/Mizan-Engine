import { WORKLOAD_MODES } from "../data/showcaseCatalog";
import type {
  CausalFinding,
  CausalGraphEdge,
  CausalGraphSummary,
  SamplePoint,
} from "../types";

export const STITCH_PALETTE = {
  surface: "#EFF3EE",
  panel: "#F8FAF7",
  recessed: "#E3EAE2",
  ink: "#121E18",
  muted: "#4A5D52",
  grid: "#C8D4C9",
  axis: "#94A899",
  pass: "#15803D",
  fail: "#C2410C",
  inconclusive: "#B45309",
  ready: "#0F766E",
  sleep: "#64748B",
} as const;

export const ALLOWED_WORKLOAD_IDS = new Set(WORKLOAD_MODES.map((m) => m.id));

/**
 * Prevents stale async responses from overwriting a newer run selection.
 */
export function createRequestSequencer() {
  let latestToken = 0;
  return {
    next(): number {
      latestToken += 1;
      return latestToken;
    },
    isCurrent(token: number): boolean {
      return token === latestToken;
    },
    current(): number {
      return latestToken;
    },
  };
}

/**
 * Strictly distinguishes numeric 0 ("0.0 µs") from null/undefined/NaN ("Unavailable").
 */
export function formatUs(val: number | null | undefined, digits = 1): string {
  if (val === null || val === undefined || !Number.isFinite(val)) {
    return "Unavailable";
  }
  return `${val.toFixed(digits)} µs`;
}

export function formatPct(
  val: number | null | undefined,
  digits = 1,
  signed = true
): string {
  if (val === null || val === undefined || !Number.isFinite(val)) {
    return "Unavailable";
  }
  const prefix = signed && val >= 0 ? "+" : "";
  return `${prefix}${val.toFixed(digits)}%`;
}

export function formatCount(val: number | null | undefined): string {
  if (val === null || val === undefined || !Number.isFinite(val)) {
    return "Unavailable";
  }
  return Math.trunc(val).toLocaleString();
}

export interface ExperimentConfigInput {
  executionType: "reference" | "custom_binary";
  baselineMode: string;
  candidateMode: string;
  baselineBinary: string;
  candidateBinary: string;
  baselineArgs: string;
  candidateArgs: string;
  deadlineUs: number;
  maxP95Us: number;
  maxP99Us: number;
  runs: number;
  iterations: number;
  warmup: number;
}

export interface ExperimentValidationResult {
  valid: boolean;
  errors: string[];
  warnings: string[];
}

export function validateExperimentConfig(
  cfg: ExperimentConfigInput
): ExperimentValidationResult {
  const errors: string[] = [];
  const warnings: string[] = [];

  if (cfg.executionType === "reference") {
    if (!ALLOWED_WORKLOAD_IDS.has(cfg.baselineMode)) {
      errors.push(`Unsupported baseline workload mode: ${cfg.baselineMode}`);
    }
    if (!ALLOWED_WORKLOAD_IDS.has(cfg.candidateMode)) {
      errors.push(`Unsupported candidate workload mode: ${cfg.candidateMode}`);
    }
  } else {
    if (!cfg.baselineBinary.trim()) {
      errors.push("Baseline QNX binary path is required.");
    }
    if (!cfg.candidateBinary.trim()) {
      errors.push("Candidate QNX binary path is required.");
    }
  }

  if (!Number.isFinite(cfg.deadlineUs) || cfg.deadlineUs <= 0) {
    errors.push("Deadline (µs) must be a finite positive number.");
  }
  if (!Number.isFinite(cfg.maxP95Us) || cfg.maxP95Us <= 0) {
    errors.push("Max P95 Latency (µs) must be a finite positive number.");
  }
  if (!Number.isFinite(cfg.maxP99Us) || cfg.maxP99Us <= 0) {
    errors.push("Max P99 Latency (µs) must be a finite positive number.");
  }
  if (!Number.isInteger(cfg.runs) || cfg.runs < 1 || cfg.runs > 10) {
    errors.push("Number of runs must be an integer between 1 and 10.");
  }
  if (!Number.isInteger(cfg.iterations) || cfg.iterations < 10 || cfg.iterations > 500) {
    errors.push("Iterations per run must be an integer between 10 and 500.");
  }
  if (!Number.isInteger(cfg.warmup) || cfg.warmup < 0) {
    errors.push("Warmup iterations must be an integer >= 0.");
  }

  if (
    Number.isFinite(cfg.maxP95Us) &&
    Number.isFinite(cfg.maxP99Us) &&
    Number.isFinite(cfg.deadlineUs) &&
    (cfg.maxP95Us > cfg.maxP99Us || cfg.maxP99Us > cfg.deadlineUs)
  ) {
    warnings.push(
      "Typical timing contracts keep Max P95 <= Max P99 <= Hard Deadline."
    );
  }

  return {
    valid: errors.length === 0,
    errors,
    warnings,
  };
}

export interface HistogramBin {
  label: string;
  rangeStartUs: number;
  rangeEndUs: number;
  baseline: number;
  candidate: number;
}

export function computeLatencyHistogram(
  baseline: SamplePoint[],
  candidate: SamplePoint[],
  binCount = 14
): HistogramBin[] {
  const values = [
    ...baseline.map((s) => s.total_us),
    ...candidate.map((s) => s.total_us),
  ].filter((v) => Number.isFinite(v));

  if (values.length === 0) return [];

  const minVal = Math.min(...values);
  const maxVal = Math.max(...values);
  const span = Math.max(10, maxVal - minVal);
  const step = span / binCount;

  const bins: HistogramBin[] = Array.from({ length: binCount }, (_, idx) => {
    const start = minVal + idx * step;
    const end = start + step;
    return {
      label: `${Math.round(start)}`,
      rangeStartUs: start,
      rangeEndUs: end,
      baseline: 0,
      candidate: 0,
    };
  });

  for (const s of baseline) {
    if (!Number.isFinite(s.total_us)) continue;
    const idx = Math.min(binCount - 1, Math.max(0, Math.floor((s.total_us - minVal) / step)));
    bins[idx].baseline += 1;
  }
  for (const s of candidate) {
    if (!Number.isFinite(s.total_us)) continue;
    const idx = Math.min(binCount - 1, Math.max(0, Math.floor((s.total_us - minVal) / step)));
    bins[idx].candidate += 1;
  }
  return bins;
}

export interface TailSpikeWindowRow {
  jobId: number;
  baselineUs: number | null;
  candidateUs: number;
  deltaUs: number | null;
  deadlineMissed: boolean;
  phaseNote: string;
}

export function computeTailSpikeWindows(
  baseline: SamplePoint[],
  candidate: SamplePoint[],
  deadlineUs: number,
  findings: CausalFinding[],
  limit = 6
): TailSpikeWindowRow[] {
  if (!candidate.length) return [];
  const baseByJob = new Map<number, SamplePoint>();
  for (const b of baseline) {
    baseByJob.set(b.job_id, b);
  }
  const hasCausalFinding = findings.some(
    (f) => f.category !== "DEADLINE_VIOLATION" && f.trace_evidence.length > 0
  );
  const primaryCategory = findings.find(
    (f) => f.category !== "DEADLINE_VIOLATION"
  )?.category;

  return [...candidate]
    .sort((a, b) => b.total_us - a.total_us)
    .slice(0, limit)
    .map((c) => {
      const b = baseByJob.get(c.job_id);
      const baseUs = b ? b.total_us : null;
      const deltaUs = baseUs !== null ? c.total_us - baseUs : null;
      const phaseParts: string[] = [];
      if (c.mutex_wait_us > 10) phaseParts.push(`mutex ${c.mutex_wait_us.toFixed(1)} µs`);
      if (c.ipc_us > 10) phaseParts.push(`ipc ${c.ipc_us.toFixed(1)} µs`);
      if (c.compute_us > 0) phaseParts.push(`cpu ${c.compute_us.toFixed(1)} µs`);
      const phaseSummary = phaseParts.length
        ? `Phase A: ${phaseParts.join(" · ")}`
        : "Phase A total sample";
      const suffix = hasCausalFinding && primaryCategory
        ? ` (Run-level Phase B: ${primaryCategory})`
        : "";
      return {
        jobId: c.job_id,
        baselineUs: baseUs,
        candidateUs: c.total_us,
        deltaUs,
        deadlineMissed: c.deadline_missed || c.total_us > deadlineUs,
        phaseNote: `${phaseSummary}${suffix}`,
      };
    });
}

export interface PositionedTopologyNode {
  id: string;
  pid: number;
  tid: number;
  priority: number;
  x: number;
  y: number;
  isDeadlocked: boolean;
}

export interface PositionedTopologyEdge {
  id: string;
  edge: CausalGraphEdge;
  x1: number;
  y1: number;
  x2: number;
  y2: number;
  labelX: number;
  labelY: number;
}

export interface CausalTopologyModel {
  mode: "GRAPH" | "EVIDENCE_ONLY";
  patternBadge: string;
  nodes: PositionedTopologyNode[];
  edges: PositionedTopologyEdge[];
}

export function buildCausalTopology(
  graph: CausalGraphSummary | null | undefined
): CausalTopologyModel {
  if (!graph) {
    return {
      mode: "EVIDENCE_ONLY",
      patternBadge: "EVIDENCE-ONLY (NO GRAPH EDGES)",
      nodes: [],
      edges: [],
    };
  }

  const combinedEdges: CausalGraphEdge[] = [...(graph.edges || [])];

  // Project confirmed circular deadlock_cycle_edges if not already present in edges
  if (graph.deadlock_cycle_edges && graph.deadlock_cycle_edges.length > 0) {
    for (const ce of graph.deadlock_cycle_edges) {
      if (!ce.waiter || !ce.owner) continue;
      const alreadyExists = combinedEdges.some(
        (e) =>
          e.src === ce.waiter &&
          e.dst === ce.owner &&
          e.edge_type === "MUTEX_WAITS_ON" &&
          e.evidence_level === "DIRECTLY_OBSERVED"
      );
      if (!alreadyExists) {
        combinedEdges.push({
          src: ce.waiter,
          dst: ce.owner,
          edge_type: "MUTEX_WAITS_ON",
          evidence_level: "DIRECTLY_OBSERVED",
          count: 1,
          total_wait_us: 0,
          max_wait_us: 0,
          sample_timestamp_us: ce.timestamp_us ?? 0,
          sample_cpu: ce.cpu ?? 0,
          detail: `SYNC_MUTEX_LOCK mutex=${ce.sync_p ?? "?"} @ t=${ce.timestamp_us ?? 0}us CPU:${ce.cpu ?? 0}`,
        });
      }
    }
  }

  if (combinedEdges.length === 0) {
    return {
      mode: "EVIDENCE_ONLY",
      patternBadge: "EVIDENCE-ONLY (NO GRAPH EDGES)",
      nodes: [],
      edges: [],
    };
  }

  const deadlockSet = new Set(graph.deadlock_threads || []);

  // Prioritize deadlock-cycle edges, then MUTEX_WAITS_ON, IPC_WAITS_ON, INTERRUPT_PREEMPTED, PREEMPTED_BY
  const rankedEdges = [...combinedEdges]
    .sort((a, b) => {
      const aCycle = deadlockSet.has(a.src) && deadlockSet.has(a.dst) && a.edge_type === "MUTEX_WAITS_ON" ? 1 : 0;
      const bCycle = deadlockSet.has(b.src) && deadlockSet.has(b.dst) && b.edge_type === "MUTEX_WAITS_ON" ? 1 : 0;
      if (bCycle !== aCycle) return bCycle - aCycle;
      const weight = (t: string) =>
        t === "MUTEX_WAITS_ON" ? 4 : t === "IPC_WAITS_ON" ? 3 : t === "INTERRUPT_PREEMPTED" ? 2 : 1;
      const dw = weight(b.edge_type) - weight(a.edge_type);
      if (dw !== 0) return dw;
      return b.total_wait_us - a.total_wait_us || b.count - a.count;
    })
    .slice(0, 8);

  const nodeIds: string[] = [];
  const pushId = (id: string) => {
    if (!nodeIds.includes(id)) nodeIds.push(id);
  };
  for (const e of rankedEdges) {
    pushId(e.src);
    pushId(e.dst);
  }

  const cols = Math.min(3, Math.max(2, Math.ceil(nodeIds.length / 2)));
  const width = 860;
  const height = 360;
  const padX = 115;
  const padY = 76;
  const usableW = width - padX * 2;
  const rows = Math.max(1, Math.ceil(nodeIds.length / cols));
  const usableH = Math.max(110, height - padY * 2);

  const posMap = new Map<string, PositionedTopologyNode>();
  nodeIds.forEach((id, idx) => {
    const col = idx % cols;
    const row = Math.floor(idx / cols);
    const x = cols === 1 ? width / 2 : padX + (col / (cols - 1)) * usableW;
    const y = rows === 1 ? height / 2 : padY + (row / (rows - 1)) * usableH;
    const raw = graph.nodes?.[id];
    const [pStr, tStr] = id.split(":");
    const pid = raw?.pid ?? (Number(pStr) || 0);
    const tid = raw?.tid ?? (Number(tStr) || 0);
    const priority = raw?.priority ?? 0;
    posMap.set(id, {
      id,
      pid,
      tid,
      priority,
      x,
      y,
      isDeadlocked: deadlockSet.has(id),
    });
  });

  const edgeKeys = new Set(rankedEdges.map((e) => `${e.src}->${e.dst}`));

  const positionedEdges: PositionedTopologyEdge[] = rankedEdges
    .map((edge, idx) => {
      const s = posMap.get(edge.src);
      const d = posMap.get(edge.dst);
      if (!s || !d) return null;

      const dx = d.x - s.x;
      const dy = d.y - s.y;
      const len = Math.hypot(dx, dy) || 1;
      const nx = -dy / len;
      const ny = dx / len;
      const hasReverse = edgeKeys.has(`${edge.dst}->${edge.src}`);
      const lineOffset = hasReverse ? 14 : 0;
      const labelOffset = hasReverse ? 24 : idx % 2 === 0 ? -12 : 14;

      const x1 = s.x + nx * lineOffset;
      const y1 = s.y + ny * lineOffset;
      const x2 = d.x + nx * lineOffset;
      const y2 = d.y + ny * lineOffset;

      return {
        id: `${edge.src}->${edge.dst}#${idx}`,
        edge,
        x1,
        y1,
        x2,
        y2,
        labelX: (s.x + d.x) / 2 + nx * labelOffset,
        labelY: (s.y + d.y) / 2 + ny * labelOffset,
      };
    })
    .filter((v): v is PositionedTopologyEdge => v !== null);

  let patternBadge = "CROSS-THREAD DEPENDENCY GRAPH";
  if (graph.deadlock_detected) {
    patternBadge = graph.deadlock_classification || "CONFIRMED_DEADLOCK_CYCLE";
  } else if (graph.transitive_chains && graph.transitive_chains.length > 0) {
    patternBadge = graph.transitive_chains[0].chain_type || "TRANSITIVE_PRIORITY_INVERSION";
  }

  return {
    mode: "GRAPH",
    patternBadge,
    nodes: Array.from(posMap.values()),
    edges: positionedEdges,
  };
}

export function mapFindingToKernelState(category: string): string | null {
  switch (category) {
    case "MUTEX_CONTENTION":
    case "DEADLOCK_CYCLE":
      return "MUTEX_WAIT";
    case "IPC_SERVICE_DELAY":
    case "MEMORY_PRESSURE":
      return "IPC_WAIT";
    case "SCHEDULING_DELAY":
    case "CPU_CONTENTION":
    case "PRIORITY_INVERSION":
    case "TRANSITIVE_PRIORITY_INVERSION":
    case "MULTICORE_MIGRATION":
    case "INTERRUPT_INTERFERENCE":
      return "READY";
    case "EXECUTION_SLOWDOWN":
    case "THROUGHPUT_REGRESSION":
    case "SOAK_DEGRADATION":
      return "ON_CPU";
    default:
      return null;
  }
}
