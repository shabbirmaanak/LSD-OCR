import { put, get, del } from '@vercel/blob';

// Replaces the Document Converter's old large-file path (api/blob-upload-token.mjs
// + the browser uploading straight to vercel.com via @vercel/blob/client). That
// direct browser-to-vercel.com upload has repeatedly stalled for at least one
// real user -- on mobile data and on their own home Wi-Fi, with nothing else on
// this site affected -- which points at something on the network path to that
// one external domain, not at our code or Vercel's API (both checked out fine
// directly). So instead, every byte now travels browser -> tools.iqrapedia.in
// (a destination proven reliable for that user every time) -> Vercel Blob, in
// small pieces well under Vercel's ~4.5MB serverless function body cap, rather
// than one long direct connection to an external domain.
//
// Protocol (one action per request, via the X-Action header):
//   chunk    - body is the raw chunk bytes. Stored as its own small private
//              blob at converter-uploads/{sessionId}/{index}.part.
//   finalize - reads every chunk back (server-to-server, not subject to the
//              browser's flaky path), concatenates them in order, writes the
//              real file as one blob, deletes the temporary chunk blobs, and
//              returns {url, filename} -- the same shape /api/convert already
//              expects from the old direct-upload path, so nothing downstream
//              needs to change.
const CHUNK_PREFIX = 'converter-uploads';
// 64 chunks * the frontend's 3MB chunk size = 192MB of raw input headroom,
// comfortably above the 50MB MAX_UPLOAD_BYTES the frontend itself enforces.
const MAX_CHUNKS = 64;
const SESSION_ID_RE = /^[a-zA-Z0-9-]{1,80}$/;

function sanitizeFilename(name) {
  const cleaned = String(name || '').replace(/[^a-zA-Z0-9._-]/g, '_').slice(-120);
  return cleaned || 'document';
}

function chunkPathname(sessionId, index) {
  return `${CHUNK_PREFIX}/${sessionId}/${String(index).padStart(5, '0')}.part`;
}

async function streamToBuffer(stream) {
  const reader = stream.getReader();
  const parts = [];
  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    parts.push(Buffer.from(value));
  }
  return Buffer.concat(parts);
}

function parseJsonBody(request) {
  const body = request.body;
  if (body && typeof body === 'object') return body;
  if (typeof body === 'string' && body.length > 0) {
    try {
      return JSON.parse(body);
    } catch {
      return {};
    }
  }
  return {};
}

export default async function handler(request, response) {
  if (request.method !== 'POST') {
    return response.status(405).json({ error: 'Method not allowed' });
  }

  const action = request.headers['x-action'];

  try {
    if (action === 'chunk') {
      const sessionId = request.headers['x-session-id'];
      const index = Number(request.headers['x-chunk-index']);

      if (!sessionId || !SESSION_ID_RE.test(sessionId)) {
        return response.status(400).json({ error: 'Missing or invalid session id' });
      }
      if (!Number.isInteger(index) || index < 0 || index >= MAX_CHUNKS) {
        return response.status(400).json({ error: 'Missing or invalid chunk index' });
      }

      const raw = request.body;
      const buffer = Buffer.isBuffer(raw) ? raw : Buffer.from(raw || '');
      if (buffer.length === 0) {
        return response.status(400).json({ error: 'Empty chunk received' });
      }

      await put(chunkPathname(sessionId, index), buffer, {
        access: 'private',
        contentType: 'application/octet-stream',
        addRandomSuffix: false,
        allowOverwrite: true,
      });

      return response.status(200).json({ ok: true });
    }

    if (action === 'finalize') {
      const body = parseJsonBody(request);
      const { sessionId, chunkCount, filename, contentType } = body;

      if (!sessionId || !SESSION_ID_RE.test(sessionId)) {
        return response.status(400).json({ error: 'Missing or invalid session id' });
      }
      if (!Number.isInteger(chunkCount) || chunkCount <= 0 || chunkCount > MAX_CHUNKS) {
        return response.status(400).json({ error: 'Missing or invalid chunk count' });
      }

      const pathnames = [];
      const buffers = [];
      for (let i = 0; i < chunkCount; i++) {
        const pathname = chunkPathname(sessionId, i);
        pathnames.push(pathname);
        const blob = await get(pathname, { access: 'private' });
        if (!blob || !blob.stream) {
          throw new Error(`Missing uploaded part ${i + 1} of ${chunkCount} - please try uploading again`);
        }
        buffers.push(await streamToBuffer(blob.stream));
      }

      const combined = Buffer.concat(buffers);
      if (combined.length === 0) {
        throw new Error('Uploaded file is empty');
      }

      const finalPathname = `uploads/${sessionId}-${sanitizeFilename(filename)}`;
      const result = await put(finalPathname, combined, {
        access: 'private',
        contentType: contentType || 'application/octet-stream',
        addRandomSuffix: true,
        multipart: combined.length > 20 * 1024 * 1024,
      });

      // Best-effort: the real file is already written and returned below: a
      // failure to clean up the temporary per-chunk blobs is not worth
      // failing the user's upload over.
      del(pathnames).catch((err) => {
        console.error('Chunk cleanup failed (non-fatal):', err);
      });

      return response.status(200).json({ url: result.url, filename: filename || 'document' });
    }

    return response.status(400).json({ error: 'Unknown or missing X-Action header' });
  } catch (error) {
    return response.status(400).json({ error: (error && error.message) || String(error) });
  }
}
