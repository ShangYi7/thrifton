import { z } from "zod";

export const listingSchema = z.object({
  id: z.string(),
  title: z.string(),
  size: z.string(),
  price_cents: z.number(),
  created_at: z.number(),
  original_url: z.string().startsWith("/api/listings/"),
  cleaned_url: z.string().startsWith("/api/listings/"),
  is_owner: z.boolean(),
});
export const pageSchema = z.object({
  items: z.array(listingSchema),
  total: z.number(),
});
const image = z
  .string()
  .regex(/^data:image\/(jpeg|png|webp);base64,[A-Za-z0-9+/=]+$/);
export const healthSchema = z.object({
  status: z.string(),
  clothsy_mode: z.enum(["mock", "live"]),
});
export const quotaSchema = z.object({
  total_used: z.number(),
  total_limit: z.number(),
  session_used: z.number(),
  session_limit: z.number(),
});
export const tryonSchema = z.object({
  result_image: image.nullable(),
  result_url: z
    .string()
    .url()
    .regex(/^https:\/\//)
    .nullable(),
  latency_ms: z.number(),
  cached: z.boolean(),
  quota: quotaSchema,
});
export const qualitySchema = z.object({
  ok_to_submit: z.boolean(),
  score: z.number(),
  checks: z.array(
    z.object({
      id: z.string(),
      label: z.string(),
      status: z.string(),
      advice: z.string(),
    }),
  ),
});
export type Listing = z.infer<typeof listingSchema>;
export type Tryon = z.infer<typeof tryonSchema>;
export type Quota = z.infer<typeof quotaSchema>;
export type ClothsyMode = z.infer<typeof healthSchema>["clothsy_mode"];

export class ApiError extends Error {
  constructor(
    public status: number,
    public code: string,
    message: string,
  ) {
    super(message);
  }
}

/** 伺服器回應集中驗證，區分不存在、限流與額度耗盡。 */
export async function request<T>(
  path: string,
  schema: z.ZodType<T>,
  init?: RequestInit,
): Promise<T> {
  const response = await fetch(`/api${path}`, { ...init, cache: "no-store" });
  const body: unknown = await response.json();
  if (!response.ok) {
    const parsed = z
      .object({ error: z.object({ code: z.string(), message: z.string() }) })
      .safeParse(body);
    throw new ApiError(
      response.status,
      parsed.success ? parsed.data.error.code : "INVALID_REQUEST",
      parsed.success
        ? parsed.data.error.message
        : "The request was not accepted. Check the fields and try again.",
    );
  }
  return schema.parse(body);
}

/** 給每種失敗提供下一步，不把 429 一律當成額度不足。 */
export function explain(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.status === 404)
      return "This listing has been removed. Browse the collection for another piece.";
    if (error.code === "QUOTA_EXCEEDED_SESSION")
      return "You have used all try-on credits for this session. Browse the recorded examples below or try the free pre-flight check.";
    if (error.code.startsWith("QUOTA_EXCEEDED"))
      return "All live try-on credits for this demo have been used. Browse the recorded examples below or try the free pre-flight check.";
    if (error.code === "RATE_LIMITED")
      return "Too many try-ons right now. Wait one minute, then try again. Your photo selection is kept.";
    if (error.status === 422)
      return `Photo not accepted. ${error.message} Choose a clearer photo and retry.`;
    if (error.code === "TIMEOUT")
      return "This try-on took too long. Wait a minute and retry; your selection is kept.";
    return error.message;
  }
  return "We could not reach the service right now. Please wait a moment and retry. Your selection is kept.";
}

export function price(cents: number): string {
  return new Intl.NumberFormat("en-US", {
    style: "currency",
    currency: "USD",
  }).format(cents / 100);
}

const showcaseCheck = z.object({
  id: z.string(),
  label: z.string(),
  status: z.enum(["pass", "warn", "fail"]),
  advice: z.string(),
});
export const imageKinds = [
  "original",
  "catalog",
  "tryon-original",
  "tryon-cleaned",
  "tryon-pivot",
] as const;
const showcaseItem = z.object({
  id: z.string().regex(/^pexels-\d{1,12}$/),
  author: z.string(),
  source_url: z.string().url().startsWith("https://www.pexels.com/"),
  gate: z.enum(["pass", "retake"]),
  score: z.number(),
  checks: z.array(showcaseCheck),
  ab: z.object({
    original: z.number(),
    cleaned: z.number(),
    verdict: z.string(),
  }),
  pivot: z.object({
    status: z.enum(["blocked", "submitted", "not_retested"]),
    score: z.number().nullable(),
    verdict: z.string().nullable(),
  }),
  note: z.string(),
  images: z.array(z.enum(imageKinds)),
});
export const showcaseSchema = z.union([
  z.object({ configured: z.literal(false), items: z.array(z.never()) }),
  z.object({
    configured: z.literal(true),
    generated: z.string(),
    license: z.string(),
    items: z.array(showcaseItem),
  }),
]);
export type ShowcaseItem = z.infer<typeof showcaseItem>;
export type ImageKind = (typeof imageKinds)[number];
