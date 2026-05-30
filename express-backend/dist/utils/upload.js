"use strict";
var __importDefault = (this && this.__importDefault) || function (mod) {
    return (mod && mod.__esModule) ? mod : { "default": mod };
};
Object.defineProperty(exports, "__esModule", { value: true });
exports.upload = void 0;
exports.uploadToCloudinary = uploadToCloudinary;
exports.saveLocally = saveLocally;
exports.uploadWithFallback = uploadWithFallback;
const multer_1 = __importDefault(require("multer"));
const path_1 = __importDefault(require("path"));
const fs_1 = __importDefault(require("fs"));
const cloudinary_1 = __importDefault(require("../config/cloudinary"));
const logger_1 = __importDefault(require("./logger"));
/**
 * Multer configuration for handling multipart file uploads.
 * Stores files temporarily in memory (same as Flask's request.files).
 */
exports.upload = (0, multer_1.default)({
    storage: multer_1.default.memoryStorage(),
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
async function uploadToCloudinary(file, folder = 'IVAC-BD', resourceType = 'auto') {
    try {
        // Upload buffer to Cloudinary using a stream
        const result = await new Promise((resolve, reject) => {
            const uploadStream = cloudinary_1.default.uploader.upload_stream({
                folder,
                resource_type: resourceType,
            }, (error, result) => {
                if (error)
                    reject(error);
                else
                    resolve(result);
            });
            uploadStream.end(file.buffer);
        });
        return result?.secure_url || null;
    }
    catch (error) {
        logger_1.default.error(`Cloudinary upload failed: ${error.message}`);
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
function saveLocally(file, subDir) {
    const uploadDir = path_1.default.join('static', subDir);
    fs_1.default.mkdirSync(uploadDir, { recursive: true });
    // Sanitise filename (mirrors werkzeug's secure_filename)
    const safeName = file.originalname.replace(/[^a-zA-Z0-9._-]/g, '_');
    const filePath = path_1.default.join(uploadDir, safeName);
    fs_1.default.writeFileSync(filePath, file.buffer);
    return `/static/${subDir}/${safeName}`;
}
/**
 * Upload a file to Cloudinary with local fallback.
 * Exact mirror of the Flask signup route's upload logic.
 */
async function uploadWithFallback(file, cloudinaryFolder, localSubDir, resourceType = 'auto') {
    // Try Cloudinary first
    const cloudinaryUrl = await uploadToCloudinary(file, cloudinaryFolder, resourceType);
    if (cloudinaryUrl) {
        return cloudinaryUrl;
    }
    // Fall back to local save
    return saveLocally(file, localSubDir);
}
//# sourceMappingURL=upload.js.map