import { Request, Response, NextFunction } from 'express';
/**
 * Require the user to be logged in.
 */
export declare const loginRequired: (req: Request, res: Response, next: NextFunction) => void;
/**
 * Restrict route to Admin (role=1) only.
 */
export declare const adminOnly: (req: Request, res: Response, next: NextFunction) => void;
/**
 * Restrict route to Admin (role=1) or Operator (role=2).
 */
export declare const adminOrOperatorOnly: (req: Request, res: Response, next: NextFunction) => void;
//# sourceMappingURL=auth.d.ts.map