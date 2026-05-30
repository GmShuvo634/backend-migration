import axios from 'axios';
import { OTP_API_URL, OTP_API_KEY } from '../config';
import logger from './logger';

/**
 * Generate a random 6-digit OTP string.
 * Mirrors: `str(random.randint(100000, 999999))`
 */
export function generateOtp(): string {
  return String(Math.floor(100000 + Math.random() * 900000));
}

/**
 * Send OTP via the BulkBlaster API.
 * Mirrors the Flask OTP sending logic in send_otp() and signup_send_otp().
 *
 * @returns true if the API responded with status 200
 */
export async function sendOtp(
  phone: string,
  dialCode: string,
  otp: string
): Promise<boolean> {
  const payload = {
    apiKey: OTP_API_KEY,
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
  logger.info(`Sending OTP to API. Payload: ${JSON.stringify(maskedPayload)}`);
  logger.info(`Sending OTP ${otp} to ${dialCode}${phone}`);

  try {
    const response = await axios.post(OTP_API_URL, payload, { timeout: 10000 });

    if (response.status === 200) {
      return true;
    }

    logger.error(`OTP API failed: ${JSON.stringify(response.data)}`);
    return false;
  } catch (error: any) {
    logger.error(`OTP API request error: ${error.message}`);
    return false;
  }
}
