/**
 * Hash a plaintext password with bcrypt.
 */
export declare function hashPassword(plain: string): Promise<string>;
/**
 * Check a plaintext password against a hash.
 *
 * Supports TWO hash formats for backward compatibility with Flask's werkzeug:
 *   1. bcrypt hashes (prefix "$2a$" / "$2b$") — new Express-created hashes
 *   2. werkzeug pbkdf2 hashes (prefix "pbkdf2:sha256:..." ) — existing Flask user records
 *
 * This ensures existing Flask users can still log in without a password migration.
 */
export declare function checkPassword(plain: string, storedHash: string): Promise<boolean>;
/**
 * Validate password meets complexity requirements.
 * Mirrors Flask's validate_password() exactly.
 *
 * Rules:
 *  - 8-12 characters long
 *  - At least one uppercase letter
 *  - At least one lowercase letter
 *  - At least one digit
 *  - At least one special character
 */
export declare function validatePassword(password: string): {
    valid: boolean;
    message: string;
};
//# sourceMappingURL=password.d.ts.map