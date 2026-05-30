import dotenv from 'dotenv';
dotenv.config();

// ── Role constants ──────────────────────────────────────────────────────────────
export const ROLE_ADMIN = 1;
export const ROLE_OPERATOR = 2;
export const ROLE_CLIENT = 3;
export const ROLE_NAMES: Record<number, string> = {
  1: 'Admin',
  2: 'Operator',
  3: 'Client',
};

// ── Hardcoded admin credentials (mirrors Flask) ─────────────────────────────────
export const ADMIN_EMAIL = 'admin@gmail.com';
export const ADMIN_PLAIN_PASSWORD = 'admin';
export const ADMIN_PHONE = '8115323063';

// ── OTP configuration ───────────────────────────────────────────────────────────
export const OTP_API_URL =
  'https://bulkblaster-global-otp-290441563653.asia-south1.run.app/send-otp';
export const OTP_API_KEY = process.env.OTP_API_KEY || '';

// ── Server configuration ────────────────────────────────────────────────────────
export const config = {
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
