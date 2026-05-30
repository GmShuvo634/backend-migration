"use strict";
var __importDefault = (this && this.__importDefault) || function (mod) {
    return (mod && mod.__esModule) ? mod : { "default": mod };
};
Object.defineProperty(exports, "__esModule", { value: true });
exports.generateOtp = generateOtp;
exports.sendOtp = sendOtp;
const axios_1 = __importDefault(require("axios"));
const config_1 = require("../config");
const logger_1 = __importDefault(require("./logger"));
/**
 * Generate a random 6-digit OTP string.
 * Mirrors: `str(random.randint(100000, 999999))`
 */
function generateOtp() {
    return String(Math.floor(100000 + Math.random() * 900000));
}
/**
 * Send OTP via the BulkBlaster API.
 * Mirrors the Flask OTP sending logic in send_otp() and signup_send_otp().
 *
 * @returns true if the API responded with status 200
 */
async function sendOtp(phone, dialCode, otp) {
    const payload = {
        apiKey: config_1.OTP_API_KEY,
        phone,
        dialCode,
        otp,
    };
    // Log with masked API key (same as Flask)
    const maskedPayload = { ...payload };
    if (maskedPayload.apiKey) {
        maskedPayload.apiKey =
            maskedPayload.apiKey.substring(0, 4) +
                '*'.repeat(maskedPayload.apiKey.length - 4);
    }
    logger_1.default.info(`Sending OTP to API. Payload: ${JSON.stringify(maskedPayload)}`);
    logger_1.default.info(`Sending OTP ${otp} to ${dialCode}${phone}`);
    try {
        const response = await axios_1.default.post(config_1.OTP_API_URL, payload, { timeout: 10000 });
        if (response.status === 200) {
            return true;
        }
        logger_1.default.error(`OTP API failed: ${JSON.stringify(response.data)}`);
        return false;
    }
    catch (error) {
        logger_1.default.error(`OTP API request error: ${error.message}`);
        return false;
    }
}
//# sourceMappingURL=otp.js.map