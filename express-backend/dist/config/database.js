"use strict";
var __importDefault = (this && this.__importDefault) || function (mod) {
    return (mod && mod.__esModule) ? mod : { "default": mod };
};
Object.defineProperty(exports, "__esModule", { value: true });
exports.connectDatabase = connectDatabase;
exports.getDb = getDb;
exports.getCollection = getCollection;
exports.closeDatabase = closeDatabase;
const mongodb_1 = require("mongodb");
const index_1 = require("./index");
const logger_1 = __importDefault(require("../utils/logger"));
let client;
let db;
/**
 * Connect to MongoDB.
 * Mirrors Flask's `mongo_db.db` usage via pymongo.
 */
async function connectDatabase() {
    try {
        client = new mongodb_1.MongoClient(index_1.config.mongodbUri);
        await client.connect();
        db = client.db(); // Uses the DB name from the connection URI
        logger_1.default.info('Connected to MongoDB successfully');
        return db;
    }
    catch (error) {
        logger_1.default.error('Failed to connect to MongoDB', { error });
        process.exit(1);
    }
}
/**
 * Get the MongoDB database instance.
 */
function getDb() {
    if (!db) {
        throw new Error('Database not initialised. Call connectDatabase() first.');
    }
    return db;
}
/**
 * Convenience helper — get a typed collection.
 */
function getCollection(name) {
    return getDb().collection(name);
}
/**
 * Graceful shutdown.
 */
async function closeDatabase() {
    if (client) {
        await client.close();
        logger_1.default.info('MongoDB connection closed');
    }
}
//# sourceMappingURL=database.js.map