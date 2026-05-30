"use strict";
var __importDefault = (this && this.__importDefault) || function (mod) {
    return (mod && mod.__esModule) ? mod : { "default": mod };
};
Object.defineProperty(exports, "__esModule", { value: true });
exports.errorHandler = void 0;
const errors_1 = require("../utils/errors");
const response_1 = require("../utils/response");
const logger_1 = __importDefault(require("../utils/logger"));
const errorHandler = (err, req, res, next) => {
    if (err instanceof errors_1.AppError) {
        if (!err.isOperational) {
            logger_1.default.error(`[Non-Operational Error] ${err.message}`, { stack: err.stack });
        }
        (0, response_1.sendError)(res, err.message, err.statusCode, err);
        return;
    }
    // Handle unexpected errors
    logger_1.default.error(`[Unexpected Error] ${err.message}`, { stack: err.stack });
    (0, response_1.sendError)(res, 'Internal Server Error', 500, err);
};
exports.errorHandler = errorHandler;
//# sourceMappingURL=error.middleware.js.map