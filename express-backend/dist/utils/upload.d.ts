import multer from 'multer';
/**
 * Multer configuration for handling multipart file uploads.
 * Stores files temporarily in memory (same as Flask's request.files).
 */
export declare const upload: multer.Multer;
/**
 * Upload a file buffer to Cloudinary.
 * Falls back to local filesystem save (mirrors Flask's upload_to_cloudinary).
 *
 * @param file - Multer file object
 * @param folder - Cloudinary folder path
 * @param resourceType - 'auto', 'image', 'raw', etc.
 * @returns The secure URL of the uploaded file, or null on failure
 */
export declare function uploadToCloudinary(file: Express.Multer.File, folder?: string, resourceType?: string): Promise<string | null>;
/**
 * Save a file to the local filesystem as a fallback.
 * Mirrors Flask's fallback logic in the signup route.
 *
 * @param file - Multer file object
 * @param subDir - Subdirectory under 'static/' (e.g., 'business_docs')
 * @returns The relative URL path to the saved file
 */
export declare function saveLocally(file: Express.Multer.File, subDir: string): string;
/**
 * Upload a file to Cloudinary with local fallback.
 * Exact mirror of the Flask signup route's upload logic.
 */
export declare function uploadWithFallback(file: Express.Multer.File, cloudinaryFolder: string, localSubDir: string, resourceType?: string): Promise<string | null>;
//# sourceMappingURL=upload.d.ts.map