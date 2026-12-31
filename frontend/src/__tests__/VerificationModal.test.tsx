import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { ApiError } from "../api/client";
import type { VerificationPlanResponse } from "../api/types";
import { VerificationModal } from "../components/VerificationModal";

const PLAN: VerificationPlanResponse = {
  plan_id: "plan-1",
  plan_hash: "a".repeat(64),
  expires_at: "2026-12-31T01:00:00+00:00",
  plan: {
    investigation_id: "inv-1",
    check_id: "pytest",
    workspace_path: "C:/repo",
    target_path: "tests",
    argv: ["python", "-m", "pytest", "tests"],
    isolation_mode: "container",
    runtime_name: null,
    image_ref: "local/python:latest",
    network_mode: "none",
    workspace_read_only: true,
    root_read_only: true,
    memory_bytes: 536870912,
    cpus: 1,
    pids_limit: 128,
    timeout_seconds: 60,
  },
};

describe("VerificationModal", () => {
  it("runs two-step plan preview then confirm and closes on Escape", async () => {
    const onCreatePlan = vi.fn().mockResolvedValue(PLAN);
    const onExecute = vi.fn().mockResolvedValue(undefined);
    const onClose = vi.fn();

    render(
      <VerificationModal
        investigationId="inv-1"
        defaultRepoPath="C:/repo"
        onCreatePlan={onCreatePlan}
        onExecute={onExecute}
        onClose={onClose}
      />,
    );

    expect(screen.getByRole("dialog")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /preview plan/i }));
    await waitFor(() => expect(onCreatePlan).toHaveBeenCalledTimes(1));
    expect(onExecute).not.toHaveBeenCalled();

    expect(screen.getByText(/python -m pytest tests/i)).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /confirm and run/i }));
    await waitFor(() =>
      expect(onExecute).toHaveBeenCalledWith("plan-1", "a".repeat(64)),
    );

    fireEvent.keyDown(window, { key: "Escape" });
    expect(onClose).toHaveBeenCalled();
  });

  it("surfaces 409 expired/reused plan conflict clearly", async () => {
    const onCreatePlan = vi.fn().mockResolvedValue(PLAN);
    const onExecute = vi.fn().mockRejectedValue(
      new ApiError(409, {
        code: "plan_reused",
        field: "plan_id",
        message: "Verification plan is expired, reused, missing, or mismatched.",
      }),
    );

    render(
      <VerificationModal
        investigationId="inv-1"
        defaultRepoPath="C:/repo"
        onCreatePlan={onCreatePlan}
        onExecute={onExecute}
        onClose={vi.fn()}
      />,
    );

    fireEvent.click(screen.getByRole("button", { name: /preview plan/i }));
    await screen.findByRole("button", { name: /confirm and run/i });
    fireEvent.click(screen.getByRole("button", { name: /confirm and run/i }));

    expect(await screen.findByRole("alert")).toHaveTextContent("plan_reused");
  });
});
