import type { Experiment } from "@/lib/experiment-hooks";

/** What ``PATCH /experiments/{id} {state}`` accepts. */
export type SettableExperimentState = "WAITING_FOR_REVIEW" | "STARTED" | "STOPPED";

export interface LifecycleStep {
  state: SettableExperimentState;
  label: string;
  color: string;
  title: string;
  message: string;
  confirmLabel: string;
}

/** States from which an experiment can still be edited/deleted (pre-review). */
const DRAFT_STATES = new Set(["PREPARE_FOR_SUBMISSION", "READY_FOR_REVIEW", "REJECTED"]);

export function isDraft(experiment: Experiment): boolean {
  return DRAFT_STATES.has(experiment.state ?? "");
}

/** The one lifecycle step open to an experiment now, with its confirmation, or null. */
export function lifecycleStep(experiment: Experiment): LifecycleStep | null {
  const name = `"${experiment.name ?? experiment.id}"`;
  if (isDraft(experiment)) {
    return {
      state: "WAITING_FOR_REVIEW",
      label: "Submit",
      color: "yellow",
      title: "Submit experiment",
      message: `Submit ${name} to App Review? Its treatments cannot be changed while Apple reviews it.`,
      confirmLabel: "Submit for review",
    };
  }
  if (experiment.state !== "APPROVED") return null;
  // Apple keeps a running test in APPROVED; only the start date tells them apart.
  if (!experiment.start_date) {
    const share = experiment.traffic_proportion == null ? "a share" : `${experiment.traffic_proportion}%`;
    return {
      state: "STARTED",
      label: "Start",
      color: "green",
      title: "Start experiment",
      message: `Start ${name}? From now on ${share} of your App Store visitors see a treatment instead of your normal page.`,
      confirmLabel: "Start test",
    };
  }
  return {
    state: "STOPPED",
    label: "Stop",
    color: "gray",
    title: "Stop experiment",
    message: `Stop ${name}? The test ends for all App Store visitors. A stopped test cannot be resumed.`,
    confirmLabel: "Stop test",
  };
}

export function lifecycleToast(
  state: SettableExperimentState | undefined,
  name: string,
): { title: string; message: string } | null {
  switch (state) {
    case "WAITING_FOR_REVIEW":
      return {
        title: "Submitted for review",
        message: `"${name}" is waiting for App Review. Once Apple approves it, start it here.`,
      };
    case "STARTED":
      return {
        title: "Experiment started",
        message: `"${name}" now runs on the App Store. Results appear in App Store Connect.`,
      };
    case "STOPPED":
      return { title: "Experiment stopped", message: `"${name}" has ended.` };
    default:
      return null;
  }
}
