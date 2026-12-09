import { useState } from "react";
import { Link, NavLink, useNavigate, useParams } from "react-router-dom";
import {
  ArrowRight,
  ArrowUpRight,
  BarChart3,
  CalendarDays,
  ChartNoAxesColumnIncreasing,
  ChevronRight,
  Database,
  Layers3,
  LogOut,
  MapPin,
  Menu,
  Moon,
  Play,
  ShoppingBag,
  Sun,
  WalletCards,
  X,
} from "lucide-react";
import { Button } from "./components/ui/button";
import { Chart } from "./Chart";
import { Report } from "./Report";
import { demos, monthly, states, methods, orders } from "./data";
import { useAuth } from "./session";
import { ApiError, request } from "./api";
export function Brand() {
  return (
    <Link to="/" className="brand">
      <span className="mark">
        <ChartNoAxesColumnIncreasing size={23} strokeWidth={3} />
      </span>
      Agentic <b>Data Analyst</b>
    </Link>
  );
}
export function Theme() {
  const [dark, set] = useState(
    () => document.documentElement.dataset.theme === "dark",
  );
  return (
    <button
      className="icon"
      aria-label={dark ? "Use light theme" : "Use dark theme"}
      onClick={() => {
        const next = !dark;
        set(next);
        document.documentElement.dataset.theme = next ? "dark" : "light";
        localStorage.setItem("theme", next ? "dark" : "light");
      }}
    >
      {dark ? <Sun /> : <Moon />}
    </button>
  );
}
export function DatasetLinks({ sidebar = false }: { sidebar?: boolean }) {
  return (
    <>
      {[
        ["/dataset", "Dataset Explorer"],
        ["/about", "About"],
      ].map(([path, name]) => (
        <NavLink
          key={path}
          to={path}
          className={({ isActive }) =>
            (sidebar ? "side-item " : "") + (isActive ? "selected" : "")
          }
        >
          {name}
        </NavLink>
      ))}
    </>
  );
}
export function Header() {
  const { session, end } = useAuth();
  return (
    <header className="top">
      <div className="wrap top-inner">
        <Brand />
        <nav>
          <DatasetLinks />
          <Theme />
          {session ? (
            <>
              <Link to="/workspace">Workspace</Link>
              <button
                className="logout"
                aria-label="Log out"
                onClick={() => end()}
              >
                <LogOut size={16} />
                <span>Log out</span>
              </button>
            </>
          ) : (
            <Button asChild variant="outline">
              <Link to="/login">
                Sign in <ArrowUpRight size={15} />
              </Link>
            </Button>
          )}
        </nav>
      </div>
    </header>
  );
}
export function GuestButton() {
  const { start, session } = useAuth(),
    navigate = useNavigate(),
    [pending, setPending] = useState(false),
    [error, setError] = useState(""),
    [until, delay] = useState(0);
  return (
    <div>
      <Button
        disabled={pending || Date.now() < until}
        onClick={async () => {
          if (session) {
            navigate("/workspace");
            return;
          }
          setPending(true);
          setError("");
          try {
            await start("/auth/guest");
            navigate("/workspace");
          } catch (e) {
            setError((e as Error).message);
            if (e instanceof ApiError && e.retryAfter) {
              delay(Date.now() + e.retryAfter * 1000);
              setTimeout(() => delay(0), e.retryAfter * 1000);
            }
          } finally {
            setPending(false);
          }
        }}
      >
        {pending
          ? "Starting session…"
          : session
            ? "Open workspace"
            : "Try as Guest"}{" "}
        <ArrowRight size={16} />
      </Button>
      {error && (
        <p className="error" role="alert">
          {error} <Link to="/demo/monthly">Explore demo</Link>
        </p>
      )}
    </div>
  );
}
function Volume() {
  const data = monthly.query_result.rows.filter((r) =>
    String(r.month).startsWith("2017"),
  );
  const maxOrders = Math.max(...data.map((row) => Number(row.orders)));
  const [index, set] = useState(() =>
    data.findIndex((row) => Number(row.orders) === maxOrders),
  );
  return (
    <div className="volume">
      <div className="volume-top">
        <span className="over">
          <i className="dot" /> Order volume
        </span>
      </div>
      <div className="terrain">
        <div className="bars3d">
          {data.map((r, i) => (
            <button
              key={i}
              aria-label={r.month + ", " + r.orders + " orders"}
              className={index === i ? "lit" : ""}
              style={{ height: (Number(r.orders) / maxOrders) * 96 + "%" }}
              onMouseEnter={() => set(i)}
              onFocus={() => set(i)}
              onClick={() => set(i)}
            />
          ))}
        </div>
      </div>
      <div className="volume-read">
        <span>
          {new Date(String(data[index].month) + "-02T12:00Z").toLocaleString(
            "en",
            { month: "short", timeZone: "UTC" },
          )}
        </span>
        <b>{Number(data[index].orders).toLocaleString()} orders</b>
      </div>
    </div>
  );
}
export function Landing() {
  const [period, setPeriod] = useState("All dates");
  const rows = monthly.query_result.rows.filter(
    (r) => period === "All dates" || String(r.month).startsWith(period),
  );
  return (
    <>
      <Header />
      <main className="wrap landing">
        <section className="hero">
          <div className="hero-copy">
            <div className="over">
              <span className="shortline" /> AI-powered business intelligence
            </div>
            <h1>
              Turn business questions into <em>actionable insights.</em>
            </h1>
            <p>
              Ask a question about Brazilian e-commerce in a limited live guest
              session, or explore five precomputed reports with interactive
              charts and SQL.
            </p>
            <div className="actions">
              <GuestButton />
              <Button variant="outline" asChild>
                <Link to="/demo/monthly">
                  <Play size={15} /> Explore Demo
                </Link>
              </Button>
            </div>
            <Link className="hero-link" to="/register">
              Create an account <ChevronRight size={14} />
            </Link>
          </div>
          <Volume />
        </section>
        <section className="overview">
          <div className="section-head">
            <div>
              <div className="over">
                <span className="shortline" /> Dataset preview
              </div>
              <h2>Commerce overview</h2>
            </div>
            <small className="source">
              <Database size={14} /> Olist public dataset
            </small>
          </div>
          <div className="stats">
            {[
              [
                ShoppingBag,
                "Total orders",
                orders.query_result.rows[0].orders,
                "Recorded purchases",
              ],
              [
                WalletCards,
                "Payment records",
                methods.query_result.rows.reduce(
                  (n, r) => n + Number(r.payments),
                  0,
                ),
                "Across payment methods",
              ],
              [
                MapPin,
                "Customer states",
                states.query_result.rows.length,
                "Represented in payments",
              ],
            ].map(([Icon, title, val, sub]) => {
              const I = Icon as typeof ShoppingBag;
              return (
                <div className="stat card" key={String(title)}>
                  <div className="stat-icon">
                    <I size={21} />
                  </div>
                  <div>
                    <small>{String(title)}</small>
                    <strong>{Number(val).toLocaleString()}</strong>
                    <span>{String(sub)}</span>
                  </div>
                </div>
              );
            })}
          </div>
          <div className="previews">
            <section className="card">
              <div className="section-head">
                <div>
                  <div className="over">Order activity</div>
                  <h3>Monthly order volume</h3>
                </div>
                <label className="period">
                  <CalendarDays size={14} />
                  <select
                    value={period}
                    aria-label="Order volume period"
                    onChange={(e) => setPeriod(e.target.value)}
                  >
                    {["All dates", "2016", "2017", "2018"].map((p) => (
                      <option key={p}>{p}</option>
                    ))}
                  </select>
                </label>
              </div>
              <Chart
                result={{ ...monthly.query_result, rows }}
                title="Monthly order volume"
                kind="Area"
                height={200}
              />
            </section>
            <section className="card">
              <div className="over">Payment analysis</div>
              <h3>Payment mix</h3>
              <Chart
                kind="Donut"
                result={methods.query_result}
                title="Payment mix"
                height={145}
              />
            </section>
          </div>
        </section>
        <section className="dataset card">
          <Database />
          <div>
            <h3>About the Olist dataset</h3>
            <p>
              Public marketplace records connect orders, customers, payments,
              products and delivery dates across Brazil. This preview uses
              precomputed aggregates from the project’s Olist files.
            </p>
          </div>
          <Link to="/dataset" aria-label="Explore the Olist dataset">
            <ArrowUpRight />
          </Link>
        </section>
      </main>
    </>
  );
}
export function AuthForm({ register = false }: { register?: boolean }) {
  const { start, message, session } = useAuth(),
    navigate = useNavigate();
  const [busy, setBusy] = useState(false),
    [error, setError] = useState("");
  return (
    <>
      <Header />
      <main className="auth card">
        <div className="over">
          <Layers3 size={16} /> Analyst workspace
        </div>
        <h1>{register ? "Create an account" : "Welcome back"}</h1>
        <p>
          {register
            ? "Save and revisit your personal analysis history."
            : "Sign in to your analysis workspace."}
        </p>
        {session && "account_type" in session.profile && (
          <p>Guest history stays with your temporary session.</p>
        )}
        {message && <p role="status">{message}</p>}
        <form
          onSubmit={async (e) => {
            e.preventDefault();
            if (busy) return;
            const data = Object.fromEntries(new FormData(e.currentTarget));
            setBusy(true);
            setError("");
            try {
              if (register)
                await request("/auth/register", undefined, "POST", data);
              await start("/auth/login", data);
              navigate("/workspace");
            } catch (err) {
              setError((err as Error).message);
            } finally {
              setBusy(false);
            }
          }}
        >
          <label>
            Email address
            <input name="email" type="email" required autoComplete="email" />
          </label>
          <label>
            Password
            <input
              name="password"
              type="password"
              autoComplete={register ? "new-password" : "current-password"}
              minLength={register ? 12 : 1}
              maxLength={256}
              required
            />
          </label>
          {register && <small>Use at least 12 characters.</small>}
          {error && (
            <p role="alert" className="error">
              {error}
            </p>
          )}
          <Button disabled={busy}>
            {busy ? "Please wait…" : register ? "Create account" : "Sign in"}{" "}
            <ArrowRight size={15} />
          </Button>
        </form>
        <Link to={register ? "/login" : "/register"}>
          {register
            ? "Already registered? Sign in"
            : "New here? Create an account"}
        </Link>
        <hr />
        <GuestButton />
      </main>
    </>
  );
}
export function Demo() {
  const { id = "monthly" } = useParams(),
    report = demos.find((d) => d.id === id);
  const [open, toggle] = useState(false);
  return (
    <>
      <Header />
      <main className="shell">
        <button
          className="mobile-menu"
          aria-expanded={open}
          onClick={() => toggle(!open)}
        >
          {open ? <X /> : <Menu />} Demo analyses
        </button>
        <aside className={open ? "opened" : ""}>
          <div className="over">
            <Layers3 size={15} /> Demo library
          </div>
          {demos.map((d) => (
            <Link
              onClick={() => toggle(false)}
              className={"side-item " + (d.id === id ? "selected" : "")}
              key={d.id}
              to={"/demo/" + d.id}
            >
              <BarChart3 size={16} />
              {d.title}
            </Link>
          ))}
          <DatasetLinks sidebar />
          <div className="side-note">
            <Database size={18} />
            <p>Olist Brazilian e-commerce</p>
            <small>Precomputed public results</small>
          </div>
        </aside>
        <div className="work">
          <div className="section-head">
            <div className="over">
              <i className="dot" /> Public demo
            </div>
            <GuestButton />
          </div>
          {report ? (
            <>
              <h1>{report.title}</h1>
              <p>{report.question}</p>
              <Report key={id} report={report} demo />
            </>
          ) : (
            <p>Report not found. Choose a report from the library.</p>
          )}
        </div>
      </main>
    </>
  );
}
