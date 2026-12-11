export const messages = {
  brand: "ThriftOn",
  workspace: "Seller studio",
  pageTitle: "Check it before it costs a credit.",
  intro:
    "We catch photos that will make a bad try-on. Good ones go to try-on as they are and get a clean catalog shot for the listing.",
  step: "Pre-flight check",
  local: "Local mock demo",
  uploadTitle: "01 / One piece, one photo",
  uploadHint:
    "Lay it flat or hang it up. Keep sleeves and hems fully in frame.",
  fileLabel: "Choose a garment photo",
  formats: "JPEG, PNG or WebP, up to 15 MB",
  submit: "Run the check ↗",
  busy: "Checking your photo…",
  before: "Your photo",
  after: "Listing photo",
  beforeEmpty: "Your original photo goes here.",
  afterEmpty: "White background, centered, same size every time.",
  noGarment: "No garment found. Try another photo.",
  report: "Every check",
  reportEmpty:
    "Garment shape, hangers, props, framing and sharpness appear here.",
  verdictTitle: "Pre-flight check",
  verdictEmpty: "Choose a photo and run the check. Nothing is sent for try-on.",
  reportReady: "Cleared for try-on",
  reportReadyHint: "This photo can be listed and tried on.",
  reportRetake: "Retake recommended",
  reportRetakeHint:
    "This photo would likely produce a bad try-on. Fix the items below and check again.",
  warnings: "Worth a look",
  download: "Download listing photo ↗",
  pass: "Pass",
  warn: "Check",
  fail: "Retake",
  score: "score",
  dimensions: "Output",
  size: "Size",
  privacy:
    "Published garment photos are stored on this demo server until the seller removes the listing (or the Space restarts). The pre-flight check runs locally and never spends a try-on credit.",
  advice: "Photo advice",
  uploadTooLarge: "This photo is larger than 15 MB. Choose a smaller file.",
  unsupported: "Choose a JPEG, PNG or WebP image.",
  cleanupFailed:
    "The photo check failed. Check that the local backend is running, or try another photo.",
  invalidResponse: "The photo result could not be read. Please retry.",
  timeout: "The check took longer than two minutes. Please retry.",
  unknown: "We could not check this photo. Please retry.",
  labels: {
    blur: "Clarity",
    resolution: "Resolution",
    coverage: "Garment coverage",
    framing: "Framing",
    single_garment: "One garment",
    garment_outline: "Clear outline",
    no_extras: "No hanger or props",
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
