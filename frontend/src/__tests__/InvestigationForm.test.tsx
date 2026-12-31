import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { ApiError } from "../api/client";
import { InvestigationForm } from "../components/InvestigationForm";

describe("InvestigationForm", () => {
  it("shows validation message for empty input without submitting", async () => {
    const onSubmit = vi.fn();
    render(<InvestigationForm onSubmit={onSubmit} isSubmitting={false} error={null} />);

    fireEvent.click(screen.getByRole("button", { name: /investigate/i }));

    expect(await screen.findByRole("alert")).toHaveTextContent(/enter or upload/i);
    expect(onSubmit).not.toHaveBeenCalled();
  });

  it("keeps local model disabled by default and submits redacted payload fields", async () => {
    const onSubmit = vi.fn().mockResolvedValue(undefined);
    render(<InvestigationForm onSubmit={onSubmit} isSubmitting={false} error={null} />);

    const toggle = screen.getByRole("checkbox", {
      name: /enable optional local model/i,
    });
    expect(toggle).not.toBeChecked();

    fireEvent.change(screen.getByLabelText(/pipeline log/i), {
      target: { value: "ModuleNotFoundError: No module named 'demo'" },
    });
    fireEvent.change(screen.getByLabelText(/job \(optional\)/i), {
      target: { value: "ci-tests" },
    });
    fireEvent.click(screen.getByRole("button", { name: /investigate/i }));

    await waitFor(() => expect(onSubmit).toHaveBeenCalledTimes(1));
    expect(onSubmit).toHaveBeenCalledWith(
      expect.objectContaining({
        log_text: "ModuleNotFoundError: No module named 'demo'",
        job: "ci-tests",
        enable_local_model: false,
      }),
    );
  });

  it("displays oversized 413 API error clearly", () => {
    render(
      <InvestigationForm
        onSubmit={vi.fn()}
        isSubmitting={false}
        error={
          new ApiError(413, {
            code: "log_too_large",
            field: "log_text",
            message: "Log exceeds 5 MB limit.",
          })
        }
      />,
    );

    expect(screen.getByRole("alert")).toHaveTextContent("log_too_large");
    expect(screen.getByRole("alert")).toHaveTextContent("Log exceeds 5 MB limit.");
  });
});
