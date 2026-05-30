import app from './app';
import { config } from './config';
import { connectDatabase, closeDatabase } from './config/database';
import logger from './utils/logger';

async function main(): Promise<void> {
  // Connect to MongoDB before starting the server
  await connectDatabase();

  const server = app.listen(config.port, () => {
    logger.info(`Express server running on http://localhost:${config.port}`);
    logger.info(`Environment: ${config.nodeEnv}`);
  });

  // Graceful shutdown
  const shutdown = async (signal: string) => {
    logger.info(`${signal} received. Shutting down gracefully...`);
    server.close(async () => {
      await closeDatabase();
      logger.info('Server closed');
      process.exit(0);
    });
  };

  process.on('SIGINT', () => shutdown('SIGINT'));
  process.on('SIGTERM', () => shutdown('SIGTERM'));
}

main().catch((error) => {
  logger.error(`Failed to start server: ${error.message}`);
  process.exit(1);
});
