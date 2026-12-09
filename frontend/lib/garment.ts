import { z } from "zod";

const qualityCheck = z.object({
  id: z.string(), label: z.string(), status: z.enum(["pass", "warn", "fail"]),
  value: z.number().nullable(), threshold: z.number().nullable(), advice: z.string(),
});
const cleanResponse = z.object({
  image: z.string().regex(/^data:image\/jpeg;base64,[A-Za-z0-9+/=]+$/).nullable(),
  width: z.number(), height: z.number(), bytes: z.number(), jpeg_quality: z.number().nullable(),
  original: z.object({ width: z.number(), height: z.number() }),
  report: z.object({ checks: z.array(qualityCheck), score: z.number(), ok_to_submit: z.boolean() }),
});
export type CleanResult = z.infer<typeof cleanResponse>;

/** 驗證後端回應，避免錯誤格式或任意 URL 混進圖片預覽。 */
export async function cleanGarment(file: File, signal: AbortSignal): Promise<CleanResult> {
  const form = new FormData();
  form.append("file", file);
  const response = await fetch("/api/garment/clean", { method: "POST", body: form, signal });
  if (!response.ok) throw new Error(response.status === 413 ? "uploadTooLarge" : "cleanupFailed");
  const parsed = cleanResponse.safeParse(await response.json());
  if (!parsed.success) throw new Error("invalidResponse");
  return parsed.data;
}
