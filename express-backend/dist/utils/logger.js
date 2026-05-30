"use strict";
var __importDefault = (this && this.__importDefault) || function (mod) {
    return (mod && mod.__esModule) ? mod : { "default": mod };
};
Object.defineProperty(exports, "__esModule", { value: true });
const winston_1 = __importDefault(require("winston"));
/**
 * Application logger.
 * Uses colorize in development for better readability.
 */
const logger = winston_1.default.createLogger({
    level: process.env.NODE_ENV === 'production' ? 'info' : 'debug',
    format: winston_1.default.format.combine(winston_1.default.format.timestamp({ format: 'YYYY-MM-DD HH:mm:ss' }), winston_1.default.format.errors({ stack: true }), // Ensure stack traces are captured
    process.env.NODE_ENV === 'production' ? winston_1.default.format.uncolorize() : winston_1.default.format.colorize(), winston_1.default.format.printf(({ timestamp, level, message, stack, ...meta }) => {
        const metaStr = Object.keys(meta).length ? ` ${JSON.stringify(meta)}` : '';
        return `${timestamp} - app - ${level} - ${message}${metaStr}${stack ? `\n${stack}` : ''}`;
    })),
    transports: [
        new winston_1.default.transports.Console(),
    ],
});
exports.default = logger;
//# sourceMappingURL=logger.js.map