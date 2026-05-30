"use strict";
var __importDefault = (this && this.__importDefault) || function (mod) {
    return (mod && mod.__esModule) ? mod : { "default": mod };
};
Object.defineProperty(exports, "__esModule", { value: true });
const cloudinary_1 = require("cloudinary");
const index_1 = require("./index");
const logger_1 = __importDefault(require("../utils/logger"));
/**
 * Configure Cloudinary SDK.
 * Mirrors Flask's cloudinary.config(...) block.
 */
cloudinary_1.v2.config({
    cloud_name: index_1.config.cloudinary.cloudName,
    api_key: index_1.config.cloudinary.apiKey,
    api_secret: index_1.config.cloudinary.apiSecret,
    secure: true,
});
logger_1.default.info('Cloudinary configured');
exports.default = cloudinary_1.v2;
//# sourceMappingURL=cloudinary.js.map