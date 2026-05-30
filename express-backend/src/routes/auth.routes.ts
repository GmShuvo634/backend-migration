import { Router } from 'express';
import { upload } from '../utils/upload';
import {
  loginGet,
  loginPost,
  sendOtpHandler,
  signupSendOtpHandler,
  signupHandler,
  verifyOtpHandler,
  logoutHandler,
} from '../controllers/auth.controller';

const router = Router();

// ─── Auth Routes ─────────────────────────────────────────────────────────────
// Mirrors Flask routes in app.py lines 240-533

// GET  /login                → login page
// POST /login                → email/password login
router.get('/login', loginGet);
router.post('/login', loginPost);

// POST /api/send-otp         → send OTP for existing user login
router.post('/api/send-otp', sendOtpHandler);

// POST /api/signup-send-otp  → send OTP during signup flow
router.post('/api/signup-send-otp', signupSendOtpHandler);

// POST /api/signup           → complete signup (multipart: business_doc, business_selfi)
router.post(
  '/api/signup',
  upload.fields([
    { name: 'business_doc', maxCount: 1 },
    { name: 'business_selfi', maxCount: 1 },
  ]),
  signupHandler
);

// POST /api/verify-otp       → verify OTP and authenticate
router.post('/api/verify-otp', verifyOtpHandler);

// GET  /logout               → destroy session and redirect
router.get('/logout', logoutHandler);

export default router;
