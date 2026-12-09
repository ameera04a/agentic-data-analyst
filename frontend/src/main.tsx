import { lazy, Suspense } from "react";
import { createRoot } from "react-dom/client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { BrowserRouter, Route, Routes, Link } from "react-router-dom";
import { AuthForm, Demo, Landing } from "./Public";
import { SessionProvider } from "./session";
import { Workspace } from "./Workspace";
import "@fontsource-variable/inter/wght.css";
import "@fontsource-variable/manrope/wght.css";
import "@fontsource-variable/jetbrains-mono/wght.css";
import "./style.css";
document.documentElement.dataset.theme =
  localStorage.getItem("theme") || "light";
const Explorer = lazy(() =>
  import("./DatasetPages").then((m) => ({ default: m.DatasetExplorer })),
);
const About = lazy(() =>
  import("./DatasetPages").then((m) => ({ default: m.About })),
);
const client = new QueryClient({
  defaultOptions: {
    queries: { retry: false, refetchOnWindowFocus: false },
    mutations: { retry: false },
  },
});
createRoot(document.getElementById("root")!).render(
  <QueryClientProvider client={client}>
    <SessionProvider>
      <BrowserRouter>
        <Suspense fallback={<p role="status">Loading page…</p>}>
          <Routes>
            <Route path="/" element={<Landing />} />
            <Route path="/demo/:id?" element={<Demo />} />
            <Route path="/login" element={<AuthForm key="login" />} />
            <Route
              path="/register"
              element={<AuthForm key="register" register />}
            />
            <Route path="/workspace/:id?" element={<Workspace />} />
            <Route
              path="*"
              element={
                <main className="wrap">
                  <h1>Page not found</h1>
                  <Link to="/">Return home</Link>
                </main>
              }
            />
            <Route path="/dataset" element={<Explorer />} />
            <Route path="/about" element={<About />} />
          </Routes>
        </Suspense>
      </BrowserRouter>
    </SessionProvider>
  </QueryClientProvider>,
);
