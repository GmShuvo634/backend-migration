"use strict";
Object.defineProperty(exports, "__esModule", { value: true });
const express_1 = require("express");
const upload_1 = require("../utils/upload");
const auth_controller_1 = require("../controllers/auth.controller");
const router = (0, express_1.Router)();
// ─── Auth Routes ─────────────────────────────────────────────────────────────
// Mirrors Flask routes in app.py lines 240-533
// GET  /login                → login page
// POST /login                → email/password login
router.get('/login', auth_controller_1.loginGet);
router.post('/login', auth_controller_1.loginPost);
// POST /api/send-otp         → send OTP for existing user login
router.post('/api/send-otp', auth_controller_1.sendOtpHandler);
// POST /api/signup-send-otp  → send OTP during signup flow
router.post('/api/signup-send-otp', auth_controller_1.signupSendOtpHandler);
// POST /api/signup           → complete signup (multipart: business_doc, business_selfi)
router.post('/api/signup', upload_1.upload.fields([
    { name: 'business_doc', maxCount: 1 },
    { name: 'business_selfi', maxCount: 1 },
]), auth_controller_1.signupHandler);
// POST /api/verify-otp       → verify OTP and authenticate
router.post('/api/verify-otp', auth_controller_1.verifyOtpHandler);
// GET  /logout               → destroy session and redirect
router.get('/logout', auth_controller_1.logoutHandler);
exports.default = router;
//# sourceMappingURL=auth.routes.js.map