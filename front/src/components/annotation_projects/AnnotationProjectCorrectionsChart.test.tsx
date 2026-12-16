import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";

import type { PredictionCorrectionCount, PredictionCorrectionTarget } from "@/api/annotation_projects";

import { CorrectionOutcomes } from "./AnnotationProjectCorrectionsChart";

const species: PredictionCorrectionCount[] = [
  {
    key: "species",
    value: "Myotis daubentonii",
    predicted: 10,
    confirmed: 6,
    relabeled: 3,
    tag_removed: 0,
    event_deleted: 1,
    box_changed: 2,
    relabeled_to: [{ key: "species", value: "Myotis bechsteinii", count: 3 }],
  },
];
const added: PredictionCorrectionTarget[] = [{ key: "species", value: "Eptesicus serotinus", count: 2 }];

describe("CorrectionOutcomes", () => {
  afterEach(cleanup);

  it("shows outcomes, relabel targets and added tags", () => {
    render(<CorrectionOutcomes species={species} added={added} emptyMessage="Nothing predicted." />);

    expect(screen.getByText("Myotis daubentonii")).toBeTruthy();
    expect(screen.getByText("6/10 confirmed")).toBeTruthy();
    expect(screen.getByText("→ Myotis bechsteinii 3 · 2 boxes adjusted")).toBeTruthy();
    expect(screen.getByTitle("Event deleted: 1")).toBeTruthy();
    expect(screen.getByText("Eptesicus serotinus")).toBeTruthy();
  });

  it("explains when nothing was predicted", () => {
    render(<CorrectionOutcomes species={[]} added={[]} emptyMessage="Nothing predicted." />);
    expect(screen.getByText("Nothing predicted.")).toBeTruthy();
  });
});
