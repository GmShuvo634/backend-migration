"use strict";
var __importDefault = (this && this.__importDefault) || function (mod) {
    return (mod && mod.__esModule) ? mod : { "default": mod };
};
Object.defineProperty(exports, "__esModule", { value: true });
exports.config = exports.OTP_API_KEY = exports.OTP_API_URL = exports.ADMIN_PHONE = exports.ADMIN_PLAIN_PASSWORD = exports.ADMIN_EMAIL = exports.ROLE_NAMES = exports.ROLE_CLIENT = exports.ROLE_OPERATOR = exports.ROLE_ADMIN = void 0;
const dotenv_1 = __importDefault(require("dotenv"));
dotenv_1.default.config();
// ── Role constants ──────────────────────────────────────────────────────────────
exports.ROLE_ADMIN = 1;
exports.ROLE_OPERATOR = 2;
exports.ROLE_CLIENT = 3;
exports.ROLE_NAMES = {
    1: 'Admin',
    2: 'Operator',
    3: 'Client',
};
// ── Hardcoded admin credentials (mirrors Flask) ─────────────────────────────────
exports.ADMIN_EMAIL = 'admin@gmail.com';
exports.ADMIN_PLAIN_PASSWORD = 'admin';
exports.ADMIN_PHONE = '8115323063';
// ── OTP configuration ───────────────────────────────────────────────────────────
exports.OTP_API_URL = 'https://bulkblaster-global-otp-290441563653.asia-south1.run.app/send-otp';
exports.OTP_API_KEY = process.env.OTP_API_KEY || '';
// ── Server configuration ────────────────────────────────────────────────────────
exports.config = {
    port: parseInt(process.env.PORT || '3000', 10),
    nodeEnv: process.env.NODE_ENV || 'development',
    mongodbUri: process.env.MONGODB_URI || 'mongodb://localhost:27017/your_db_name',
    sessionSecret: process.env.SECRET_KEY || 'dev_key_for_express_sessions',
    cloudinary: {
        cloudName: process.env.CLOUDINARY_CLOUD_NAME || '',
        apiKey: process.env.CLOUDINARY_API_KEY || '',
        apiSecret: process.env.CLOUDINARY_API_SECRET || '',
    },
    uploadFolder: 'uploads',
    maxContentLength: 100 * 1024 * 1024, // 100MB
};
//# sourceMappingURL=index.js.map