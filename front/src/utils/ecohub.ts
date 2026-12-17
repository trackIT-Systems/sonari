/**
 * Where "Back to EcoHub" in the side menu leads, or null where Sonari runs on its own.
 *
 * NEXT_PUBLIC_ECOHUB_URL wins. Otherwise a Sonari built under a folder (NEXT_PUBLIC_SONARI_FOLDER,
 * e.g. /sonari) runs next to EcoHub on the same site, whose frontend lives under /ecohub/.
 * Call it in the browser only: the static export is rendered without a window.
 */
export function getEcohubUrl(): string | null {
  const explicit = process.env.NEXT_PUBLIC_ECOHUB_URL?.trim();
  if (explicit) {
    return explicit;
  }
  if (process.env.NEXT_PUBLIC_SONARI_FOLDER && typeof window !== "undefined") {
    return `${window.location.origin}/ecohub/`;
  }
  return null;
}
