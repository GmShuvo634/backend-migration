"use strict";
Object.defineProperty(exports, "__esModule", { value: true });
exports.adminOrOperatorOnly = exports.adminOnly = exports.loginRequired = void 0;
const mongodb_1 = require("mongodb");
const database_1 = require("../config/database");
const config_1 = require("../config");
const errors_1 = require("../utils/errors");
const async_middleware_1 = require("./async.middleware");
/**
 * Require the user to be logged in.
 */
const loginRequired = (req, res, next) => {
    if (!req.session.logged_in) {
        if (req.path.startsWith('/api/')) {
            throw new errors_1.UnauthorizedError('Authentication required');
        }
        res.redirect('/login');
        return;
    }
    next();
};
exports.loginRequired = loginRequired;
/**
 * Restrict route to Admin (role=1) only.
 */
exports.adminOnly = (0, async_middleware_1.catchAsync)(async (req, res, next) => {
    if (!req.session.user_id) {
        res.redirect('/login');
        return;
    }
    const userId = req.session.user_id;
    if (userId === 'admin') {
        next();
        return;
    }
    const usersCol = (0, database_1.getDb)().collection('users');
    const user = await usersCol.findOne({ _id: new mongodb_1.ObjectId(userId) });
    if (!user || user.role !== config_1.ROLE_ADMIN) {
        if (req.path.startsWith('/api/')) {
            throw new errors_1.ForbiddenError('Access denied. Admins only.');
        }
        res.redirect('/');
        return;
    }
    next();
});
/**
 * Restrict route to Admin (role=1) or Operator (role=2).
 */
exports.adminOrOperatorOnly = (0, async_middleware_1.catchAsync)(async (req, res, next) => {
    if (!req.session.user_id) {
        res.redirect('/login');
        return;
    }
    const userId = req.session.user_id;
    if (userId === 'admin') {
        next();
        return;
    }
    const usersCol = (0, database_1.getDb)().collection('users');
    const user = await usersCol.findOne({ _id: new mongodb_1.ObjectId(userId) });
    if (!user || ![config_1.ROLE_ADMIN, config_1.ROLE_OPERATOR].includes(user.role)) {
        if (req.path.startsWith('/api/')) {
            throw new errors_1.ForbiddenError('Access denied.');
        }
        res.redirect('/');
        return;
    }
    next();
});
//# sourceMappingURL=auth.js.map