"use strict";
var __importDefault = (this && this.__importDefault) || function (mod) {
    return (mod && mod.__esModule) ? mod : { "default": mod };
};
Object.defineProperty(exports, "__esModule", { value: true });
const app_1 = __importDefault(require("./app"));
const config_1 = require("./config");
const database_1 = require("./config/database");
const logger_1 = __importDefault(require("./utils/logger"));
async function main() {
    // Connect to MongoDB before starting the server
    await (0, database_1.connectDatabase)();
    const server = app_1.default.listen(config_1.config.port, () => {
        logger_1.default.info(`Express server running on http://localhost:${config_1.config.port}`);
        logger_1.default.info(`Environment: ${config_1.config.nodeEnv}`);
    });
    // Graceful shutdown
    const shutdown = async (signal) => {
        logger_1.default.info(`${signal} received. Shutting down gracefully...`);
        server.close(async () => {
            await (0, database_1.closeDatabase)();
            logger_1.default.info('Server closed');
            process.exit(0);
        });
    };
    process.on('SIGINT', () => shutdown('SIGINT'));
    process.on('SIGTERM', () => shutdown('SIGTERM'));
}
main().catch((error) => {
    logger_1.default.error(`Failed to start server: ${error.message}`);
    process.exit(1);
});
//# sourceMappingURL=server.js.map