import type {
  ApiErrorBody,
  CreateInvestigationPayload,
  HealthResponse,
  InvestigationListResponse,
  InvestigationReport,
  VerificationPlanPayload,
  VerificationPlanResponse,
  VerificationRun,
} from "./types";

export const CLIENT_HEADER_NAME = "X-CID-Client";
export const CLIENT_HEADER_VALUE = "local-ui";

export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly field: string | null;

  constructor(status: number, body: ApiErrorBody) {
    super(body.message);
    this.name = "ApiError";
    this.status = status;
    this.code = body.code;
    this.field = body.field;
  }
}

async function parseError(response: Response): Promise<ApiError> {
  try {
    const data = (await response.json()) as Partial<ApiErrorBody>;
    return new ApiError(response.status, {
      code: typeof data.code === "string" ? data.code : "request_failed",
      field: typeof data.field === "string" ? data.field : null,
      message:
        typeof data.message === "string"
          ? data.message
          : `Request failed with status ${response.status}.`,
    });
  } catch {
    return new ApiError(response.status, {
      code: "request_failed",
      field: null,
      message: `Request failed with status ${response.status}.`,
    });
  }
}

function mutatingHeaders(hasJsonBody: boolean): HeadersInit {
  const headers: Record<string, string> = {
    [CLIENT_HEADER_NAME]: CLIENT_HEADER_VALUE,
  };
  if (hasJsonBody) {
    headers["Content-Type"] = "application/json";
  }
  return headers;
}

export async function getHealth(): Promise<HealthResponse> {
  const response = await fetch("/api/v1/health");
  if (!response.ok && response.status !== 503) {
    throw await parseError(response);
  }
  return (await response.json()) as HealthResponse;
}

export async function createInvestigation(
  payload: CreateInvestigationPayload,
): Promise<InvestigationReport> {
  const response = await fetch("/api/v1/investigations", {
    method: "POST",
    headers: mutatingHeaders(true),
    body: JSON.stringify(payload),
  });
  if (!response.ok) {
    throw await parseError(response);
  }
  return (await response.json()) as InvestigationReport;
}

export async function listInvestigations(
  limit = 50,
  offset = 0,
): Promise<InvestigationListResponse> {
  const params = new URLSearchParams({
    limit: String(limit),
    offset: String(offset),
  });
  const response = await fetch(`/api/v1/investigations?${params.toString()}`);
  if (!response.ok) {
    throw await parseError(response);
  }
  return (await response.json()) as InvestigationListResponse;
}

export async function getInvestigation(id: string): Promise<InvestigationReport> {
  const response = await fetch(`/api/v1/investigations/${encodeURIComponent(id)}`);
  if (!response.ok) {
    throw await parseError(response);
  }
  return (await response.json()) as InvestigationReport;
}

export async function deleteInvestigation(id: string): Promise<void> {
  const response = await fetch(`/api/v1/investigations/${encodeURIComponent(id)}`, {
    method: "DELETE",
    headers: mutatingHeaders(false),
  });
  if (!response.ok) {
    throw await parseError(response);
  }
}

export async function createVerificationPlan(
  investigationId: string,
  payload: VerificationPlanPayload,
): Promise<VerificationPlanResponse> {
  const response = await fetch(
    `/api/v1/investigations/${encodeURIComponent(investigationId)}/verifications/plan`,
    {
      method: "POST",
      headers: mutatingHeaders(true),
      body: JSON.stringify(payload),
    },
  );
  if (!response.ok) {
    throw await parseError(response);
  }
  return (await response.json()) as VerificationPlanResponse;
}

export async function executeVerification(
  investigationId: string,
  planId: string,
  planHash: string,
): Promise<VerificationRun> {
  const response = await fetch(
    `/api/v1/investigations/${encodeURIComponent(investigationId)}/verifications`,
    {
      method: "POST",
      headers: mutatingHeaders(true),
      body: JSON.stringify({
        plan_id: planId,
        plan_hash: planHash,
        confirm_execution: true,
      }),
    },
  );
  if (!response.ok) {
    throw await parseError(response);
  }
  return (await response.json()) as VerificationRun;
}
