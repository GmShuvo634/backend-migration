import 'express-session';

/**
 * Augment express-session SessionData to include our custom fields.
 * Mirrors all session keys used in Flask's auth/OTP flows.
 */
declare module 'express-session' {
  interface SessionData {
    // ── Login state ──────────────────────────────────────────────────────────
    logged_in?: boolean;
    user_id?: string;
    role?: number;

    // ── OTP login flow (send-otp → verify-otp) ──────────────────────────────
    pending_otp?: string;
    pending_phone?: string;
    pending_dial_code?: string;
    otp_expiry?: number; // Unix timestamp (seconds)

    // ── Signup OTP flow (signup-send-otp → signup) ───────────────────────────
    signup_otp?: string;
    signup_phone?: string;
    signup_email?: string;
    signup_otp_expiry?: number; // Unix timestamp (seconds)

    // ── Admin-specific ───────────────────────────────────────────────────────
    admin_intro_tour_status?: {
      analysis: number;
      history: number;
      historyView: number;
    };
  }
}
