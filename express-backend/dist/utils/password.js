"use strict";
var __importDefault = (this && this.__importDefault) || function (mod) {
    return (mod && mod.__esModule) ? mod : { "default": mod };
};
Object.defineProperty(exports, "__esModule", { value: true });
exports.hashPassword = hashPassword;
exports.checkPassword = checkPassword;
exports.validatePassword = validatePassword;
const bcryptjs_1 = __importDefault(require("bcryptjs"));
const crypto_1 = __importDefault(require("crypto"));
const BCRYPT_SALT_ROUNDS = 12;
/**
 * Hash a plaintext password with bcrypt.
 */
async function hashPassword(plain) {
    return bcryptjs_1.default.hash(plain, BCRYPT_SALT_ROUNDS);
}
/**
 * Check a plaintext password against a hash.
 *
 * Supports TWO hash formats for backward compatibility with Flask's werkzeug:
 *   1. bcrypt hashes (prefix "$2a$" / "$2b$") — new Express-created hashes
 *   2. werkzeug pbkdf2 hashes (prefix "pbkdf2:sha256:..." ) — existing Flask user records
 *
 * This ensures existing Flask users can still log in without a password migration.
 */
async function checkPassword(plain, storedHash) {
    // ── bcrypt hash ───────────────────────────────────────────────────────────
    if (storedHash.startsWith('$2a$') || storedHash.startsWith('$2b$')) {
        return bcryptjs_1.default.compare(plain, storedHash);
    }
    // ── werkzeug pbkdf2:sha256 hash ──────────────────────────────────────────
    // Format: "pbkdf2:sha256:<iterations>$<salt>$<hash>"
    if (storedHash.startsWith('pbkdf2:')) {
        return verifyWerkzeugPbkdf2(plain, storedHash);
    }
    // ── werkzeug scrypt hash ─────────────────────────────────────────────────
    // Format: "scrypt:<params>$<salt>$<hash>"
    if (storedHash.startsWith('scrypt:')) {
        return verifyWerkzeugScrypt(plain, storedHash);
    }
    return false;
}
/**
 * Verify a werkzeug pbkdf2:sha256 password hash.
 *
 * Werkzeug format: "pbkdf2:sha256:<iterations>$<salt>$<hex_hash>"
 * – method = pbkdf2:sha256
 * – iterations is the number after the second colon
 * – salt and hash are separated by "$"
 */
function verifyWerkzeugPbkdf2(plain, storedHash) {
    try {
        // "pbkdf2:sha256:260000$salt$hash"
        const firstDollar = storedHash.indexOf('$');
        const methodPart = storedHash.substring(0, firstDollar); // "pbkdf2:sha256:260000"
        const rest = storedHash.substring(firstDollar + 1); // "salt$hash"
        const [salt, hexHash] = rest.split('$');
        const parts = methodPart.split(':');
        const hashAlgo = parts[1]; // "sha256"
        const iterations = parseInt(parts[2], 10) || 260000;
        const keyLength = Buffer.from(hexHash, 'hex').length;
        const derived = crypto_1.default.pbkdf2Sync(plain, salt, iterations, keyLength, hashAlgo);
        return crypto_1.default.timingSafeEqual(derived, Buffer.from(hexHash, 'hex'));
    }
    catch {
        return false;
    }
}
/**
 * Verify a werkzeug scrypt password hash.
 *
 * Werkzeug format: "scrypt:<cost>:<blockSize>:<parallelism>$<salt>$<hex_hash>"
 */
function verifyWerkzeugScrypt(plain, storedHash) {
    try {
        // "scrypt:32768:8:1$salt$hash"
        const firstDollar = storedHash.indexOf('$');
        const methodPart = storedHash.substring(0, firstDollar); // "scrypt:32768:8:1"
        const rest = storedHash.substring(firstDollar + 1); // "salt$hash"
        const [salt, hexHash] = rest.split('$');
        const parts = methodPart.split(':');
        const cost = parseInt(parts[1], 10) || 32768;
        const blockSize = parseInt(parts[2], 10) || 8;
        const parallelism = parseInt(parts[3], 10) || 1;
        const keyLength = Buffer.from(hexHash, 'hex').length;
        const derived = crypto_1.default.scryptSync(plain, salt, keyLength, {
            N: cost,
            r: blockSize,
            p: parallelism,
        });
        return crypto_1.default.timingSafeEqual(derived, Buffer.from(hexHash, 'hex'));
    }
    catch {
        return false;
    }
}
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
function validatePassword(password) {
    if (password.length < 8 || password.length > 12) {
        return { valid: false, message: 'Password must be 8-12 characters long' };
    }
    if (!/[A-Z]/.test(password)) {
        return { valid: false, message: 'Password must contain at least one uppercase letter' };
    }
    if (!/[a-z]/.test(password)) {
        return { valid: false, message: 'Password must contain at least one lowercase letter' };
    }
    if (!/\d/.test(password)) {
        return { valid: false, message: 'Password must contain at least one number' };
    }
    const specialChars = '!@#$%^&*()_+-=[]{}|;:,.<>?~';
    if (![...password].some((c) => specialChars.includes(c))) {
        return { valid: false, message: 'Password must contain at least one special character' };
    }
    return { valid: true, message: '' };
}
//# sourceMappingURL=password.js.map