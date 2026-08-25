/**
 * Moving the meeting-minutes file in and out of the browser.
 *
 * Both directions go through base64 inside a JSON body rather than multipart
 * and a binary stream, because the Task Force Lead's traffic reaches the
 * engine through an allow-listed relay that parses and re-serialises JSON —
 * see `MinutesRequest` in backend/src/govhub/engine/routers/taskforce.py. One encoding
 * serves all three roles, and minutes are a document, not a dataset.
 */

/** The file's bytes, base64-encoded, with the data-URL preamble removed. */
export function fileToBase64(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    // readAsDataURL yields "data:<mime>;base64,<payload>". Only the payload
    // is the file; the preamble is the reader's own framing and the server
    // would decode it as leading garbage.
    reader.onload = () => {
      const result = String(reader.result || "");
      const comma = result.indexOf(",");
      if (comma < 0) {
        reject(new Error("That file could not be read."));
        return;
      }
      resolve(result.slice(comma + 1));
    };
    reader.onerror = () => reject(new Error("That file could not be read."));
    reader.readAsDataURL(file);
  });
}

/** Hand the decoded file to the browser's own save dialog. */
export function saveMinutesFile(payload: { filename: string; contentBase64: string }): void {
  const binary = atob(payload.contentBase64);
  const bytes = new Uint8Array(binary.length);
  for (let index = 0; index < binary.length; index += 1) bytes[index] = binary.charCodeAt(index);
  // No MIME type on purpose: the extension in `filename` is what the operating
  // system opens the file with, and guessing a type from it here would only
  // add a way to guess wrong.
  const url = URL.createObjectURL(new Blob([bytes]));
  const link = document.createElement("a");
  link.href = url;
  link.download = payload.filename;
  document.body.appendChild(link);
  link.click();
  link.remove();
  // Released on the next tick rather than immediately — revoking during the
  // click handler cancels the download in Safari.
  window.setTimeout(() => URL.revokeObjectURL(url), 0);
}

/**
 * Whether this meeting record came from the engine that can hold minutes.
 *
 * The four seeded demo requests are served by task_admin_backend's own
 * in-memory Task Force service, whose meeting shape predates all of this and
 * has no minutes behind it. It never carries `attachmentAvailable`, so its
 * presence — not its value — is the honest test, and it keeps the screen from
 * offering a Record-minutes button that has nowhere to post to.
 */
export function supportsMinutes(meeting: { attachmentAvailable?: boolean } | null | undefined): boolean {
  return Boolean(meeting) && "attachmentAvailable" in (meeting as object);
}
