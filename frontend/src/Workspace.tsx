import { Skeleton } from "./components/ui/skeleton";
import { useEffect, useState, useRef } from "react";
import { Link, Navigate, useNavigate, useParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ArrowRight,
  BarChart3,
  CalendarDays,
  ChartColumn,
  Clock3,
  Database,
  FolderClock,
  Menu,
  Package,
  PanelLeftClose,
  Pencil,
  Plus,
  Send,
  Trash2,
  Truck,
  Users,
  WalletCards,
} from "lucide-react";
import { active, type Detail, type Profile, type Summary } from "./types";
import { Report } from "./Report";
import { useAuth } from "./session";
import { DatasetLinks, Header } from "./Public";
import { ApiError } from "./api";
import { Button } from "./components/ui/button";
const suggestions = [
  [
    ChartColumn,
    "Sales performance",
    "Which customer states have the highest total payment value?",
  ],
  [Users, "Customer insights", "How many unique customers are in each state?"],
  [
    Package,
    "Product analytics",
    "Which product categories have the most items sold?",
  ],
  [
    Truck,
    "Delivery performance",
    "What is the average delivery time in days by customer state?",
  ],
  [
    WalletCards,
    "Payment analysis",
    "How many payments used each payment method?",
  ],
  [CalendarDays, "Order trends", "How many orders were placed each month?"],
] as const;
type Page = { items: Summary[]; has_more: boolean };
function Elapsed({ item }: { item: Detail }) {
  const running = active(item.status);
  const [now, setNow] = useState(Date.now);
  useEffect(() => {
    if (!running) return;
    const timer = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(timer);
  }, [running]);
  const end = item.completed_at
    ? Date.parse(item.completed_at)
    : running
      ? now
      : null;
  return end === null ? null : (
    <small>
      {Math.max(0, Math.floor((end - Date.parse(item.created_at)) / 1000))}{" "}
      seconds elapsed
    </small>
  );
}
export function Workspace() {
  const { session } = useAuth();
  return session ? (
    <Dashboard key={session.profile.id} profile={session.profile} />
  ) : (
    <Navigate to="/login" replace />
  );
}
function Dashboard({ profile }: { profile: Profile }) {
  const guest = "account_type" in profile,
    { api } = useAuth(),
    { id } = useParams(),
    nav = useNavigate(),
    client = useQueryClient();
  const [page, setPage] = useState(0),
    [closed, collapse] = useState(false),
    [mobile, drawer] = useState(false),
    [question, write] = useState(""),
    [until, setUntil] = useState(0),
    [editing, edit] = useState<"rename" | "delete" | null>(null),
    [title, setTitle] = useState("");
  const base = ["analyses", profile.id],
    detailKey = [...base, "detail", id];
  const submitting = useRef(false);
  const history = useQuery({
    queryKey: [...base, "history", page],
    queryFn: ({ signal }) =>
      api<Page>(
        "/analyses?limit=10&offset=" + page * 10,
        "GET",
        undefined,
        signal,
      ),
    refetchInterval: (q) =>
      !q.state.error && q.state.data?.items.some((i) => active(i.status))
        ? 3000
        : false,
  });
  const detail = useQuery({
    queryKey: detailKey,
    queryFn: ({ signal }) =>
      api<Detail>("/analyses/" + id, "GET", undefined, signal),
    enabled: !!id,
    refetchInterval: (q) =>
      active(q.state.data?.status) && !q.state.error ? 1500 : false,
  });
  const me = useQuery({
    queryKey: ["profile", profile.id],
    queryFn: ({ signal }) =>
      api<Profile>("/users/me", "GET", undefined, signal),
    enabled: guest,
    initialData: profile,
  });
  const remaining = "remaining" in me.data ? me.data.remaining : undefined;
  const busyGuest =
    guest && !!history.data?.items.some((i) => active(i.status));
  const create = useMutation({
    onSettled: () => {
      submitting.current = false;
    },
    mutationFn: (q: string) =>
      api<{ analysis_id: string }>("/analyses", "POST", { question: q }),
    retry: false,
  });
  const mutation = useMutation({
    mutationFn: ({ action, name }: { action: string; name: string }) =>
      api(
        "/analyses/" + id,
        action,
        action === "PATCH" ? { title: name } : undefined,
      ),
    retry: false,
  });
  useEffect(() => {
    if (until) {
      const t = setTimeout(() => setUntil(0), Math.max(0, until - Date.now()));
      return () => clearTimeout(t);
    }
  }, [until]);
  function move(to: string) {
    edit(null);
    mutation.reset();
    drawer(false);
    nav(to);
  }
  const item = detail.data;
  return (
    <>
      <Header />
      <main className={"shell " + (closed ? "collapsed" : "")}>
        <button
          className="mobile-menu"
          aria-expanded={mobile}
          onClick={() => drawer(!mobile)}
        >
          <Menu /> Analysis history
        </button>
        <aside className={mobile ? "opened" : ""}>
          <div className="section-head">
            <div className="over">
              <FolderClock size={16} /> History
            </div>
            <button
              className="icon desktop"
              aria-label={closed ? "Expand history" : "Collapse history"}
              onClick={() => collapse(!closed)}
            >
              <PanelLeftClose />
            </button>
          </div>
          <div className="side-body">
            <Button
              onClick={() => {
                write("");
                create.reset();
                move("/workspace");
              }}
            >
              <Plus size={16} /> New analysis
            </Button>
            {history.isPending ? (
              <Skeleton />
            ) : history.error ? (
              <p role="alert">
                {history.error.message}{" "}
                <button onClick={() => history.refetch()}>Retry history</button>
              </p>
            ) : history.data?.items.length ? (
              history.data.items.map((a) => (
                <Link
                  onClick={() => {
                    edit(null);
                    drawer(false);
                  }}
                  key={a.id}
                  to={"/workspace/" + a.id}
                  className={"side-item " + (a.id === id ? "selected" : "")}
                >
                  <BarChart3 size={15} />
                  <span>
                    {a.title}
                    <small>{item?.id === a.id ? item.status : a.status}</small>
                  </span>
                </Link>
              ))
            ) : (
              <p>Your analyses will appear here.</p>
            )}
            {(page > 0 || history.data?.has_more) && (
              <div className="actions">
                <button disabled={!page} onClick={() => setPage(page - 1)}>
                  Previous
                </button>
                <button
                  disabled={!history.data?.has_more}
                  onClick={() => setPage(page + 1)}
                >
                  Next
                </button>
              </div>
            )}
            <DatasetLinks sidebar />
            <div className="side-note">
              <Database size={18} />
              <p>Olist Brazilian e-commerce</p>
              <small>Orders, payments and delivery</small>
            </div>
          </div>
        </aside>
        <section className="work">
          <div className="section-head">
            <div className="over">
              <i className="dot" />
              {guest ? "Guest session" : "Personal workspace"}
            </div>
            {guest ? (
              <small>{remaining} live submissions left</small>
            ) : (
              <small>{profile.email}</small>
            )}
          </div>
          {guest && (
            <div className="notice">
              <div>
                Guest history expires with this session.{" "}
                <Link to="/register">Create an account</Link> for a separate
                personal history.
              </div>
            </div>
          )}
          {!id ? (
            <>
              <h1>What would you like to analyze?</h1>
              <p>Ask a business question about the Olist marketplace.</p>
              <form
                className="card composer"
                onSubmit={(e) => {
                  e.preventDefault();
                  if (
                    !question.trim() ||
                    submitting.current ||
                    until ||
                    busyGuest ||
                    remaining === 0
                  )
                    return;
                  submitting.current = true;
                  create.mutate(question.trim(), {
                    onSuccess: (r) => {
                      setPage(0);
                      client.invalidateQueries({ queryKey: base });
                      client.invalidateQueries({
                        queryKey: ["profile", profile.id],
                      });
                      write("");
                      move("/workspace/" + r.analysis_id);
                    },
                    onError: (e) => {
                      if (e instanceof ApiError && e.retryAfter)
                        setUntil(Date.now() + e.retryAfter * 1000);
                      client.invalidateQueries({
                        queryKey: ["profile", profile.id],
                      });
                    },
                  });
                }}
              >
                <label htmlFor="question">Business question</label>
                <textarea
                  id="question"
                  value={question}
                  onChange={(e) => write(e.target.value)}
                  maxLength={2000}
                  placeholder="How does order volume vary by month?"
                  required
                />
                <div className="section-head">
                  <small>{question.length} / 2,000</small>
                  <Button
                    disabled={
                      !question.trim() ||
                      !!until ||
                      create.isPending ||
                      busyGuest ||
                      remaining === 0
                    }
                  >
                    <Send size={15} />
                    {create.isPending ? "Submitting…" : "Run analysis"}
                  </Button>
                </div>
              </form>
              {create.error && (
                <p role="alert" className="error">
                  {create.error.message}
                </p>
              )}
              {busyGuest && (
                <p>
                  One analysis is active. Open it in history to follow its
                  progress.
                </p>
              )}
              {guest && (remaining === 0 || create.error) && (
                <div className="notice">
                  <Link to="/register">Create an account</Link> or{" "}
                  <Link to="/demo/monthly">explore the public demo</Link>.
                </div>
              )}
              <h2>Suggested questions</h2>
              <div className="suggestions">
                {suggestions.map(([Icon, name, q]) => (
                  <button
                    className="card"
                    key={name}
                    onClick={() => {
                      write(q);
                      document.getElementById("question")?.focus();
                    }}
                  >
                    <Icon />
                    <h3>{name}</h3>
                    <p>{q}</p>
                    <ArrowRight size={15} />
                  </button>
                ))}
              </div>
            </>
          ) : detail.isError ? (
            <p role="alert">
              {detail.error.message}{" "}
              <button onClick={() => detail.refetch()}>Retry</button>
            </p>
          ) : !item ? (
            <Skeleton aria-label="Loading analysis" />
          ) : (
            <>
              <h1>{item.title}</h1>
              <p>{item.question}</p>
              <div className="actions meta">
                <span className="badge">{item.status}</span>
                <small>
                  <Clock3 size={14} /> Submitted{" "}
                  {new Date(item.created_at).toLocaleString()}
                </small>
                {!guest && (
                  <>
                    <button
                      onClick={() => {
                        setTitle(item.title);
                        edit("rename");
                      }}
                    >
                      <Pencil size={14} /> Rename
                    </button>
                    <button onClick={() => edit("delete")}>
                      <Trash2 size={14} /> Delete
                    </button>
                  </>
                )}
              </div>
              {editing && (
                <form
                  className="card"
                  onSubmit={(e) => {
                    e.preventDefault();
                    mutation.mutate(
                      {
                        action: editing === "rename" ? "PATCH" : "DELETE",
                        name: title.trim(),
                      },
                      {
                        onSuccess: () => {
                          client.invalidateQueries({ queryKey: base });
                          if (editing === "delete") {
                            setPage(0);
                            move("/workspace");
                          }
                          edit(null);
                        },
                      },
                    );
                  }}
                >
                  {editing === "rename" ? (
                    <label>
                      Analysis title
                      <input
                        autoFocus
                        required
                        maxLength={200}
                        value={title}
                        onChange={(e) => setTitle(e.target.value)}
                      />
                    </label>
                  ) : (
                    <p>Delete “{item.title}” from your history permanently?</p>
                  )}
                  <div className="actions">
                    <Button
                      disabled={
                        mutation.isPending ||
                        (editing === "rename" && !title.trim())
                      }
                    >
                      {editing === "rename" ? "Save title" : "Confirm delete"}
                    </Button>
                    <Button
                      type="button"
                      variant="outline"
                      onClick={() => edit(null)}
                    >
                      Cancel
                    </Button>
                  </div>
                  {mutation.error && (
                    <p role="alert">{mutation.error.message}</p>
                  )}
                </form>
              )}
              {item.started_at && (
                <small>
                  Started {new Date(item.started_at).toLocaleString()} ·{" "}
                </small>
              )}
              {item.completed_at && (
                <small>
                  Finished {new Date(item.completed_at).toLocaleString()} ·{" "}
                </small>
              )}
              <Elapsed item={item} />
              {active(item.status) ? (
                <div className="card" role="status">
                  <h2>
                    {item.status === "queued"
                      ? "Waiting for a worker"
                      : "Analysis running"}
                  </h2>
                  <Skeleton />
                </div>
              ) : item.status === "failed" ? (
                <div className="card">
                  <h2>Analysis failed</h2>
                  <p>{item.error || "The analysis could not be completed."}</p>
                  <Button
                    onClick={() => {
                      write(item.question);
                      move("/workspace");
                    }}
                  >
                    Resubmit question
                  </Button>
                </div>
              ) : (
                <Report key={id} report={item} />
              )}
            </>
          )}
        </section>
      </main>
    </>
  );
}
