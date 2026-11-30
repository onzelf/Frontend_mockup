import React from "react";

/**
 * Shared read-only display of the real Hal /decide contract.
 * Not an institutional admission record and not a governed release of W.
 */
export default function HalDecisionPanel({ decision, standalone = false }) {
  if (!decision) return null;

  const plan = decision.advisory_plan || null;
  return (
    <section className="hal-plan-panel" aria-label="Hal controller and pre-inference reasoner">
      <div className="hal-plan-heading">
        <strong>HAL — CONTROLLER / REASONER</strong>
        <span>PRE-INFERENCE · ADVISORY ONLY</span>
      </div>
      <p><strong>Controller:</strong> {decision.action || "—"}</p>
      {decision.rationale && <p className="hal-decision-summary">{decision.rationale}</p>}
      <details className="mode1b-disclosure">
        <summary>Contextual pre-plan <span>{plan?.status === "available" ? "Available · expand" : "Details"}</span></summary>
      {plan?.status === "available" ? (
        <div className="hal-model-interpretation">
          <div className="hal-plan-heading">
            <strong>HAL — CONTEXTUAL PRE-PLAN</strong>
            <span>{decision.model || "MODEL"} · UNVERIFIED</span>
          </div>
          <p>{plan.assessment}</p>
          <ol>
            {(plan.next_steps || []).map((step, i) => (
              <li key={step.code + "-" + i}>
                <strong>{step.code.replaceAll("_", " ")}:</strong> {step.reason}
              </li>
            ))}
          </ol>
          <small>
            Based on requested tissue and permitted metadata, not image inspection
            or clinical findings. Follow-ups are proposals, not authorization.
            Execution, V→W transformation and release require separate admissions.
          </small>
        </div>
      ) : (
        <p className="hal-interpretation-unavailable">
          {plan?.status === "unavailable"
            ? "No validated pre-plan was returned. The deterministic controller decision is unaffected."
            : standalone
              ? "No Hal advisory plan was included in the response."
              : "No live Hal pre-plan is present. The simulator did not call standalone Hal."}
        </p>
      )}
      </details>
    </section>
  );
}
