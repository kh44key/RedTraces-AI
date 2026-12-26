import { useEffect, useMemo, useState } from "react";
import { useInfiniteQuery, useQuery, useQueryClient } from "@tanstack/react-query";
import { AnimatePresence, motion } from "framer-motion";
import {
  Activity,
  Bell,
  Boxes,
  ChevronDown,
  ChevronRight,
  CircleDot,
  Clock3,
  Database,
  FileCode2,
  GitBranch,
  Hash,
  LayoutDashboard,
  LifeBuoy,
  Radio,
  Search,
  Send,
  ServerCrash,
  Settings,
  ShieldCheck,
  Moon,
  Sun,
  UsersRound,
  Wifi,
} from "lucide-react";
import { IntelligenceWorkspace, ManualRuleBuilder, SettingsWorkspace, type IntelligenceView } from "./IntelligenceViews";
import { DEMO_PENDING_RULES, DEMO_SCORED_IOCS } from "./advancedDemoData";
import { DEMO_MESSAGES, DEMO_STATS } from "./mockData";
import {
  DEMO_ARTIFACTS,
  DEMO_PUSH_LOG,
  DEMO_STORED_IOCS,
  type RuleArtifact,
  type SIEMPush,
  type StoredIOC,
} from "./featureDemoData";

const API_URL = (import.meta.env.VITE_API_URL || "http://localhost:8000").replace(
  /\/$/,
  "",
);
const DEMO_MODE =
  String(import.meta.env.VITE_DEMO_MODE || "").toLowerCase() === "true";
// Load the API's maximum page on first view so lower-volume sources (such as
// auto-discovery) remain visible alongside a Telegram backfill.
const PAGE_SIZE = 200;

type Message = {
  id: string;
  platform:
    | "telegram"
    | "discord"
    | "reddit"
    | "darkweb"
    | "autodiscovery";
  source: string;
  raw_text: string;
  author: string | null;
  url: string | null;
  collected_at: string;
  posted_at: string | null;
  metadata: Record<string, unknown>;
  attachments: Array<Record<string, string>>;
};

type MessagePage = {
  items: Message[];
  total: number;
  limit: number;
  offset: number;
};

type Stats = {
  total: number;
  last_hour: number;
  unique_channels: number;
};

type Layer2Metrics = {
  available: boolean;
  processed: number;
  accepted: number;
  rejected: number;
  languages: Record<string, number>;
  detectors: Record<string, number>;
  reasons: Record<string, number>;
  ai: { relevant: number; low_relevance: number };
  relevance_model: {
    enabled: boolean;
    available: boolean;
    auto_filter: boolean;
    scope: string;
    evaluation_domain: string;
    test_accuracy: number;
    test_relevant_precision: number;
    test_relevant_recall: number;
    test_macro_f1: number;
    test_rows: number;
  };
};

type IOC = { type: string; value: string };
type WorkspaceView =
  | "dashboard"
  | "signals"
  | "iocs"
  | "stix"
  | "rules"
  | "deployments"
  | "sources"
  | "settings"
  | IntelligenceView;

const IOC_LABELS: Record<string, string> = {
  sha256: "SHA-256",
  sha1: "SHA-1",
  md5: "MD5",
  urls: "URLs",
  ipv4: "IPv4",
  ipv6: "IPv6",
  domains: "Domains",
};

const PLATFORM_STYLES: Record<
  Message["platform"],
  { label: string; badge: string; icon: string }
> = {
  telegram: {
    label: "Telegram",
    badge: "bg-[#e8f4ff] text-[#1876a8]",
    icon: "bg-[#e8f4ff] text-[#1876a8]",
  },
  reddit: {
    label: "Reddit",
    badge: "bg-[#fff0e9] text-[#c64b18]",
    icon: "bg-[#fff0e9] text-[#c64b18]",
  },
  discord: {
    label: "Discord",
    badge: "bg-[#eeefff] text-[#5865c7]",
    icon: "bg-[#eeefff] text-[#5865c7]",
  },
  darkweb: {
    label: "Dark web",
    badge: "bg-[#f2ecf8] text-[#70459a]",
    icon: "bg-[#f2ecf8] text-[#70459a]",
  },
  autodiscovery: {
    label: "Discovery",
    badge: "bg-[#fff5d9] text-[#9b6b00]",
    icon: "bg-[#fff5d9] text-[#9b6b00]",
  },
};

function sourceLabel(message: Message): string {
  if (message.platform === "reddit") return `r/${message.source}`;
  if (message.platform === "discord") return `#${message.source}`;
  if (message.platform === "telegram") return `@${message.source}`;
  return message.source;
}

function messageIocs(message: Message): IOC[] {
  const raw = message.metadata.iocs;
  if (!raw || typeof raw !== "object" || Array.isArray(raw)) return [];
  return Object.entries(raw as Record<string, unknown>).flatMap(([type, values]) =>
    Array.isArray(values)
      ? values
          .filter((value): value is string => typeof value === "string")
          .map((value) => ({ type, value }))
      : [],
  );
}

async function getJson<T>(path: string): Promise<T> {
  const response = await fetch(`${API_URL}${path}`);
  if (!response.ok) throw new Error(`Request failed with ${response.status}`);
  return response.json() as Promise<T>;
}

function relativeTime(value: string): string {
  const seconds = Math.max(
    0,
    Math.floor((Date.now() - new Date(value).getTime()) / 1000),
  );
  if (seconds < 10) return "just now";
  if (seconds < 60) return `${seconds}s ago`;
  const minutes = Math.floor(seconds / 60);
  if (minutes < 60) return `${minutes}m ago`;
  const hours = Math.floor(minutes / 60);
  if (hours < 24) return `${hours}h ago`;
  return `${Math.floor(hours / 24)}d ago`;
}

function NavItem({
  icon: Icon,
  label,
  active = false,
  count,
  onClick,
}: {
  icon: typeof Activity;
  label: string;
  active?: boolean;
  count?: number;
  onClick?: () => void;
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      className={`nav-item ${active ? "nav-item-active" : ""}`}
    >
      <Icon size={17} strokeWidth={1.7} />
      <span>{label}</span>
      {count !== undefined && (
        <span className="ml-auto rounded-md bg-[#fee2e2] px-1.5 py-0.5 font-mono text-[9px] font-semibold text-[#c1121f]">
          {count}
        </span>
      )}
    </button>
  );
}

function StatCard({
  label,
  value,
  detail,
  icon: Icon,
  primary = false,
}: {
  label: string;
  value: number;
  detail: string;
  icon: typeof Activity;
  primary?: boolean;
}) {
  return (
    <section
      className={`rounded-[22px] border p-5 ${
        primary
          ? "border-[#991b1b] bg-gradient-to-br from-[#7f1d1d] to-[#dc2626] text-white shadow-[0_16px_30px_rgba(153,27,27,0.20)]"
          : "border-[#f0dfe1] bg-white text-[#231113]"
      }`}
    >
      <div className="flex items-center justify-between">
        <p className={`text-[13px] font-semibold ${primary ? "text-white/85" : ""}`}>
          {label}
        </p>
        <span
          className={`grid h-8 w-8 place-items-center rounded-full ${
            primary ? "bg-white text-[#991b1b]" : "border border-[#ead5d8]"
          }`}
        >
          <Icon size={14} strokeWidth={1.8} />
        </span>
      </div>
      <p className="mt-4 text-[34px] font-semibold leading-none tracking-[-0.05em]">
        {value.toLocaleString()}
      </p>
      <p
        className={`mt-3 text-[10px] ${
          primary ? "text-[#fecaca]" : "text-[#977177]"
        }`}
      >
        {detail}
      </p>
    </section>
  );
}

function MessageRow({ message }: { message: Message }) {
  const [expanded, setExpanded] = useState(false);
  const iocs = messageIocs(message);
  const timestamp = message.posted_at || message.collected_at;
  const longMessage = message.raw_text.length > 230;
  const body =
    longMessage && !expanded
      ? `${message.raw_text.slice(0, 230).trim()}…`
      : message.raw_text;
  const platformStyle = PLATFORM_STYLES[message.platform];
  const noiseMetadata = message.metadata.noise && typeof message.metadata.noise === "object"
    ? message.metadata.noise as Record<string, unknown>
    : {};
  const aiLabel = noiseMetadata.relevance_label;

  return (
    <motion.article
      layout
      initial={{ opacity: 0, y: -10 }}
      animate={{ opacity: 1, y: 0 }}
      exit={{ opacity: 0 }}
      transition={{ duration: 0.24 }}
      className="group border-b border-[#f0dfe1] px-1 py-5 last:border-b-0"
    >
      <div className="flex gap-3.5">
        <div
          className={`grid h-10 w-10 shrink-0 place-items-center rounded-xl ${platformStyle.icon}`}
        >
          <Radio size={17} strokeWidth={1.8} />
        </div>
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex min-w-0 items-center gap-2">
              <h3 className="truncate text-[13px] font-semibold text-[#17221c]">
                {sourceLabel(message)}
              </h3>
              <span
                className={`rounded-md px-1.5 py-0.5 text-[8px] font-semibold uppercase tracking-[0.1em] ${platformStyle.badge}`}
              >
                {platformStyle.label}
              </span>
            </div>
            <time
              dateTime={timestamp}
              title={new Date(timestamp).toLocaleString()}
              className="shrink-0 text-[10px] text-[#a18488]"
            >
              {relativeTime(timestamp)}
            </time>
          </div>

          <p className="mt-2 whitespace-pre-wrap break-words text-[12px] leading-[1.7] text-[#5b3a40]">
            {body || <span className="italic text-[#b69da0]">Media only</span>}
          </p>

          <div className="mt-3 flex flex-wrap items-center gap-2">
            <span className="inline-flex items-center gap-1 font-mono text-[9px] text-[#a98f93]">
              <Hash size={9} />
              {String(message.metadata.message_id ?? message.id)}
            </span>
            {message.author && (
              <span className="text-[9px] text-[#a98f93]">by {message.author}</span>
            )}
            {iocs.length > 0 && (
              <span className="inline-flex items-center gap-1 rounded-md bg-[#fff0f0] px-2 py-1 text-[9px] font-semibold text-[#b42332]">
                <ShieldCheck size={10} />
                {iocs.length} fetched IOC{iocs.length === 1 ? "" : "s"}
              </span>
            )}
            {(aiLabel === "relevant" || aiLabel === "low_relevance") && (
              <span className={`rounded-md px-2 py-1 text-[9px] font-semibold ${aiLabel === "relevant" ? "bg-[#ecfdf3] text-[#167449]" : "bg-[#f4f4f5] text-[#71717a]"}`}>
                AI triage: {aiLabel === "relevant" ? "relevant" : "review / low relevance"}
              </span>
            )}
          </div>

          {iocs.length > 0 && (
            <div className="mt-3 flex flex-wrap gap-1.5">
              {iocs.slice(0, expanded ? iocs.length : 4).map((ioc) => (
                <span
                  key={`${ioc.type}:${ioc.value}`}
                  title={ioc.value}
                  className="max-w-full truncate rounded-lg border border-[#efdfe1] bg-[#fffafa] px-2 py-1 font-mono text-[8px] text-[#705257]"
                >
                  <b className="mr-1 font-medium text-[#c1121f]">
                    {IOC_LABELS[ioc.type] || ioc.type}
                  </b>
                  {ioc.value}
                </span>
              ))}
              {!expanded && iocs.length > 4 && (
                <span className="px-1 py-1 text-[9px] text-[#a18488]">
                  +{iocs.length - 4} more
                </span>
              )}
            </div>
          )}

          {longMessage && (
            <button
              type="button"
              onClick={() => setExpanded((value) => !value)}
              className="mt-3 inline-flex items-center gap-1 text-[10px] font-semibold text-[#c1121f]"
            >
              {expanded ? "Show less" : "Read full message"}
              <ChevronDown
                size={11}
                className={`transition ${expanded ? "rotate-180" : ""}`}
              />
            </button>
          )}
        </div>
      </div>
    </motion.article>
  );
}

export default function App() {
  const queryClient = useQueryClient();
  const [workspaceView, setWorkspaceView] = useState<WorkspaceView>("dashboard");
  const [theme, setTheme] = useState<"light" | "dark">(() => {
    const saved = window.localStorage.getItem("redtraces-theme");
    if (saved === "light" || saved === "dark") return saved;
    return window.matchMedia("(prefers-color-scheme: dark)").matches
      ? "dark"
      : "light";
  });
  const [liveMessages, setLiveMessages] = useState<Message[]>([]);
  const [selectedChannel, setSelectedChannel] = useState("all");
  const [search, setSearch] = useState("");
  const [iocOnly, setIocOnly] = useState(false);
  const [streamOnline, setStreamOnline] = useState(DEMO_MODE);
  const [, setClock] = useState(0);

  const history = useInfiniteQuery({
    queryKey: ["messages", "all"],
    initialPageParam: 0,
    queryFn: ({ pageParam }) =>
      getJson<MessagePage>(
        `/api/messages?limit=${PAGE_SIZE}&offset=${pageParam}`,
      ),
    getNextPageParam: (lastPage) => {
      const next = lastPage.offset + lastPage.items.length;
      return next < lastPage.total ? next : undefined;
    },
    enabled: !DEMO_MODE,
  });

  const stats = useQuery({
    queryKey: ["stats", "all"],
    queryFn: () => getJson<Stats>("/api/stats"),
    refetchInterval: 15_000,
    enabled: !DEMO_MODE,
  });

  const layer2 = useQuery({
    queryKey: ["layer2-metrics"],
    queryFn: () => getJson<Layer2Metrics>("/api/layer2/metrics"),
    refetchInterval: 15_000,
    enabled: !DEMO_MODE,
  });

  const storedIocsQuery = useQuery({
    queryKey: ["intelligence", "iocs"],
    queryFn: () => getJson<{ items: StoredIOC[]; total: number }>("/api/intelligence/iocs?limit=250"),
    enabled: !DEMO_MODE,
  });

  const artifactsQuery = useQuery({
    queryKey: ["artifacts"],
    queryFn: () => getJson<{ items: RuleArtifact[] }>("/api/artifacts"),
    enabled: !DEMO_MODE,
  });

  const pushLogQuery = useQuery({
    queryKey: ["siem", "push-log"],
    queryFn: () => getJson<{ items: SIEMPush[] }>("/api/siem/push-log?limit=100"),
    refetchInterval: 15_000,
    enabled: !DEMO_MODE,
  });

  useEffect(() => {
    const timer = window.setInterval(() => setClock((value) => value + 1), 30_000);
    return () => window.clearInterval(timer);
  }, []);

  useEffect(() => {
    document.documentElement.classList.toggle("dark", theme === "dark");
    document.documentElement.style.colorScheme = theme;
    window.localStorage.setItem("redtraces-theme", theme);
  }, [theme]);

  useEffect(() => {
    if (DEMO_MODE) return;
    const stream = new EventSource(`${API_URL}/api/messages/stream`);
    stream.onopen = () => setStreamOnline(true);
    stream.onerror = () => setStreamOnline(false);
    stream.addEventListener("message", (event) => {
      const incoming = JSON.parse((event as MessageEvent).data) as Message;
      setLiveMessages((current) => [
        incoming,
        ...current.filter((message) => message.id !== incoming.id),
      ]);
      void queryClient.invalidateQueries({ queryKey: ["stats", "all"] });
      void queryClient.invalidateQueries({ queryKey: ["layer2-metrics"] });
    });
    return () => stream.close();
  }, [queryClient]);

  useEffect(() => {
    if (!DEMO_MODE) return;
    let index = 0;
    const timer = window.setInterval(() => {
      const seed = DEMO_MESSAGES[index % DEMO_MESSAGES.length] as Message;
      const now = new Date().toISOString();
      setLiveMessages((current) => [
        { ...seed, id: `demo-live-${Date.now()}`, collected_at: now, posted_at: now, metadata: { ...seed.metadata, simulated_live: true } },
        ...current,
      ].slice(0, 10));
      index += 1;
    }, 12_000);
    return () => window.clearInterval(timer);
  }, []);

  const messages = useMemo(() => {
    if (DEMO_MODE) return [...liveMessages, ...(DEMO_MESSAGES as Message[])];
    const historical = history.data?.pages.flatMap((page) => page.items) ?? [];
    const seen = new Set<string>();
    return [...liveMessages, ...historical].filter((message) => {
      if (seen.has(message.id)) return false;
      seen.add(message.id);
      return true;
    });
  }, [history.data, liveMessages]);

  const displayedStats = DEMO_MODE ? DEMO_STATS : stats.data;
  const storedIocs = DEMO_MODE
    ? DEMO_STORED_IOCS
    : storedIocsQuery.data?.items ?? [];
  const artifacts = DEMO_MODE
    ? DEMO_ARTIFACTS
    : artifactsQuery.data?.items ?? [];
  const pushLog = DEMO_MODE
    ? DEMO_PUSH_LOG
    : pushLogQuery.data?.items ?? [];
  const stixArtifacts = artifacts.filter((artifact) => artifact.artifact_type === "stix");
  const ruleArtifacts = artifacts.filter((artifact) => artifact.artifact_type !== "stix");
  const channels = useMemo(
    () => [...new Set(messages.map((message) => message.source))].sort(),
    [messages],
  );
  const allIocs = useMemo(() => messages.flatMap(messageIocs), [messages]);
  const iocDistribution = useMemo(() => {
    const counts = new Map<string, number>();
    allIocs.forEach((ioc) => counts.set(ioc.type, (counts.get(ioc.type) || 0) + 1));
    return [...counts.entries()].sort((a, b) => b[1] - a[1]);
  }, [allIocs]);
  const maxIocCount = Math.max(1, ...iocDistribution.map(([, count]) => count));
  const iocRows = useMemo(
    () =>
      messages.flatMap((message) =>
        messageIocs(message).map((ioc) => ({
          ...ioc,
          messageId: message.id,
          platform: message.platform,
          source: message.source,
          timestamp: message.posted_at || message.collected_at,
        })),
      ),
    [messages],
  );
  const sourceRows = useMemo(() => {
    const rows = new Map<
      string,
      {
        platform: Message["platform"];
        source: string;
        messages: number;
        iocs: number;
        lastSeen: string;
      }
    >();
    messages.forEach((message) => {
      const key = `${message.platform}:${message.source}`;
      const timestamp = message.posted_at || message.collected_at;
      const current = rows.get(key);
      if (!current) {
        rows.set(key, {
          platform: message.platform,
          source: message.source,
          messages: 1,
          iocs: messageIocs(message).length,
          lastSeen: timestamp,
        });
        return;
      }
      current.messages += 1;
      current.iocs += messageIocs(message).length;
      if (new Date(timestamp) > new Date(current.lastSeen)) current.lastSeen = timestamp;
    });
    return [...rows.values()].sort(
      (a, b) => new Date(b.lastSeen).getTime() - new Date(a.lastSeen).getTime(),
    );
  }, [messages]);

  const visibleMessages = messages.filter((message) => {
    const matchesChannel =
      selectedChannel === "all" || message.source === selectedChannel;
    const needle = search.trim().toLowerCase();
    const matchesSearch =
      !needle ||
      message.raw_text.toLowerCase().includes(needle) ||
      message.source.toLowerCase().includes(needle) ||
      messageIocs(message).some((ioc) => ioc.value.toLowerCase().includes(needle));
    return matchesChannel && matchesSearch && (!iocOnly || messageIocs(message).length > 0);
  });
  const normalizedSearch = search.trim().toLowerCase();
  const visibleIocRows = iocRows.filter(
    (ioc) =>
      !normalizedSearch ||
      ioc.value.toLowerCase().includes(normalizedSearch) ||
      ioc.type.toLowerCase().includes(normalizedSearch) ||
      ioc.source.toLowerCase().includes(normalizedSearch) ||
      ioc.platform.toLowerCase().includes(normalizedSearch),
  );
  const visibleSourceRows = sourceRows.filter(
    (source) =>
      !normalizedSearch ||
      source.source.toLowerCase().includes(normalizedSearch) ||
      source.platform.toLowerCase().includes(normalizedSearch),
  );
  const visibleStoredIocs = storedIocs.filter(
    (ioc) =>
      !normalizedSearch ||
      ioc.ioc_value.toLowerCase().includes(normalizedSearch) ||
      ioc.ioc_type.toLowerCase().includes(normalizedSearch) ||
      (ioc.source_id || "").toLowerCase().includes(normalizedSearch),
  );
  const visibleRuleArtifacts = ruleArtifacts.filter(
    (artifact) =>
      !normalizedSearch ||
      artifact.name.toLowerCase().includes(normalizedSearch) ||
      artifact.artifact_type.toLowerCase().includes(normalizedSearch) ||
      artifact.status.toLowerCase().includes(normalizedSearch),
  );
  const visiblePushLog = pushLog.filter(
    (entry) =>
      !normalizedSearch ||
      entry.siem_type.toLowerCase().includes(normalizedSearch) ||
      entry.artifact_type.toLowerCase().includes(normalizedSearch) ||
      entry.status.toLowerCase().includes(normalizedSearch) ||
      entry.message.toLowerCase().includes(normalizedSearch),
  );

  return (
    <div className="red-theme min-h-screen bg-[#f8f4f4] p-2 text-[#2b1115] sm:p-4">
      <div className="mx-auto flex min-h-[calc(100vh-16px)] max-w-[1560px] overflow-hidden rounded-[28px] border border-white/80 bg-[#fcf8f8] shadow-[0_24px_70px_rgba(82,25,32,0.12)] sm:min-h-[calc(100vh-32px)]">
        <aside className="hidden w-[224px] shrink-0 flex-col border-r border-[#f0e2e4] bg-[#fffafa] px-4 py-6 lg:flex">
          <div className="flex items-center gap-2.5 px-2">
            <span className="grid h-9 w-9 place-items-center rounded-xl bg-[#c1121f] text-white shadow-[0_8px_18px_rgba(193,18,31,0.24)]">
              <CircleDot size={18} />
            </span>
            <div>
              <p className="text-[15px] font-semibold tracking-[-0.02em]">RedTraces</p>
              <p className="text-[8px] uppercase tracking-[0.18em] text-[#ab8d92]">
                CTI workspace
              </p>
            </div>
          </div>

          <p className="mb-2 mt-10 px-2 text-[9px] font-medium uppercase tracking-[0.16em] text-[#b99da1]">
            Workspace
          </p>
          <nav className="space-y-1">
            <NavItem
              icon={LayoutDashboard}
              label="Dashboard"
              active={workspaceView === "dashboard"}
              onClick={() => setWorkspaceView("dashboard")}
            />
            <NavItem
              icon={Radio}
              label="Live signals"
              count={messages.length}
              active={workspaceView === "signals"}
              onClick={() => setWorkspaceView("signals")}
            />
            <NavItem
              icon={ShieldCheck}
              label="IOC explorer"
              count={allIocs.length}
              active={workspaceView === "iocs"}
              onClick={() => setWorkspaceView("iocs")}
            />
            <NavItem
              icon={Boxes}
              label="STIX store"
              count={storedIocs.length}
              active={workspaceView === "stix"}
              onClick={() => setWorkspaceView("stix")}
            />
            <NavItem
              icon={FileCode2}
              label="Rule library"
              count={ruleArtifacts.length}
              active={workspaceView === "rules"}
              onClick={() => setWorkspaceView("rules")}
            />
            <NavItem
              icon={Send}
              label="SIEM deployments"
              count={pushLog.length}
              active={workspaceView === "deployments"}
              onClick={() => setWorkspaceView("deployments")}
            />
            <NavItem
              icon={Database}
              label="Sources"
              active={workspaceView === "sources"}
              onClick={() => setWorkspaceView("sources")}
            />
            <NavItem icon={Activity} label="Confidence feed" count={DEMO_SCORED_IOCS.length} active={workspaceView === "confidence"} onClick={() => setWorkspaceView("confidence")} />
            <NavItem icon={ShieldCheck} label="ATT&CK heatmap" active={workspaceView === "attack"} onClick={() => setWorkspaceView("attack")} />
            <NavItem icon={GitBranch} label="Campaign graph" active={workspaceView === "campaigns"} onClick={() => setWorkspaceView("campaigns")} />
            <NavItem icon={ShieldCheck} label="False-flag review" active={workspaceView === "falseflag"} onClick={() => setWorkspaceView("falseflag")} />
            <NavItem icon={Clock3} label="Review queue" count={DEMO_PENDING_RULES.length} active={workspaceView === "review"} onClick={() => setWorkspaceView("review")} />
            <NavItem icon={FileCode2} label="Weekly report" active={workspaceView === "report"} onClick={() => setWorkspaceView("report")} />
          </nav>

          <p className="mb-2 mt-8 px-2 text-[9px] font-medium uppercase tracking-[0.16em] text-[#b99da1]">
            Channels
          </p>
          <div className="max-h-[270px] space-y-1 overflow-y-auto">
            <button
              type="button"
              onClick={() => setSelectedChannel("all")}
              className={`channel-button ${selectedChannel === "all" ? "channel-active" : ""}`}
            >
              <span>All channels</span>
              <span>{messages.length}</span>
            </button>
            {channels.map((channel) => (
              <button
                type="button"
                key={channel}
                onClick={() => setSelectedChannel(channel)}
                className={`channel-button ${selectedChannel === channel ? "channel-active" : ""}`}
              >
                <span className="truncate">@{channel}</span>
                <span>
                  {messages.filter((message) => message.source === channel).length}
                </span>
              </button>
            ))}
          </div>

          <div className="mt-auto">
            <div className="mb-4 rounded-[18px] bg-[#2b1115] p-4 text-white">
              <div className="flex items-center gap-2 text-[10px] text-white/65">
                <Wifi size={12} />
                Collector status
              </div>
              <p className="mt-2 text-[13px] font-semibold">
                {DEMO_MODE ? "Demo workspace" : streamOnline ? "Stream online" : "Reconnecting"}
              </p>
              <div className="mt-3 h-1.5 overflow-hidden rounded-full bg-white/10">
                <div className="h-full w-[78%] rounded-full bg-[#fb7185]" />
              </div>
            </div>
            <NavItem icon={Settings} label="Settings" active={workspaceView === "settings"} onClick={() => setWorkspaceView("settings")} />
            <NavItem icon={LifeBuoy} label="Help center" />
          </div>
        </aside>

        <div className="min-w-0 flex-1 p-3 sm:p-4">
          <header className="flex h-[72px] items-center gap-3 rounded-[20px] bg-white px-4 shadow-[0_4px_18px_rgba(25,43,33,0.025)] sm:px-5">
            <div className="relative max-w-[430px] flex-1">
              <Search
                size={16}
                className="absolute left-3 top-1/2 -translate-y-1/2 text-[#a5878c]"
              />
              <input
                value={search}
                onChange={(event) => setSearch(event.target.value)}
                placeholder="Search signals, sources or IOCs"
                aria-label="Search signals"
                className="h-10 w-full rounded-xl bg-[#fff9f9] pl-9 pr-3 text-[11px] outline-none placeholder:text-[#b79ca1] focus:ring-2 focus:ring-[#c1121f]/15"
              />
            </div>
            <div className="ml-auto flex items-center gap-2">
              <button
                type="button"
                onClick={() =>
                  setTheme((current) => (current === "light" ? "dark" : "light"))
                }
                aria-label={`Switch to ${theme === "light" ? "dark" : "light"} theme`}
                title={`Switch to ${theme === "light" ? "dark" : "light"} theme`}
                className="grid h-10 w-10 place-items-center rounded-xl border border-[#edf0ee] text-[#506057] transition hover:bg-[#f6f8f7]"
              >
                {theme === "light" ? <Moon size={16} /> : <Sun size={16} />}
              </button>
              <button
                type="button"
                aria-label="Notifications"
                className="grid h-10 w-10 place-items-center rounded-xl border border-[#f0dfe1] text-[#67474d]"
              >
                <Bell size={15} />
              </button>
              <div className="hidden items-center gap-2.5 border-l border-[#f0dfe1] pl-3 sm:flex">
                <span className="grid h-9 w-9 place-items-center rounded-full bg-[#ffe4e6] text-[12px] font-semibold text-[#c1121f]">
                  RT
                </span>
                <div>
                  <p className="text-[11px] font-semibold">Threat Analyst</p>
                  <p className="text-[9px] text-[#ac9095]">
                    {DEMO_MODE ? "Demo environment" : "Live environment"}
                  </p>
                </div>
              </div>
            </div>
          </header>

          <nav className="mt-3 flex gap-2 overflow-x-auto pb-1 lg:hidden" aria-label="Workspace views">
            {[
              ["dashboard", "Dashboard"],
              ["signals", "Signals"],
              ["iocs", "IOCs"],
              ["stix", "STIX"],
              ["rules", "Rules"],
              ["deployments", "Deployments"],
              ["sources", "Sources"],
              ["confidence", "Confidence"],
              ["attack", "ATT&CK"],
              ["campaigns", "Campaigns"],
              ["falseflag", "False-flag review"],
              ["review", "Review queue"],
              ["report", "Weekly report"],
              ["settings", "Settings"],
            ].map(([view, label]) => (
              <button
                type="button"
                key={view}
                onClick={() => setWorkspaceView(view as WorkspaceView)}
                className={`shrink-0 rounded-xl px-3 py-2 text-[9px] font-semibold transition ${
                  workspaceView === view
                    ? "bg-[#167449] text-white"
                    : "border border-[#edf0ee] bg-white text-[#65746c]"
                }`}
              >
                {label}
              </button>
            ))}
          </nav>

          {workspaceView === "dashboard" && (
          <main className="px-1 pb-3 pt-6 sm:px-2">
            <div className="mb-5 flex flex-col justify-between gap-4 sm:flex-row sm:items-end">
              <div>
                <p className="text-[10px] font-semibold uppercase tracking-[0.15em] text-[#c1121f]">
                  Intelligence overview
                </p>
                <h1 className="mt-1 text-[30px] font-semibold tracking-[-0.045em]">
                  Security dashboard
                </h1>
                <p className="mt-1 text-[11px] text-[#a6878c]">
                  Monitor incoming signals and extracted indicators in one place.
                </p>
              </div>
              <button
                type="button"
                onClick={() => setIocOnly((value) => !value)}
                aria-pressed={iocOnly}
                className={`inline-flex h-10 items-center justify-center gap-2 rounded-xl px-4 text-[11px] font-semibold transition ${
                  iocOnly
                    ? "bg-[#c1121f] text-white shadow-[0_8px_18px_rgba(22,116,73,0.18)]"
                    : "border border-[#e7cfd3] bg-white text-[#5b3a40]"
                }`}
              >
                <ShieldCheck size={14} />
                {iocOnly ? "Showing fetched IOCs" : "Fetched IOCs only"}
              </button>
            </div>

            <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
              <StatCard
                label="Total signals"
                value={displayedStats?.total ?? 0}
                detail="All normalized messages"
                icon={Activity}
                primary
              />
              <StatCard
                label="Last 60 minutes"
                value={displayedStats?.last_hour ?? 0}
                detail="Recently collected"
                icon={Clock3}
              />
              <StatCard
                label="Active channels"
                value={displayedStats?.unique_channels ?? 0}
                detail="Unique monitored sources"
                icon={UsersRound}
              />
              <StatCard
                label="Fetched IOCs"
                value={allIocs.length}
                detail="From currently loaded signals"
                icon={ShieldCheck}
              />
            </div>

            <section className="mt-3 rounded-[22px] border border-[#f0dfe1] bg-white p-5">
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div>
                  <h2 className="text-[14px] font-semibold">Layer 2 · Noise filtering</h2>
                  <p className="mt-1 text-[10px] text-[#a18488]">
                    Decisions are made before a signal enters the live feed.
                  </p>
                </div>
                <span
                  className={`rounded-lg px-2.5 py-1 text-[8px] font-semibold uppercase tracking-[0.1em] ${
                    layer2.data?.available
                      ? "bg-[#fff1f2] text-[#c1121f]"
                      : "bg-[#f5f3f4] text-[#997d82]"
                  }`}
                >
                  {layer2.data?.available ? "Live counters" : "Connecting"}
                </span>
              </div>
              <div className="mt-4 grid gap-2 sm:grid-cols-3">
                {[
                  ["Processed", layer2.data?.processed ?? 0, "Evaluated by Layer 2"],
                  ["Accepted", layer2.data?.accepted ?? 0, "Passed into the dashboard"],
                  ["Filtered", layer2.data?.rejected ?? 0, "Noise or duplicate removed"],
                ].map(([label, value, detail]) => (
                  <div key={String(label)} className="rounded-xl bg-[#fff7f7] p-3">
                    <p className="text-[9px] font-medium text-[#977177]">{label}</p>
                    <p className="mt-1 text-[20px] font-semibold tracking-[-0.04em]">
                      {Number(value).toLocaleString()}
                    </p>
                    <p className="mt-1 text-[8px] text-[#a18488]">{detail}</p>
                  </div>
                ))}
              </div>
              <div className="mt-4 flex flex-wrap gap-2 text-[9px]">
                <span className="rounded-md border border-[#efdfe1] bg-[#fffafa] px-2 py-1 text-[#705257]">
                  FastText language detection: {layer2.data?.detectors.fasttext_lid176 ?? 0}
                </span>
                <span className="rounded-md border border-[#efdfe1] bg-[#fffafa] px-2 py-1 text-[#705257]">
                  MinHash/LSH near duplicates: {layer2.data?.reasons.near_duplicate ?? 0}
                </span>
                <span className="rounded-md border border-[#efdfe1] bg-[#fffafa] px-2 py-1 text-[#705257]">
                  Redis 24h cache duplicates: {layer2.data?.reasons.duplicate_cache ?? 0}
                </span>
                <span className="rounded-md border border-[#efdfe1] bg-[#fffafa] px-2 py-1 text-[#705257]">
                  AI triage: {layer2.data?.relevance_model?.available ? "English pilot active · review aid" : "model unavailable"}
                </span>
              </div>
              <div className="mt-3 rounded-xl border border-[#efdfe1] bg-[#fffafa] p-3 text-[9px] leading-5 text-[#705257]">
                <p className="font-semibold text-[#231113]">English CTI relevance pilot · {layer2.data?.relevance_model?.auto_filter ? "automatic filtering enabled" : "advisory only; no automatic AI rejection"}</p>
                <p className="mt-1">Held-out report-sentence test ({layer2.data?.relevance_model?.test_rows ?? 0} rows): accuracy {((layer2.data?.relevance_model?.test_accuracy ?? 0) * 100).toFixed(1)}%, relevant precision {((layer2.data?.relevance_model?.test_relevant_precision ?? 0) * 100).toFixed(1)}%, relevant recall {((layer2.data?.relevance_model?.test_relevant_recall ?? 0) * 100).toFixed(1)}%, macro-F1 {((layer2.data?.relevance_model?.test_macro_f1 ?? 0) * 100).toFixed(1)}%.</p>
                <p>Scope: {layer2.data?.relevance_model?.evaluation_domain ?? "metrics unavailable"}. These are not Telegram/forum accuracy claims.</p>
                <p>Live model decisions recorded: {layer2.data?.ai?.relevant ?? 0} relevant · {layer2.data?.ai?.low_relevance ?? 0} low-relevance. English only; other languages are not scored.</p>
              </div>
            </section>

            <section className="mt-3 rounded-[22px] border border-[#edf0ee] bg-white p-5">
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div>
                  <h2 className="text-[14px] font-semibold">Intelligence automation pipeline</h2>
                  <p className="mt-1 text-[10px] text-[#91a098]">
                    From collected content to deployment-ready detections
                  </p>
                </div>
                <span className="rounded-lg bg-[#edf7f1] px-2.5 py-1.5 text-[8px] font-semibold uppercase tracking-[0.1em] text-[#167449]">
                  End-to-end ready
                </span>
              </div>
              <div className="mt-5 grid gap-2 sm:grid-cols-3 xl:grid-cols-6">
                {[
                  ["01", "Collect", `${messages.length} signals`],
                  ["02", "Extract", `${allIocs.length} IOCs`],
                  ["03", "STIX 2.1", `${stixArtifacts.length} bundles`],
                  ["04", "IOC store", `${storedIocs.length} unique`],
                  ["05", "Rules", `${ruleArtifacts.length} artifacts`],
                  ["06", "Deploy", `${pushLog.length} attempts`],
                ].map(([number, label, detail], index) => (
                  <div key={number} className="relative rounded-2xl border border-[#e7ebe8] bg-[#f8faf9] p-4">
                    <p className="font-mono text-[8px] font-semibold text-[#167449]">{number}</p>
                    <p className="mt-3 text-[11px] font-semibold text-[#425149]">{label}</p>
                    <p className="mt-1 text-[8px] text-[#91a098]">{detail}</p>
                    {index < 5 && (
                      <ChevronRight className="absolute -right-2.5 top-1/2 z-10 hidden -translate-y-1/2 rounded-full bg-white text-[#a3ada7] xl:block" size={18} />
                    )}
                  </div>
                ))}
              </div>
            </section>

            <div className="mt-3 grid gap-3 xl:grid-cols-12">
              <section className="rounded-[22px] border border-[#f0dfe1] bg-white p-5 xl:col-span-8">
                <div className="flex items-center justify-between gap-3">
                  <div>
                    <h2 className="text-[14px] font-semibold">Live signal feed</h2>
                    <p className="mt-1 text-[10px] text-[#a18488]">
                      {selectedChannel === "all"
                        ? DEMO_MODE
                          ? "Synthetic Telegram, Reddit and Discord intelligence"
                          : "All monitored collection sources"
                        : `Filtered to ${selectedChannel}`}
                    </p>
                  </div>
                  <span className="inline-flex items-center gap-1.5 rounded-lg bg-[#fff1f2] px-2.5 py-1.5 text-[9px] font-semibold text-[#c1121f]">
                    <span className="h-1.5 w-1.5 animate-pulse rounded-full bg-[#e11d48]" />
                    {visibleMessages.length} visible
                  </span>
                </div>

                {!DEMO_MODE && history.isError ? (
                  <div className="grid min-h-60 place-items-center text-center">
                    <div>
                      <ServerCrash className="mx-auto text-[#cbb5b9]" size={24} />
                      <p className="mt-3 text-[12px] font-semibold">Feed unavailable</p>
                      <button
                        type="button"
                        onClick={() => void history.refetch()}
                        className="mt-2 text-[10px] font-semibold text-[#c1121f]"
                      >
                        Retry connection
                      </button>
                    </div>
                  </div>
                ) : (
                  <div className="mt-3">
                    <AnimatePresence initial={false}>
                      {visibleMessages.map((message) => (
                        <MessageRow key={message.id} message={message} />
                      ))}
                    </AnimatePresence>
                    {!DEMO_MODE && history.isLoading && (
                      <div className="space-y-3 py-4">
                        {[0, 1, 2].map((item) => (
                          <div
                            key={item}
                            className="h-28 animate-pulse rounded-xl bg-[#fff7f7]"
                          />
                        ))}
                      </div>
                    )}
                    {(!history.isLoading || DEMO_MODE) &&
                      visibleMessages.length === 0 && (
                        <div className="grid min-h-52 place-items-center text-center">
                          <div>
                            <Radio className="mx-auto text-[#cfb7bb]" size={22} />
                            <p className="mt-3 text-[11px] text-[#96787d]">
                              No signals match this view
                            </p>
                          </div>
                        </div>
                      )}
                    {!DEMO_MODE && history.hasNextPage && (
                      <button
                        type="button"
                        disabled={history.isFetchingNextPage}
                        onClick={() => void history.fetchNextPage()}
                        className="mt-4 w-full rounded-xl border border-[#eedee0] py-2.5 text-[10px] font-semibold text-[#705257]"
                      >
                        {history.isFetchingNextPage
                          ? "Loading archive…"
                          : "Load older signals"}
                      </button>
                    )}
                  </div>
                )}
              </section>

              <div className="space-y-3 xl:col-span-4">
                <section className="rounded-[22px] border border-[#f0dfe1] bg-white p-5">
                  <div className="flex items-center justify-between">
                    <div>
                      <h2 className="text-[14px] font-semibold">IOC overview</h2>
                      <p className="mt-1 text-[10px] text-[#a18488]">
                        Indicator composition
                      </p>
                    </div>
                    <span className="grid h-8 w-8 place-items-center rounded-full border border-[#e1e6e3]">
                      <ChevronRight size={14} />
                    </span>
                  </div>
                  <div className="mt-5 flex items-center gap-5">
                    <div
                      className="relative grid h-28 w-28 shrink-0 place-items-center rounded-full"
                      style={{
                        background: `conic-gradient(#c1121f 0 68%, #ffe4e6 68% 82%, #f4e7e8 82% 100%)`,
                      }}
                    >
                      <div className="grid h-[76px] w-[76px] place-items-center rounded-full bg-white text-center">
                        <div>
                          <p className="text-[24px] font-semibold leading-none tracking-[-0.05em]">
                            {allIocs.length}
                          </p>
                          <p className="mt-1 text-[8px] text-[#ab8d92]">Extracted</p>
                        </div>
                      </div>
                    </div>
                    <div className="min-w-0 flex-1 space-y-3">
                      {iocDistribution.slice(0, 4).map(([type, count]) => (
                        <div key={type}>
                          <div className="mb-1 flex justify-between text-[9px]">
                            <span className="text-[#806267]">
                              {IOC_LABELS[type] || type}
                            </span>
                            <span className="font-semibold">{count}</span>
                          </div>
                          <div className="h-1.5 rounded-full bg-[#edf1ef]">
                            <div
                              className="h-full rounded-full bg-[#e11d48]"
                              style={{ width: `${(count / maxIocCount) * 100}%` }}
                            />
                          </div>
                        </div>
                      ))}
                      {iocDistribution.length === 0 && (
                        <p className="text-[10px] text-[#a18488]">
                          No IOCs in this view yet.
                        </p>
                      )}
                    </div>
                  </div>
                </section>

                <section className="rounded-[22px] border border-[#f0dfe1] bg-white p-5">
                  <div className="flex items-center justify-between">
                    <div>
                      <h2 className="text-[14px] font-semibold">Source health</h2>
                      <p className="mt-1 text-[10px] text-[#a18488]">
                        Collector connectivity
                      </p>
                    </div>
                    <span className="rounded-lg bg-[#fff1f2] px-2 py-1 text-[8px] font-semibold uppercase tracking-[0.1em] text-[#c1121f]">
                      {DEMO_MODE ? "Demo" : "Live"}
                    </span>
                  </div>
                  <div className="mt-5 space-y-4">
                    {[
                      ["Telegram", "Streaming", true],
                      ["Discord", DEMO_MODE ? "Sample mode" : "Streaming", true],
                      ["Reddit", DEMO_MODE ? "Sample mode" : "Polling", true],
                      ["Auto-discovery", DEMO_MODE ? "Sample mode" : "Scheduled", true],
                      ["Dark web", DEMO_MODE ? "Sample mode" : "Tor routed", DEMO_MODE],
                    ].map(([name, detail, online]) => (
                      <div key={String(name)} className="flex items-center gap-3">
                        <span
                          className={`grid h-8 w-8 place-items-center rounded-lg ${
                            online
                              ? "bg-[#fff1f2] text-[#c1121f]"
                              : "bg-[#f2f3f2] text-[#9aa49e]"
                          }`}
                        >
                          <Database size={13} />
                        </span>
                        <div className="min-w-0 flex-1">
                          <p className="text-[11px] font-semibold">{name}</p>
                          <p className="text-[9px] text-[#98a39d]">{detail}</p>
                        </div>
                        <span
                          className={`h-2 w-2 rounded-full ${
                            online ? "bg-[#f43f5e]" : "bg-[#cfb9bd]"
                          }`}
                        />
                      </div>
                    ))}
                  </div>
                </section>
              </div>
            </div>
          </main>
          )}

          {workspaceView === "signals" && (
            <main className="px-1 pb-3 pt-6 sm:px-2">
              <div className="mb-5 flex flex-col justify-between gap-4 sm:flex-row sm:items-end">
                <div>
                  <p className="text-[10px] font-semibold uppercase tracking-[0.15em] text-[#167449]">
                    Collection workspace
                  </p>
                  <h1 className="mt-1 text-[30px] font-semibold tracking-[-0.045em]">
                    Live signals
                  </h1>
                  <p className="mt-1 text-[11px] text-[#85938b]">
                    Review the normalized cross-platform message stream.
                  </p>
                </div>
                <span className="inline-flex items-center gap-1.5 rounded-xl bg-[#edf7f1] px-3 py-2 text-[10px] font-semibold text-[#167449]">
                  <span className="h-1.5 w-1.5 animate-pulse rounded-full bg-[#1e9b62]" />
                  {visibleMessages.length} signals visible
                </span>
              </div>
              <section className="rounded-[22px] border border-[#edf0ee] bg-white p-5">
                <AnimatePresence initial={false}>
                  {visibleMessages.map((message) => (
                    <MessageRow key={message.id} message={message} />
                  ))}
                </AnimatePresence>
                {visibleMessages.length === 0 && (
                  <div className="grid min-h-64 place-items-center text-center text-[11px] text-[#87958d]">
                    No signals match the selected source or search.
                  </div>
                )}
              </section>
            </main>
          )}

          {workspaceView === "iocs" && (
            <main className="px-1 pb-3 pt-6 sm:px-2">
              <div className="mb-5">
                <p className="text-[10px] font-semibold uppercase tracking-[0.15em] text-[#167449]">
                  Extraction workspace
                </p>
                <h1 className="mt-1 text-[30px] font-semibold tracking-[-0.045em]">
                  IOC explorer
                </h1>
                <p className="mt-1 text-[11px] text-[#85938b]">
                  Search every indicator extracted from the loaded intelligence.
                </p>
              </div>
              <div className="mb-3 grid gap-3 sm:grid-cols-3">
                <StatCard
                  label="Indicators"
                  value={iocRows.length}
                  detail="All extracted values"
                  icon={ShieldCheck}
                  primary
                />
                <StatCard
                  label="Indicator types"
                  value={iocDistribution.length}
                  detail="Hashes, network and domains"
                  icon={Hash}
                />
                <StatCard
                  label="Affected sources"
                  value={new Set(iocRows.map((ioc) => ioc.source)).size}
                  detail="Sources with at least one IOC"
                  icon={Database}
                />
              </div>
              <section className="overflow-hidden rounded-[22px] border border-[#edf0ee] bg-white">
                <div className="grid grid-cols-[110px_minmax(220px,1fr)_150px_110px] gap-3 border-b border-[#edf0ee] bg-[#f8faf9] px-5 py-3 text-[9px] font-semibold uppercase tracking-[0.12em] text-[#8a9890]">
                  <span>Type</span>
                  <span>Indicator</span>
                  <span>Source</span>
                  <span>Observed</span>
                </div>
                <div className="max-h-[610px] overflow-auto">
                  {visibleIocRows.map((ioc, index) => (
                    <div
                      key={`${ioc.messageId}:${ioc.type}:${ioc.value}:${index}`}
                      className="grid grid-cols-[110px_minmax(220px,1fr)_150px_110px] items-center gap-3 border-b border-[#f0f2f1] px-5 py-3.5 last:border-b-0"
                    >
                      <span className="w-fit rounded-md bg-[#edf7f1] px-2 py-1 text-[8px] font-semibold text-[#167449]">
                        {IOC_LABELS[ioc.type] || ioc.type}
                      </span>
                      <span className="break-all font-mono text-[10px] text-[#425149]">
                        {ioc.value}
                      </span>
                      <span className="truncate text-[10px] text-[#65746c]">
                        {ioc.platform} · {ioc.source}
                      </span>
                      <span className="text-[9px] text-[#93a098]">
                        {relativeTime(ioc.timestamp)}
                      </span>
                    </div>
                  ))}
                  {visibleIocRows.length === 0 && (
                    <div className="grid min-h-52 place-items-center text-[11px] text-[#87958d]">
                      No indicators match your search.
                    </div>
                  )}
                </div>
              </section>
            </main>
          )}

          {workspaceView === "stix" && (
            <main className="px-1 pb-3 pt-6 sm:px-2">
              <div className="mb-5 flex flex-col justify-between gap-4 sm:flex-row sm:items-end">
                <div>
                  <p className="text-[10px] font-semibold uppercase tracking-[0.15em] text-[#167449]">
                    Intelligence exchange
                  </p>
                  <h1 className="mt-1 text-[30px] font-semibold tracking-[-0.045em]">
                    STIX store
                  </h1>
                  <p className="mt-1 text-[11px] text-[#85938b]">
                    Normalized indicators, provenance and cross-source sightings.
                  </p>
                </div>
                <span className="inline-flex items-center gap-2 rounded-xl border border-[#dfe5e1] bg-white px-3 py-2 text-[10px] font-semibold text-[#506057]">
                  <GitBranch size={14} className="text-[#167449]" />
                  STIX 2.1 · SQLite persistent
                </span>
              </div>

              <div className="mb-3 grid gap-3 sm:grid-cols-3">
                <StatCard
                  label="Stored indicators"
                  value={storedIocs.length}
                  detail="Unique type + value records"
                  icon={Boxes}
                  primary
                />
                <StatCard
                  label="Total sightings"
                  value={storedIocs.reduce((sum, item) => sum + item.sighting_count, 0)}
                  detail="Repeated observations included"
                  icon={Activity}
                />
                <StatCard
                  label="STIX bundles"
                  value={stixArtifacts.length}
                  detail="Validated collection exports"
                  icon={Database}
                />
              </div>

              <div className="grid gap-3 xl:grid-cols-12">
                <section className="overflow-hidden rounded-[22px] border border-[#edf0ee] bg-white xl:col-span-9">
                  <div className="grid grid-cols-[90px_minmax(230px,1fr)_90px_130px_100px] gap-3 border-b border-[#edf0ee] bg-[#f8faf9] px-5 py-3 text-[9px] font-semibold uppercase tracking-[0.12em] text-[#8a9890]">
                    <span>Type</span>
                    <span>Value</span>
                    <span>Sightings</span>
                    <span>STIX identity</span>
                    <span>Last seen</span>
                  </div>
                  <div className="max-h-[620px] overflow-auto">
                    {visibleStoredIocs.map((ioc) => (
                      <div
                        key={`${ioc.ioc_type}:${ioc.ioc_value}`}
                        className="grid grid-cols-[90px_minmax(230px,1fr)_90px_130px_100px] items-center gap-3 border-b border-[#f0f2f1] px-5 py-4 last:border-b-0"
                      >
                        <span className="w-fit rounded-md bg-[#edf7f1] px-2 py-1 text-[8px] font-semibold uppercase text-[#167449]">
                          {ioc.ioc_type}
                        </span>
                        <div className="min-w-0">
                          <p className="break-all font-mono text-[10px] text-[#425149]">
                            {ioc.ioc_value}
                          </p>
                          <p className="mt-1 truncate font-mono text-[8px] text-[#98a39d]">
                            {ioc.stix_id}
                          </p>
                        </div>
                        <span className="w-fit rounded-lg bg-[#fff5d9] px-2.5 py-1 font-mono text-[10px] font-semibold text-[#9b6b00]">
                          {ioc.sighting_count}×
                        </span>
                        <span className="truncate font-mono text-[8px] text-[#87958d]">
                          {ioc.source_id || "unknown"}
                        </span>
                        <span className="text-[9px] text-[#93a098]">
                          {relativeTime(ioc.last_seen)}
                        </span>
                      </div>
                    ))}
                    {visibleStoredIocs.length === 0 && (
                      <div className="grid min-h-52 place-items-center text-[11px] text-[#87958d]">
                        No stored STIX indicators match this view.
                      </div>
                    )}
                  </div>
                </section>

                <aside className="space-y-3 xl:col-span-3">
                  <section className="rounded-[22px] border border-[#edf0ee] bg-white p-5">
                    <p className="text-[9px] font-semibold uppercase tracking-[0.14em] text-[#167449]">
                      Processing chain
                    </p>
                    <div className="mt-4 space-y-1">
                      {["Normalize IOC", "Create Indicator", "Attach Identity", "Validate bundle", "Upsert sighting"].map((step, index) => (
                        <div key={step} className="flex items-center gap-3 py-2">
                          <span className="grid h-7 w-7 place-items-center rounded-lg bg-[#edf7f1] font-mono text-[9px] font-semibold text-[#167449]">
                            {index + 1}
                          </span>
                          <span className="text-[10px] font-medium text-[#506057]">{step}</span>
                        </div>
                      ))}
                    </div>
                  </section>
                  {stixArtifacts.slice(0, 3).map((artifact) => (
                    <section key={artifact.name} className="rounded-[18px] border border-[#edf0ee] bg-white p-4">
                      <div className="flex items-start gap-3">
                        <span className="grid h-9 w-9 shrink-0 place-items-center rounded-xl bg-[#e8f4ff] text-[#1876a8]">
                          <Boxes size={15} />
                        </span>
                        <div className="min-w-0">
                          <p className="truncate font-mono text-[9px] font-semibold text-[#425149]">{artifact.name}</p>
                          <p className="mt-1 text-[8px] text-[#91a098]">{artifact.status} · {(artifact.size_bytes / 1024).toFixed(1)} KB</p>
                        </div>
                      </div>
                    </section>
                  ))}
                </aside>
              </div>
            </main>
          )}

          {workspaceView === "rules" && (
            <main className="px-1 pb-3 pt-6 sm:px-2">
              <div className="mb-5">
                <p className="text-[10px] font-semibold uppercase tracking-[0.15em] text-[#167449]">
                  Detection engineering
                </p>
                <h1 className="mt-1 text-[30px] font-semibold tracking-[-0.045em]">
                  Rule library
                </h1>
                <p className="mt-1 text-[11px] text-[#85938b]">
                  Generated Sigma and YARA artifacts ready for review and deployment.
                </p>
              </div>

              <div className="mb-3 grid gap-3 sm:grid-cols-3">
                <StatCard label="Rule artifacts" value={ruleArtifacts.length} detail="Dated generated files" icon={FileCode2} primary />
                <StatCard label="Sigma files" value={ruleArtifacts.filter((item) => item.artifact_type === "sigma").length} detail="Network IOC detections" icon={ShieldCheck} />
                <StatCard label="YARA files" value={ruleArtifacts.filter((item) => item.artifact_type === "yara").length} detail="Compiled hash detections" icon={Hash} />
              </div>

              <ManualRuleBuilder />
              <section className="rounded-[22px] border border-[#edf0ee] bg-white p-5">
                <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-3">
                  {visibleRuleArtifacts.map((artifact) => {
                    const sigma = artifact.artifact_type === "sigma";
                    return (
                      <article key={`${artifact.artifact_type}:${artifact.name}`} className="rounded-[18px] border border-[#e7ebe8] bg-[#f8faf9] p-5 transition hover:-translate-y-0.5 hover:shadow-[0_12px_28px_rgba(31,52,40,0.07)]">
                        <div className="flex items-start justify-between gap-3">
                          <span className={`grid h-11 w-11 place-items-center rounded-2xl ${sigma ? "bg-[#e8f4ff] text-[#1876a8]" : "bg-[#f2ecf8] text-[#70459a]"}`}>
                            {sigma ? <ShieldCheck size={18} /> : <FileCode2 size={18} />}
                          </span>
                          <span className="rounded-md bg-[#edf7f1] px-2 py-1 text-[8px] font-semibold uppercase text-[#167449]">
                            validated
                          </span>
                        </div>
                        <p className="mt-5 text-[9px] font-semibold uppercase tracking-[0.14em] text-[#91a098]">
                          {sigma ? "Sigma · SIEM query" : "YARA · malware detection"}
                        </p>
                        <h2 className="mt-2 truncate font-mono text-[12px] font-semibold text-[#425149]">{artifact.name}</h2>
                        <p className="mt-2 text-[10px] text-[#789086]">{artifact.status}</p>
                        <div className="mt-5 flex items-center justify-between border-t border-[#e7ebe8] pt-4 text-[9px] text-[#91a098]">
                          <span>{(artifact.size_bytes / 1024).toFixed(1)} KB</span>
                          <span>{relativeTime(artifact.modified_at)}</span>
                        </div>
                      </article>
                    );
                  })}
                </div>
                {visibleRuleArtifacts.length === 0 && (
                  <div className="grid min-h-52 place-items-center text-[11px] text-[#87958d]">
                    No rule artifacts generated yet.
                  </div>
                )}
              </section>
            </main>
          )}

          {workspaceView === "deployments" && (
            <main className="px-1 pb-3 pt-6 sm:px-2">
              <div className="mb-5 flex flex-col justify-between gap-4 sm:flex-row sm:items-end">
                <div>
                  <p className="text-[10px] font-semibold uppercase tracking-[0.15em] text-[#167449]">
                    Detection delivery
                  </p>
                  <h1 className="mt-1 text-[30px] font-semibold tracking-[-0.045em]">
                    SIEM deployments
                  </h1>
                  <p className="mt-1 text-[11px] text-[#85938b]">
                    Provider conversion, REST delivery and manual deployment audit.
                  </p>
                </div>
                <span className="inline-flex items-center gap-2 rounded-xl bg-[#edf7f1] px-3 py-2 text-[10px] font-semibold text-[#167449]">
                  <Send size={14} />
                  {pushLog.filter((item) => item.status === "success").length} successful pushes
                </span>
              </div>

              <div className="mb-3 grid gap-3 sm:grid-cols-3">
                <StatCard label="Push attempts" value={pushLog.length} detail="All audited operations" icon={Send} primary />
                <StatCard label="Successful" value={pushLog.filter((item) => item.status === "success").length} detail="REST deployment accepted" icon={ShieldCheck} />
                <StatCard label="Manual queue" value={pushLog.filter((item) => item.status === "manual_required").length} detail="Analyst action required" icon={Clock3} />
              </div>

              <section className="overflow-hidden rounded-[22px] border border-[#edf0ee] bg-white">
                <div className="grid grid-cols-[100px_90px_120px_minmax(240px,1fr)_90px] gap-3 border-b border-[#edf0ee] bg-[#f8faf9] px-5 py-3 text-[9px] font-semibold uppercase tracking-[0.12em] text-[#8a9890]">
                  <span>Provider</span>
                  <span>Artifact</span>
                  <span>Status</span>
                  <span>Result</span>
                  <span>Attempted</span>
                </div>
                <div className="max-h-[620px] overflow-auto">
                  {visiblePushLog.map((entry) => {
                    const statusStyle = entry.status === "success"
                      ? "bg-[#edf7f1] text-[#167449]"
                      : entry.status === "failure"
                        ? "bg-[#fff0e9] text-[#c64b18]"
                        : "bg-[#fff5d9] text-[#9b6b00]";
                    return (
                      <div key={entry.id} className="grid grid-cols-[100px_90px_120px_minmax(240px,1fr)_90px] items-center gap-3 border-b border-[#f0f2f1] px-5 py-4 last:border-b-0">
                        <span className="font-semibold capitalize text-[10px] text-[#425149]">{entry.siem_type}</span>
                        <span className="font-mono text-[9px] uppercase text-[#65746c]">{entry.artifact_type}</span>
                        <span className={`w-fit rounded-md px-2 py-1 text-[8px] font-semibold uppercase ${statusStyle}`}>
                          {entry.status.replace("_", " ")}
                        </span>
                        <div className="min-w-0">
                          <p className="truncate text-[10px] text-[#536259]">{entry.message}</p>
                          <p className="mt-1 truncate font-mono text-[8px] text-[#98a39d]">
                            {entry.endpoint || "No automated endpoint"}{entry.response_code ? ` · HTTP ${entry.response_code}` : ""}
                          </p>
                        </div>
                        <span className="text-[9px] text-[#93a098]">{relativeTime(entry.attempted_at)}</span>
                      </div>
                    );
                  })}
                  {visiblePushLog.length === 0 && (
                    <div className="grid min-h-52 place-items-center text-[11px] text-[#87958d]">
                      No SIEM deployment attempts recorded.
                    </div>
                  )}
                </div>
              </section>
            </main>
          )}

          {workspaceView === "sources" && (
            <main className="px-1 pb-3 pt-6 sm:px-2">
              <div className="mb-5">
                <p className="text-[10px] font-semibold uppercase tracking-[0.15em] text-[#167449]">
                  Collection workspace
                </p>
                <h1 className="mt-1 text-[30px] font-semibold tracking-[-0.045em]">
                  Sources
                </h1>
                <p className="mt-1 text-[11px] text-[#85938b]">
                  Coverage, message volume and IOC yield by monitored source.
                </p>
              </div>
              <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-3">
                {visibleSourceRows.map((source) => {
                  const style = PLATFORM_STYLES[source.platform];
                  return (
                    <section
                      key={`${source.platform}:${source.source}`}
                      className="rounded-[20px] border border-[#edf0ee] bg-white p-5 transition hover:-translate-y-0.5 hover:shadow-[0_12px_30px_rgba(31,52,40,0.07)]"
                    >
                      <div className="flex items-start justify-between gap-3">
                        <div className="min-w-0">
                          <span
                            className={`inline-flex rounded-md px-2 py-1 text-[8px] font-semibold uppercase tracking-[0.1em] ${style.badge}`}
                          >
                            {style.label}
                          </span>
                          <h2 className="mt-3 truncate text-[14px] font-semibold">
                            {source.platform === "reddit"
                              ? `r/${source.source}`
                              : source.platform === "discord"
                                ? `#${source.source}`
                                : source.platform === "telegram"
                                  ? `@${source.source}`
                                  : source.source}
                          </h2>
                        </div>
                        <span className="h-2.5 w-2.5 rounded-full bg-[#26a86b] shadow-[0_0_0_4px_#e8f6ef]" />
                      </div>
                      <div className="mt-5 grid grid-cols-2 gap-2">
                        <div className="rounded-xl bg-[#f7f9f8] p-3">
                          <p className="text-[9px] text-[#8c9992]">Signals</p>
                          <p className="mt-1 text-[20px] font-semibold">{source.messages}</p>
                        </div>
                        <div className="rounded-xl bg-[#f7f9f8] p-3">
                          <p className="text-[9px] text-[#8c9992]">IOCs</p>
                          <p className="mt-1 text-[20px] font-semibold">{source.iocs}</p>
                        </div>
                      </div>
                      <p className="mt-4 flex items-center gap-1.5 text-[9px] text-[#94a098]">
                        <Clock3 size={10} />
                        Last signal {relativeTime(source.lastSeen)}
                      </p>
                    </section>
                  );
                })}
              </div>
              {visibleSourceRows.length === 0 && (
                <div className="mt-3 grid min-h-64 place-items-center rounded-[22px] border border-[#edf0ee] bg-white text-[11px] text-[#87958d]">
                  No sources match your search.
                </div>
              )}
            </main>
          )}
          {(["confidence", "attack", "campaigns", "review", "report"] as string[]).includes(workspaceView) && (
            <IntelligenceWorkspace view={workspaceView as IntelligenceView} />
          )}
          {workspaceView === "settings" && <SettingsWorkspace />}
        </div>
      </div>
    </div>
  );
}
