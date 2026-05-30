import { Request, Response, NextFunction } from 'express';
import { ObjectId } from 'mongodb';
import { getDb } from '../config/database';
import { ROLE_ADMIN, ROLE_OPERATOR } from '../config';
import { UnauthorizedError, ForbiddenError } from '../utils/errors';
import { catchAsync } from './async.middleware';

/**
 * Require the user to be logged in.
 */
export const loginRequired = (req: Request, res: Response, next: NextFunction): void => {
  if (!req.session.logged_in) {
    if (req.path.startsWith('/api/')) {
      throw new UnauthorizedError('Authentication required');
    }
    res.redirect('/login');
    return;
  }
  next();
};

/**
 * Restrict route to Admin (role=1) only.
 */
export const adminOnly = catchAsync(async (req: Request, res: Response, next: NextFunction): Promise<void> => {
  if (!req.session.user_id) {
    res.redirect('/login');
    return;
  }

  const userId = req.session.user_id;

  if (userId === 'admin') {
    next();
    return;
  }

  const usersCol = getDb().collection('users');
  const user = await usersCol.findOne({ _id: new ObjectId(userId) });

  if (!user || user.role !== ROLE_ADMIN) {
    if (req.path.startsWith('/api/')) {
      throw new ForbiddenError('Access denied. Admins only.');
    }
    res.redirect('/');
    return;
  }
  next();
});

/**
 * Restrict route to Admin (role=1) or Operator (role=2).
 */
export const adminOrOperatorOnly = catchAsync(async (req: Request, res: Response, next: NextFunction): Promise<void> => {
  if (!req.session.user_id) {
    res.redirect('/login');
    return;
  }

  const userId = req.session.user_id;

  if (userId === 'admin') {
    next();
    return;
  }

  const usersCol = getDb().collection('users');
  const user = await usersCol.findOne({ _id: new ObjectId(userId) });

  if (!user || ![ROLE_ADMIN, ROLE_OPERATOR].includes(user.role)) {
    if (req.path.startsWith('/api/')) {
      throw new ForbiddenError('Access denied.');
    }
    res.redirect('/');
    return;
  }
  next();
});

