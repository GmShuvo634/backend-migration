import { Request, Response, NextFunction } from 'express';
import { AppError } from '../utils/errors';
import { sendError } from '../utils/response';
import logger from '../utils/logger';

export const errorHandler = (
  err: Error,
  req: Request,
  res: Response,
  next: NextFunction
): void => {
  if (err instanceof AppError) {
    if (!err.isOperational) {
      logger.error(`[Non-Operational Error] ${err.message}`, { stack: err.stack });
    }
    sendError(res, err.message, err.statusCode, err);
    return;
  }

  // Handle unexpected errors
  logger.error(`[Unexpected Error] ${err.message}`, { stack: err.stack });
  sendError(res, 'Internal Server Error', 500, err);
};
