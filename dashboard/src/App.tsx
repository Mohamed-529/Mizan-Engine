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
