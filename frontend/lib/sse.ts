// G8: minimal Server-Sent Events parser. Consumes a fetch Response.body
// stream and yields {event, data} per server event. Works for the SSE
// shape emitted by backend/app/api/scan.py (`event: <type>\ndata: <json>`).

export interface SSEEvent {
  event: string;
  data: unknown;
}

export async function* readSSE(
  body: ReadableStream<Uint8Array>
): AsyncGenerator<SSEEvent, void, void> {
  const reader = body.getReader();
  const decoder = new TextDecoder("utf-8");
  let buffer = "";

  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });

    // SSE blocks are separated by blank lines.
    let sepIdx: number;
    while ((sepIdx = buffer.indexOf("\n\n")) >= 0) {
      const raw = buffer.slice(0, sepIdx);
      buffer = buffer.slice(sepIdx + 2);
      const evt = parseBlock(raw);
      if (evt) yield evt;
    }
  }
  // Flush any trailing block.
  const trailing = buffer.trim();
  if (trailing) {
    const evt = parseBlock(trailing);
    if (evt) yield evt;
  }
}

function parseBlock(raw: string): SSEEvent | null {
  let event = "message";
  const dataLines: string[] = [];
  for (const line of raw.split("\n")) {
    if (!line) continue;
    if (line.startsWith("event:")) {
      event = line.slice(6).trim();
    } else if (line.startsWith("data:")) {
      dataLines.push(line.slice(5).trim());
    }
  }
  if (dataLines.length === 0) return null;
  const raw_data = dataLines.join("\n");
  let data: unknown;
  try {
    data = JSON.parse(raw_data);
  } catch {
    data = raw_data;
  }
  return { event, data };
}
