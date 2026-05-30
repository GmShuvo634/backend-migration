import winston from 'winston';

/**
 * Application logger.
 * Uses colorize in development for better readability.
 */
const logger = winston.createLogger({
  level: process.env.NODE_ENV === 'production' ? 'info' : 'debug',
  format: winston.format.combine(
    winston.format.timestamp({ format: 'YYYY-MM-DD HH:mm:ss' }),
    winston.format.errors({ stack: true }), // Ensure stack traces are captured
    process.env.NODE_ENV === 'production' ? winston.format.uncolorize() : winston.format.colorize(),
    winston.format.printf(({ timestamp, level, message, stack, ...meta }) => {
      const metaStr = Object.keys(meta).length ? ` ${JSON.stringify(meta)}` : '';
      return `${timestamp} - app - ${level} - ${message}${metaStr}${stack ? `\n${stack}` : ''}`;
    })
  ),
  transports: [
    new winston.transports.Console(),
  ],
});

export default logger;

