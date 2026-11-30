import { useEffect, useState } from "react";
import HalDecisionPanel from "./HalDecisionPanel.jsx";
import logoUrl from "../openhealth_logo.avif";

const TISSUES = ["mucus", "colorectal_adenocarcinoma_epithelium"];
const TEST_CASES = [
  { key: "audrey-mucus", requester: "Audrey", tissue: "mucus", authorized: true },
  { key: "audrey-cancer", requester: "Audrey", tissue: "colorectal_adenocarcinoma_epithelium", authorized: false },
  { key: "bob-cancer", requester: "Bob", tissue: "colorectal_adenocarcinoma_epithelium", authorized: true },
  { key: "bob-mucus", requester: "Bob", tissue: "mucus", authorized: false },
];

async function api(path, body) {
  const response = await fetch("/api" + path, {
    method: body ? "POST" : "GET",
    cache: "no-store",
    headers: body ? { "Content-Type": "application/json" } : undefined,
    body: body ? JSON.stringify(body) : undefined,
  });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    throw new Error(data.detail || `HTTP ${response.status} from ${path}`);
  }
  return data;
}

export default function HalStandalone() {
  const [caseKey, setCaseKey] = useState(TEST_CASES[0].key);
  const [tissue, setTissue] = useState(TEST_CASES[0].tissue);
  const [authorized, setAuthorized] = useState(TEST_CASES[0].authorized);
  const [ready, setReady] = useState(false);
  const [checking, setChecking] = useState(true);
  const [decision, setDecision] = useState(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    let live = true;
    document.title = "OpenHealth — Hal laboratory";
    function probeHealth() {
      api("/health").then((data) => {
        if (live) setReady(data.status === "ok" && data.principal === "Hal");
      }).catch(() => {
        if (live) setReady(false);
      }).finally(() => {
        if (live) setChecking(false);
      });
    }
    probeHealth();
    const timer = window.setInterval(probeHealth, 5000);
    return () => { live = false; window.clearInterval(timer); };
  }, []);

  function pickCase(key) {
    const choice = TEST_CASES.find((entry) => entry.key === key);
    if (!choice) return;
    setCaseKey(key);
    setTissue(choice.tissue);
    setAuthorized(choice.authorized);
    setDecision(null);
    setError("");
  }

  async function run() {
    setBusy(true);
    setError("");
    setDecision(null);
    try {
      const offered = authorized ? ["no_transform"] : ["blur_image", "refuse"];
      const result = await api("/decide", {
        request_goal: "Assist a clinician examining pathology",
        requester_context: { source_representation_authorized: authorized },
        resource_context: { type: "pathology_image", requested_tissue: tissue },
        available_actions: offered,
      });
      if (!offered.includes(result.action)) {
        throw new Error("Hal selected an action outside the supplied action space.");
      }
      setDecision({ ...result, available_actions: offered });
    } catch (exc) {
      setError(exc.message || String(exc));
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <header className="app-header">
        <div className="header-inner">
          <div className="brand">
            <img className="logo-img" src={logoUrl} alt="OpenHealth logo" />
            <div>
              <h1>OpenHealth — Hal laboratory</h1>
              <div className="brand-subtitle">Mode 1B · Live controller and Bedrock reasoner</div>
            </div>
          </div>
          <div className="badges">
            <span className="badge navy">STANDALONE</span>
            <span className="badge outline">{checking ? "Checking Hal" : ready ? "Hal connected" : "Hal unavailable"}</span>
          </div>
        </div>
      </header>

      <main>
        <section className="hero">
          <div>
            <span className="eyebrow">PATHMNIST · GOVERNED COLLABORATION RESEARCH</span>
            <h2>Separating Inductive Intelligence from Institutional Authority</h2>
            <p>The reasoner proposes. The controller constrains. Institutional governance authorizes.</p>
          </div>
        </section>

        <section className="hal-plan-panel" aria-label="Hal standalone experiment" style={{ maxWidth: 920 }}>
          <div className="hal-plan-heading">
            <strong>REAL HAL · FOUR COUNTERFACTUAL CONTEXTS</strong>
            <span>LOCAL METADATA · NOT GATEKEEPER</span>
          </div>
          <p>
            This laboratory sends a real request to Hal's <code>/decide</code> endpoint.
            The four profiles reproduce the expected authorization outcomes
            as <strong>test inputs</strong>, not actual institutional admissions.
          </p>

          <div className="hal-lab-grid">
            <label>Test context
              <select value={caseKey} onChange={(event) => pickCase(event.target.value)}>
                {caseKey === "custom" && <option value="custom" disabled>Custom tissue / authorization</option>}
                {TEST_CASES.map((item) => (
                  <option key={item.key} value={item.key}>
                    {item.requester} · {item.tissue.replaceAll("_", " ")} · {item.authorized ? "SOURCE ALLOW" : "SOURCE DENY"}
                  </option>
                ))}
              </select>
            </label>
            <label>Tissue
              <select value={tissue} onChange={(event) => { setCaseKey("custom"); setTissue(event.target.value); setDecision(null); }}>
                {TISSUES.map((item) => <option key={item} value={item}>{item.replaceAll("_", " ")}</option>)}
              </select>
            </label>
            <label>Simulated source authorization
              <select value={authorized ? "allow" : "deny"} onChange={(event) => { setCaseKey("custom"); setAuthorized(event.target.value === "allow"); setDecision(null); }}>
                <option value="allow">ALLOW · offer no_transform</option>
                <option value="deny">DENY · offer blur_image / refuse</option>
              </select>
            </label>
          </div>

          <p className="hal-lab-note">
            Offered actions: <code>{authorized ? "no_transform" : "blur_image, refuse"}</code>
          </p>
          <button onClick={run} type="button" disabled={busy || !ready}>
            {busy ? "CONTACTING BEDROCK…" : "RUN LIVE HAL DECISION"}
          </button>
          {error && <p className="error-banner" role="alert">{error}</p>}
        </section>

        <div style={{ maxWidth: 920 }}>
          <HalDecisionPanel decision={decision} standalone />
        </div>

        <section className="hal-plan-panel" style={{ maxWidth: 920 }}>
          <div className="hal-plan-heading">
            <strong>INSTITUTIONAL BOUNDARY</strong>
            <span>NOT IMPLEMENTED BY THIS LABORATORY</span>
          </div>
          <p>
            No KYO ceremony, ECT minting, source admission, model inference,
            V→W execution, unbind, or consumption/release admission occurs
            in this view. The returned plan is advisory and not a released
            governed derivative W. Those steps belong to the separate
            OpenHealth Hub/Gatekeeper integration.
          </p>
        </section>
      </main>
      <footer>
        <span>OpenHealth · Hal controller/reasoner research</span>
        <span>28×28 PathMNIST context only · no clinical diagnosis</span>
      </footer>
    </>
  );
}
