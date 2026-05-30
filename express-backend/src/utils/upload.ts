import multer from 'multer';
import path from 'path';
import fs from 'fs';
import cloudinary from '../config/cloudinary';
import logger from './logger';

/**
 * Multer configuration for handling multipart file uploads.
 * Stores files temporarily in memory (same as Flask's request.files).
 */
export const upload = multer({
  storage: multer.memoryStorage(),
  limits: {
    fileSize: 100 * 1024 * 1024, // 100MB — matches Flask MAX_CONTENT_LENGTH
  },
});

/**
 * Upload a file buffer to Cloudinary.
 * Falls back to local filesystem save (mirrors Flask's upload_to_cloudinary).
 *
 * @param file - Multer file object
 * @param folder - Cloudinary folder path
 * @param resourceType - 'auto', 'image', 'raw', etc.
 * @returns The secure URL of the uploaded file, or null on failure
 */
export async function uploadToCloudinary(
  file: Express.Multer.File,
  folder: string = 'IVAC-BD',
  resourceType: string = 'auto'
): Promise<string | null> {
  try {
    // Upload buffer to Cloudinary using a stream
    const result = await new Promise<any>((resolve, reject) => {
      const uploadStream = cloudinary.uploader.upload_stream(
        {
          folder,
          resource_type: resourceType as any,
        },
        (error, result) => {
          if (error) reject(error);
          else resolve(result);
        }
      );
      uploadStream.end(file.buffer);
    });

    return result?.secure_url || null;
  } catch (error: any) {
    logger.error(`Cloudinary upload failed: ${error.message}`);
    return null;
  }
}

/**
 * Save a file to the local filesystem as a fallback.
 * Mirrors Flask's fallback logic in the signup route.
 *
 * @param file - Multer file object
 * @param subDir - Subdirectory under 'static/' (e.g., 'business_docs')
 * @returns The relative URL path to the saved file
 */
export function saveLocally(
  file: Express.Multer.File,
  subDir: string
): string {
  const uploadDir = path.join('static', subDir);
  fs.mkdirSync(uploadDir, { recursive: true });

  // Sanitise filename (mirrors werkzeug's secure_filename)
  const safeName = file.originalname.replace(/[^a-zA-Z0-9._-]/g, '_');
  const filePath = path.join(uploadDir, safeName);
  fs.writeFileSync(filePath, file.buffer);

  return `/static/${subDir}/${safeName}`;
}

/**
 * Upload a file to Cloudinary with local fallback.
 * Exact mirror of the Flask signup route's upload logic.
 */
export async function uploadWithFallback(
  file: Express.Multer.File,
  cloudinaryFolder: string,
  localSubDir: string,
  resourceType: string = 'auto'
): Promise<string | null> {
  // Try Cloudinary first
  const cloudinaryUrl = await uploadToCloudinary(file, cloudinaryFolder, resourceType);
  if (cloudinaryUrl) {
    return cloudinaryUrl;
  }

  // Fall back to local save
  return saveLocally(file, localSubDir);
}
