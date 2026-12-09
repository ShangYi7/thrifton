export const messages = {
  brand: "ThriftOn",
  workspace: "Seller studio",
  pageTitle: "A fresh start, in focus.",
  intro: "Turn a pre-loved piece into a photo worth a second look.",
  step: "Photo cleanup",
  local: "Local mock demo",
  uploadTitle: "01 / One piece, one photo",
  uploadHint:
    "Lay it flat or hang it up. Keep sleeves and hems fully in frame.",
  fileLabel: "Choose a garment photo",
  formats: "JPEG, PNG or WebP, up to 15 MB",
  submit: "Clean up photo ↗",
  busy: "Cleaning up your photo…",
  before: "The original",
  after: "The fresh look",
  beforeEmpty: "Your original photo goes here.",
  afterEmpty: "Background removed. Cropped. Ready for a new chapter.",
  noGarment: "No garment found. Try another photo.",
  report: "The photo check",
  reportEmpty: "Clarity, resolution and framing will appear after cleanup.",
  reportReady: "Ready for the rack",
  reportRetake: "A new photo would help",
  download: "Download cleaned photo ↗",
  pass: "Pass",
  warn: "Check",
  fail: "Retake",
  score: "score",
  dimensions: "Output",
  size: "Size",
  privacy:
    "Published garment photos are saved locally until the seller removes the listing. No photos are sent to Clothsy in mock mode.",
  advice: "Photo advice",
  uploadTooLarge: "This photo is larger than 15 MB. Choose a smaller file.",
  unsupported: "Choose a JPEG, PNG or WebP image.",
  cleanupFailed:
    "Photo cleanup failed. Check that the local backend is running, or try another photo.",
  invalidResponse: "The photo result could not be read. Please retry.",
  timeout: "Cleanup took longer than two minutes. Please retry.",
  unknown: "We could not clean up this photo. Please retry.",
  labels: {
    blur: "Clarity",
    resolution: "Resolution",
    coverage: "Garment coverage",
    framing: "Framing",
    single_garment: "One garment",
  },
} as const;

/** 固定訊息避免將任意上游內容直接呈現給使用者。 */
export function errorMessage(error: unknown): string {
  const code = error instanceof Error ? error.message : "unknown";
  switch (code) {
    case "uploadTooLarge":
      return messages.uploadTooLarge;
    case "cleanupFailed":
      return messages.cleanupFailed;
    case "invalidResponse":
      return messages.invalidResponse;
    default:
      return messages.unknown;
  }
}
