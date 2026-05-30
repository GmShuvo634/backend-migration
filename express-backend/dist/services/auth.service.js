"use strict";
Object.defineProperty(exports, "__esModule", { value: true });
exports.verifyOtpService = exports.signupService = exports.signupSendOtpService = exports.sendOtpService = exports.login = void 0;
const database_1 = require("../config/database");
const config_1 = require("../config");
const password_1 = require("../utils/password");
const otp_1 = require("../utils/otp");
const upload_1 = require("../utils/upload");
const errors_1 = require("../utils/errors");
const login = async (email, password) => {
    if (email === config_1.ADMIN_EMAIL && password === config_1.ADMIN_PLAIN_PASSWORD) {
        return {
            user_id: 'admin',
            role: config_1.ROLE_ADMIN,
        };
    }
    const usersCollection = (0, database_1.getDb)().collection('users');
    const user = await usersCollection.findOne({ email });
    if (user && (await (0, password_1.checkPassword)(password, user.password))) {
        if ((user.status || 'Inactive') !== 'Active') {
            throw new errors_1.ForbiddenError('Your account is inactive. Please contact the administrator.');
        }
        return {
            user_id: String(user._id),
            role: user.role,
        };
    }
    throw new errors_1.UnauthorizedError('Invalid credentials, please try again.');
};
exports.login = login;
const sendOtpService = async (phone, dialCode = '91') => {
    const otp = (0, otp_1.generateOtp)();
    const expiry = Math.floor(Date.now() / 1000) + 5 * 60; // 5 minutes
    const sent = await (0, otp_1.sendOtp)(phone, dialCode, otp);
    if (!sent) {
        throw new Error('Failed to send OTP via API');
    }
    return { otp, expiry };
};
exports.sendOtpService = sendOtpService;
const signupSendOtpService = async (name, businessName, phone, email, center, dialCode = '880') => {
    const usersCollection = (0, database_1.getDb)().collection('users');
    if (await usersCollection.findOne({ email })) {
        throw new errors_1.BadRequestError('Email already in use');
    }
    if (await usersCollection.findOne({ phone })) {
        throw new errors_1.BadRequestError('Phone number already in use');
    }
    return (0, exports.sendOtpService)(phone, dialCode);
};
exports.signupSendOtpService = signupSendOtpService;
const signupService = async (name, business_name, email, phone, center, files) => {
    const usersCollection = (0, database_1.getDb)().collection('users');
    if (await usersCollection.findOne({ email })) {
        throw new errors_1.BadRequestError('Email already in use');
    }
    if (await usersCollection.findOne({ phone })) {
        throw new errors_1.BadRequestError('Phone number already in use');
    }
    let businessDocUrl = null;
    const businessDocFile = files?.business_doc?.[0];
    if (businessDocFile && businessDocFile.originalname) {
        businessDocUrl = await (0, upload_1.uploadWithFallback)(businessDocFile, 'IVAC-BD/business_docs', 'business_docs', 'auto');
    }
    let businessSelfiUrl = null;
    const businessSelfiFile = files?.business_selfi?.[0];
    if (businessSelfiFile && businessSelfiFile.originalname) {
        businessSelfiUrl = await (0, upload_1.uploadWithFallback)(businessSelfiFile, 'IVAC-BD/business_selfis', 'business_selfis', 'image');
    }
    const randomPassword = String(Math.floor(10000000 + Math.random() * 90000000));
    const hashedPassword = await (0, password_1.hashPassword)(randomPassword);
    const userData = {
        name,
        business_name,
        email,
        phone,
        center,
        password: hashedPassword,
        role: config_1.ROLE_CLIENT,
        status: 'Pending',
        business_doc: businessDocUrl,
        business_selfi: businessSelfiUrl,
        created_by: null,
        created_by_name: 'Self Signup',
        created_at: new Date(),
        intro_tour_status: { analysis: 0, history: 0, historyView: 0 },
    };
    const result = await usersCollection.insertOne(userData);
    if (!result.insertedId) {
        throw new Error('Signup failed during database insertion.');
    }
};
exports.signupService = signupService;
const verifyOtpService = async (phone) => {
    const usersCollection = (0, database_1.getDb)().collection('users');
    if (phone === config_1.ADMIN_PHONE) {
        const user = await usersCollection.findOne({ phone });
        if (!user) {
            return { user_id: 'admin', role: config_1.ROLE_ADMIN };
        }
    }
    let user = await usersCollection.findOne({ phone });
    if (!user) {
        user = await usersCollection.findOne({ phone: phone.replace(/^0+/, '') });
    }
    if (user) {
        if ((user.status || 'Inactive') !== 'Active') {
            if (user.created_by_name === 'Self Signup' && !user.created_by) {
                throw new errors_1.ForbiddenError('Your account is under review. Please wait for admin approval to login.');
            }
            throw new errors_1.ForbiddenError('Your account is inactive. Please contact support.');
        }
        return { user_id: String(user._id), role: user.role };
    }
    throw new errors_1.NotFoundError('User not found with this phone number.');
};
exports.verifyOtpService = verifyOtpService;
//# sourceMappingURL=auth.service.js.map