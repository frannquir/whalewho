import createClient from "openapi-fetch";
import type { paths } from "@/lib/api/generated/schema";
import type { ProblemDetail } from "@/lib/api/types";

export const API_BASE_URL = process.env.NEXT_PUBLIC_API_URL ?? "http://127.0.0.1:8000";

export const api = createClient<paths>({ baseUrl: API_BASE_URL });

/** Thrown for any non-2xx response. Carries the parsed RFC 7807 problem document. */
export class ApiError extends Error {
  readonly status: number;
  readonly problem: ProblemDetail | undefined;

  constructor(problem: ProblemDetail | undefined, fallbackStatus: number) {
    super(problem?.detail ?? problem?.title ?? `Request failed with status ${fallbackStatus}`);
    this.name = "ApiError";
    this.status = problem?.status ?? fallbackStatus;
    this.problem = problem;
  }

  get isNotFound(): boolean {
    return this.status === 404;
  }
}

/** Unwraps an openapi-fetch result, throwing ApiError on failure. */
export function unwrap<T>(result: { data?: T; error?: unknown; response: Response }): T {
  if (result.error !== undefined || !result.response.ok) {
    throw new ApiError(result.error as ProblemDetail | undefined, result.response.status);
  }
  if (result.data === undefined) {
    throw new ApiError(undefined, result.response.status);
  }
  return result.data;
}
