import type { BundleManifest } from "./types";

const MAX_MANIFEST = 1 << 20;
const ascii = (b: Uint8Array, from: number, len: number) => new TextDecoder("ascii").decode(b.slice(from, from + len)).replace(/\0.*$/s, "");

/** Read the manifest from the start of a bundle without uploading it: a tar begins with a 512-byte header, then the file's bytes.
 *  The manifest is always the first member, so a few hundred KB of the file is enough to know what is inside. Throws a plain-language Error. */
export async function readManifest(file: File): Promise<BundleManifest> {
  const head = new Uint8Array(await file.slice(0, MAX_MANIFEST + 1024).arrayBuffer());
  if (head.length < 512 || !ascii(head, 257, 5).startsWith("ustar")) throw new Error("This is not a LoRaPedia library bundle (it is not a tar file).");
  if (ascii(head, 0, 100) !== "manifest.json") throw new Error("This is not a LoRaPedia library bundle (it does not start with a manifest).");
  const size = parseInt(ascii(head, 124, 12).trim(), 8);
  if (!Number.isFinite(size) || size <= 0 || size > MAX_MANIFEST || 512 + size > head.length) throw new Error("The bundle's manifest is damaged.");
  let m: BundleManifest;
  try { m = JSON.parse(new TextDecoder().decode(head.slice(512, 512 + size))); } catch { throw new Error("The bundle's manifest is not readable."); }
  if (m.format !== 1) throw new Error(`This bundle has format ${m.format}; this version of LoRaPedia reads format 1. Update LoRaPedia on this computer, or export it again.`);
  if (!Array.isArray(m.items) || m.items.length === 0) throw new Error("The bundle lists no library entries.");
  return m;
}

/** Upload a file as the raw request body (not a form), so a multi-gigabyte bundle streams from disk instead of being read into memory.
 *  Resolves with the response status and body; `onProgress` gets bytes sent so far. `abort()` cancels. */
export function uploadBundle(url: string, file: File, onProgress: (sent: number) => void): { done: Promise<{ status: number; body: unknown }>; abort: () => void } {
  const xhr = new XMLHttpRequest();
  const done = new Promise<{ status: number; body: unknown }>((resolve, reject) => {
    xhr.open("POST", url);
    xhr.setRequestHeader("Content-Type", "application/octet-stream");
    xhr.upload.onprogress = (e) => onProgress(e.loaded);
    xhr.onload = () => { let body: unknown = null; try { body = JSON.parse(xhr.responseText); } catch { /* not JSON */ } resolve({ status: xhr.status, body }); };
    xhr.onerror = () => reject(new Error("The upload failed: the connection to LoRaPedia was lost."));
    xhr.onabort = () => reject(new Error("The upload was cancelled."));
    xhr.send(file);
  });
  return { done, abort: () => xhr.abort() };
}
