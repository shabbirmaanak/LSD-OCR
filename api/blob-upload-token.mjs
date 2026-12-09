import { handleUpload } from '@vercel/blob/client';

// Keeps the existing /api/convert multipart path working unchanged for
// ordinary files; this endpoint only issues short-lived client upload
// tokens so the browser can PUT a large document straight to Blob
// storage, bypassing the platform's ~4.5MB serverless function body
// limit. The file itself never passes through this function.
// Wildcards (rather than exact MIME types) tolerate the inconsistent
// content-types browsers report for .docx/.tiff across platforms, while
// still excluding anything outside the document/image formats the
// converter actually accepts.
const ALLOWED_CONTENT_TYPES = [
  'application/pdf',
  'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
  'text/plain',
  'image/*',
];

const MAX_UPLOAD_BYTES = 50 * 1024 * 1024; // 50 MB

export default async function handler(request, response) {
  const body = request.body;

  try {
    const jsonResponse = await handleUpload({
      body,
      request,
      onBeforeGenerateToken: async () => ({
        allowedContentTypes: ALLOWED_CONTENT_TYPES,
        addRandomSuffix: true,
        maximumSizeInBytes: MAX_UPLOAD_BYTES,
        // Short-lived: the browser uploads and calls /api/convert within
        // moments, so there is no need for this token to outlive that.
        validUntil: Date.now() + 10 * 60 * 1000,
      }),
      onUploadCompleted: async () => {
        // No bookkeeping needed here - /api/convert fetches the blob by
        // URL right after the browser's upload resolves, and deletes it
        // once the document has been read.
      },
    });

    return response.status(200).json(jsonResponse);
  } catch (error) {
    // Vercel Blob does not retry the webhook on a 400 response; it retries
    // up to 5 times on 429/500/502/503/504.
    return response.status(400).json({ error: error.message });
  }
}
