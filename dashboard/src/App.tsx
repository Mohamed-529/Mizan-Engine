import React, { useEffect, useMemo, useState } from "react";
import {
  Activity,
  AlertTriangle,
  CheckCircle2,
  Cpu,
  Download,
  Play,
  RefreshCw,
  ShieldAlert,
  ShieldCheck,
  Terminal,
} from "lucide-react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import type { HealthInfo, RunDetailPayload, RunListItem } from "./types";
import { CriticalPathTimeline } from "./components/CriticalPathTimeline";

const SCENARIOS = [
  { value: "baseline", label: "Baseline (Clean Control)" },
  { value: "mutex_contention", label: "Mutex Contention / Priority Inversion" },
  { value: "ipc_delay", label: "QNX IPC Service Delay (MsgSend/Reply)" },
  { value: "exec_slowdown", label: "On-CPU Execution Slowdown" },
  { value: "cpu_contention", label: "High-Priority CPU Contention" },
];

export default function App() {
  const [health, setHealth] = useState<HealthInfo | null>(null);
  const [runs, setRuns] = useState<RunListItem[]>([]);
  const [selectedId, setSelectedId] = useState<string>("");
  const [detail, setDetail] = useState<RunDetailPayload | null>(null);
  const [loading, setLoading] = useState(false);

  // Live QNX 8.0 runner controls
  const [execType, setExecType] = useState<"reference" | "custom_binary">("reference");
  const [candidateMode, setCandidateMode] = useState("mutex_contention");
  const [baselineBinary, setBaselineBinary] = useState("examples/external_app/build/ext_sensor_baseline");
  const [candidateBinary, setCandidateBinary] = useState("examples/external_app/build/ext_sensor_candidate");
  const [customArgs, setCustomArgs] = useState("--iterations 45 --warmup 10 --deadline-us 2500");
  const [injectInterferer, setInjectInterferer] = useState(false);
  const [deadlineUs, setDeadlineUs] = useState(2500);
  const [runningLive, setRunningLive] = useState(false);
  const [runError, setRunError] = useState<string | null>(null);

  const fetchIndex = async () => {
    const [hRes, rRes] = await Promise.all([
      fetch("/api/health").then((r) => r.json()),
      fetch("/api/runs").then((r) => r.json()),
    ]);
    setHealth(hRes);
    const list: RunListItem[] = rRes.runs || [];
    setRuns(list);
    if (!selectedId && list.length > 0) {
      setSelectedId(list[0].run_id);
    }
  };

  useEffect(() => {
    fetchIndex().catch(() => {});
  }, []);

  useEffect(() => {
    if (!selectedId) return;
    setLoading(true);
    fetch(`/api/runs/${encodeURIComponent(selectedId)}`)
      .then((r) => r.json())
      .then((data) => {
        if (data.report) setDetail(data);
      })
      .finally(() => setLoading(false));
  }, [selectedId]);

  const executeLiveRun = async () => {
    setRunningLive(true);
    setRunError(null);
    try {
      const body =
        execType === "custom_binary"
          ? {
              execution_type: "custom_binary",
              name: "custom-qnx-binary",
              baseline_binary: baselineBinary,
              candidate_binary: candidateBinary,
              baseline_args: customArgs,
              candidate_args: customArgs,
              inject_interferer: injectInterferer,
              deadline_us: deadlineUs,
              runs: 2,
              iterations: 45,
              warmup: 10,
            }
          : {
              execution_type: "reference",
              baseline_mode: "baseline",
              candidate_mode: candidateMode,
              inject_interferer: injectInterferer,
              deadline_us: deadlineUs,
              runs: 2,
              iterations: 45,
              warmup: 10,
            };
      const res = await fetch("/api/runs/execute", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      });
      const data = await res.json();
      if (!res.ok) {
        setRunError(data.error || "Live QNX execution failed");
      } else {
        setDetail(data);
        setSelectedId(data.report.run_id);
        await fetchIndex();
      }
    } catch (err) {
      setRunError(String(err));
    } finally {
      setRunningLive(false);
    }
  };

  const timelineData = useMemo(() => {
    if (!detail) return [];
    const base = detail.samples.baseline || [];
    const cand = detail.samples.candidate || [];
    const len = Math.max(base.length, cand.length);
    const out = [];
    for (let i = 0; i < len; i++) {
      out.push({
        job: i,
        baseline: base[i] ? Number(base[i].total_us.toFixed(1)) : null,
        candidate: cand[i] ? Number(cand[i].total_us.toFixed(1)) : null,
      });
    }
    return out;
