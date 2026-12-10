import { handleUpload } from '@vercel/blob/client';

export default async function handler(request, response) {
  const body = request.body;

  try {
    const jsonResponse = await handleUpload({
      body,
      request,
      onBeforeGenerateToken: async (pathname) => {
        return {
          allowedContentTypes: [
            'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
            'application/pdf',
            'image/png',
            'image/jpeg',
            'image/webp',
            'image/bmp',
            'image/tiff',
          ],
          addRandomSuffix: true,
          // Matches Awraq's own ceiling (api/awraq-blob-auth.js) -- the same
          // kind of heavy, hundreds-of-pages scanned PDF this tool now also
          // accepts.
          maximumSizeInBytes: 500 * 1024 * 1024,
          validUntil: Date.now() + 30 * 60 * 1000,
        };
      },
      onUploadCompleted: async () => {},
    });

    return response.status(200).json(jsonResponse);
  } catch (error) {
    return response.status(400).json({ error: error.message });
  }
}
