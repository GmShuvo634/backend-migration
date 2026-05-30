"use strict";
var __importDefault = (this && this.__importDefault) || function (mod) {
    return (mod && mod.__esModule) ? mod : { "default": mod };
};
Object.defineProperty(exports, "__esModule", { value: true });
exports.logoutHandler = exports.verifyOtpHandler = exports.signupHandler = exports.signupSendOtpHandler = exports.sendOtpHandler = exports.loginPost = exports.loginGet = void 0;
const response_1 = require("../utils/response");
const async_middleware_1 = require("../middleware/async.middleware");
const errors_1 = require("../utils/errors");
const logger_1 = __importDefault(require("../utils/logger"));
const auth_service_1 = require("../services/auth.service");
const loginGet = (req, res) => {
    (0, response_1.sendSuccess)(res, null, 'Login page');
};
exports.loginGet = loginGet;
exports.loginPost = (0, async_middleware_1.catchAsync)(async (req, res) => {
    const { email, password } = req.body;
    if (!email || !password) {
        throw new errors_1.BadRequestError('Email and password are required');
    }
    const { user_id, role } = await (0, auth_service_1.login)(email, password);
    req.session.logged_in = true;
    req.session.user_id = user_id;
    req.session.role = role;
    (0, response_1.sendSuccess)(res, { redirect: '/' }, 'Login successful');
});
exports.sendOtpHandler = (0, async_middleware_1.catchAsync)(async (req, res) => {
    const { phone, dialCode = '91' } = req.body;
    if (!phone) {
        throw new errors_1.BadRequestError('Phone number is required');
    }
    const { otp, expiry } = await (0, auth_service_1.sendOtpService)(phone, dialCode);
    req.session.pending_otp = otp;
    req.session.pending_phone = phone;
    req.session.pending_dial_code = dialCode;
    req.session.otp_expiry = expiry;
    logger_1.default.info(`Sending OTP ${otp} to ${dialCode}${phone}`);
    (0, response_1.sendSuccess)(res, null, 'OTP sent successfully');
});
exports.signupSendOtpHandler = (0, async_middleware_1.catchAsync)(async (req, res) => {
    const { name, businessName, phone, email, center, dialCode = '880' } = req.body;
    if (!name || !businessName || !phone || !email || !center) {
        throw new errors_1.BadRequestError('All fields are required');
    }
    const { otp, expiry } = await (0, auth_service_1.signupSendOtpService)(name, businessName, phone, email, center, dialCode);
    req.session.signup_otp = otp;
    req.session.signup_phone = phone;
    req.session.signup_email = email;
    req.session.signup_otp_expiry = expiry;
    logger_1.default.info(`Sending Signup OTP ${otp} to ${dialCode}${phone}`);
    (0, response_1.sendSuccess)(res, null, 'OTP sent successfully');
});
exports.signupHandler = (0, async_middleware_1.catchAsync)(async (req, res) => {
    const { name, business_name, email, phone, center, otp } = req.body;
    if (!name || !business_name || !email || !phone || !center || !otp) {
        throw new errors_1.BadRequestError('Please fill all required fields and enter OTP');
    }
    const storedOtp = req.session.signup_otp;
    const storedPhone = req.session.signup_phone;
    const expiry = req.session.signup_otp_expiry;
    if (!storedOtp || !storedPhone || !expiry) {
        throw new errors_1.BadRequestError('Session expired. Please resend OTP.');
    }
    if (Math.floor(Date.now() / 1000) > expiry) {
        throw new errors_1.BadRequestError('OTP expired.');
    }
    if (String(otp) !== String(storedOtp) || String(phone) !== String(storedPhone)) {
        throw new errors_1.BadRequestError('Invalid OTP.');
    }
    const files = req.files;
    await (0, auth_service_1.signupService)(name, business_name, email, phone, center, files);
    delete req.session.signup_otp;
    delete req.session.signup_otp_expiry;
    (0, response_1.sendSuccess)(res, { redirect: '/login' }, 'Signup successful! Your account is under review. Please wait for admin approval before you can login.');
});
exports.verifyOtpHandler = (0, async_middleware_1.catchAsync)(async (req, res) => {
    const { phone, otp } = req.body;
    if (!phone || !otp) {
        throw new errors_1.BadRequestError('Phone and OTP are required');
    }
    const storedOtp = req.session.pending_otp;
    const storedPhone = req.session.pending_phone;
    const expiry = req.session.otp_expiry;
    if (!storedOtp || !storedPhone || !expiry) {
        throw new errors_1.BadRequestError('Session expired. Please resend OTP.');
    }
    if (Math.floor(Date.now() / 1000) > expiry) {
        throw new errors_1.BadRequestError('OTP expired.');
    }
    if (String(otp) !== String(storedOtp) || String(phone) !== String(storedPhone)) {
        throw new errors_1.BadRequestError('Invalid OTP.');
    }
    delete req.session.pending_otp;
    delete req.session.otp_expiry;
    const { user_id, role } = await (0, auth_service_1.verifyOtpService)(phone);
    req.session.logged_in = true;
    req.session.user_id = user_id;
    req.session.role = role;
    (0, response_1.sendSuccess)(res, { redirect: '/' }, 'OTP verified successfully');
});
const logoutHandler = (req, res) => {
    req.session.destroy((err) => {
        if (err) {
            logger_1.default.error(`Error destroying session: ${err.message}`);
        }
        res.redirect('/login');
    });
};
exports.logoutHandler = logoutHandler;
//# sourceMappingURL=auth.controller.js.map