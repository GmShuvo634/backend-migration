/**
 * Generate a random 6-digit OTP string.
 * Mirrors: `str(random.randint(100000, 999999))`
 */
export declare function generateOtp(): string;
/**
 * Send OTP via the BulkBlaster API.
 * Mirrors the Flask OTP sending logic in send_otp() and signup_send_otp().
 *
 * @returns true if the API responded with status 200
 */
export declare function sendOtp(phone: string, dialCode: string, otp: string): Promise<boolean>;
//# sourceMappingURL=otp.d.ts.map